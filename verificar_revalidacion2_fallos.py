"""Fallos de la segunda revalidación (2ea8102): P1 (R2), P8 (R3) y P6 (R1 y R3), con las salidas reales grabadas (sin red ni LLM).

Fuente: cierre_pre_mediciones/bateria_revalidacion_2/salida (evidencia de 7e65b18, sin modificar).
- P1: el revisor del estado marcó como defecto un periodo que el backend acredita desde el texto del usuario. Corrección: el
  revisor recibe esa interpretación acreditada (periodo, cita, procedencia) y sigue debiendo comprobar que corresponde a la
  petición; un defecto declarado sigue bloqueando.
- P8: la corrección de D10 eliminó la key status entera en vez de quitar solo «hoy». Corrección: el mensaje distingue keys
  que solo expresan el periodo de keys mixtas, y una guarda determinista detiene la corrección que elimina una key mixta.
- P6: el planificador declaró una autodependencia tras la respuesta fijada. Corrección: una única corrección del
  planificador ante errores de identidad o dependencias; solo puede cambiar step_id y depends_on, y el orquestador vuelve
  a validar el plan. El backend nunca elimina dependencias.
"""
from verificar_revalidacion_fallos import *

import copy
import io
import json
import contextlib
import unittest
from pathlib import Path
from types import SimpleNamespace

from backend.app.models.planner_models import PendingClarificationPlan as R2PendingPlan, QueryPlan as R2QueryPlan
from backend.app.services import analysis_state_service as r2_asm
from backend.app.services import orchestrator_service as r2_om
from backend.app.services import planner_service as r2_psm
from backend.app.services import structured_sql_service as r2_ssm

REVAL2 = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/bateria_revalidacion_2/salida')
_R2_OUT, _R2_IN = {}, {}


def r2_output(round_, attempt):
    if round_ not in _R2_OUT:
        _R2_OUT[round_] = {}
        for line in (REVAL2 / round_ / 'registro' / 'respuestas.jsonl').read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            body = row.get('body') or {}
            texts = [c['text'] for o in body.get('output') or [] for c in o.get('content') or [] if c.get('text')]
            _R2_OUT[round_][row['attempt']] = texts[-1] if texts else None
    return _R2_OUT[round_][attempt]


def r2_input(round_, attempt):
    if round_ not in _R2_IN:
        _R2_IN[round_] = {}
        for line in (REVAL2 / round_ / 'registro' / 'entradas.jsonl').read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            _R2_IN[round_][row['attempt']] = row['body'] if isinstance(row['body'], dict) else json.loads(row['body'])
    return _R2_IN[round_][attempt]


P8_QUESTION = '¿Cuántos casos de Cobalto están abiertos hoy?'
P1_QUESTION = '¿Cuántos casos de Cobalto se crearon hoy?'


def review_request_user(service):
    call = next(c for c in service.client.calls if c['text_format'].__name__ in ('AnalysisStateReview', 'SameSelectionStateReview'))
    return json.loads(call['input'][2]['content'])


# ---------------------------------------------------------------- P1 (R2)

class Reval2P1PeriodoAcreditadoTests(unittest.TestCase):
    def replies(self, review=None):
        return {'QueryPlan': [r2_output('R2', 26)], 'AnalysisChange': [r2_output('R2', 27), r2_output('R2', 28)],
                'AnalysisStateReview': [review or r2_output('R2', 29)]}

    def test_the_recorded_defect_still_blocks(self):
        review = json.loads(r2_output('R2', 29))
        self.assertEqual([(c['key'], c['status']) for c in review['criterion_checks']], [('population', 'satisfied'), ('date_scope', 'defect')])
        _, plan, _ = prepare_replies(P1_QUESTION, self.replies(), domain='cobalto')
        self.assertIn('key=date_scope', plan.steps[0].preparation_error)

    def test_the_reviewer_receives_the_accredited_period(self):
        _, _, service = prepare_replies(P1_QUESTION, self.replies(), domain='cobalto')
        user = review_request_user(service)
        accredited = user['accredited_temporal_criteria']
        [(scope_id, keys)] = accredited.items()
        self.assertEqual(list(keys), ['date_scope'])
        self.assertEqual((keys['date_scope']['period'], keys['date_scope']['basis']), ('current_day', 'current_question'))
        self.assertIn('hoy', keys['date_scope']['value_quote'])
        self.assertIn('selección', user['accredited_temporal_note'])
        self.assertIn('Comprueba igualmente', user['accredited_temporal_note'])

    def test_with_a_correct_typed_review_the_period_passes(self):
        scope_id = json.loads(r2_output('R2', 29))['criterion_checks'][0]['scope_id']
        review = json.dumps({'criterion_checks': [{'scope_id': scope_id, 'key': k, 'status': 'satisfied', 'reason': 'ok'} for k in ('population', 'date_scope')],
                             'defects': [], 'population_composition': 'base_only', 'normalization_preserves_selection': True,
                             'population_issues': [], 'valid': True})  # fixture: la revisión que pide el contrato
        _, plan, _ = prepare_replies(P1_QUESTION, self.replies(review), domain='cobalto')
        self.assertIsNone(plan.steps[0].preparation_error)

    def test_questions_without_an_accredited_period_send_the_same_request(self):
        # P8 (estado actual): ningún periodo acreditado, la petición no lleva los campos nuevos.
        replies = {'QueryPlan': [r2_output('R1', 80)], 'AnalysisChange': [r2_output('R1', 81), r2_output('R1', 82)],
                   'AnalysisStateReview': [r2_output('R1', 83)]}
        _, _, service = prepare_replies(P8_QUESTION, replies, domain='cobalto')
        user = review_request_user(service)
        self.assertNotIn('accredited_temporal_criteria', user)
        self.assertNotIn('accredited_temporal_note', user)
        recorded = json.loads([m for m in r2_input('R1', 83)['input'] if m['role'] == 'user'][-1]['content'])
        # Igual a la grabada salvo available_sources, que depende del catálogo de la prueba.
        self.assertEqual({k: v for k, v in user.items() if k != 'available_sources'}, {k: v for k, v in recorded.items() if k != 'available_sources'})
        self.assertEqual(list(user), list(recorded))

    def test_a_period_kept_from_the_selection_is_declared_as_stored(self):
        criterion = {'statement': 'Creado antes de hoy.', 'origin': 'user', 'evidence_quote': 'antes de hoy'}
        contract = {'version': 1, 'bindings': {'created_before': {
            'criterion': {'statement': criterion['statement'], 'origin': 'user'},
            'binding': {'key': 'created_before', 'conditions': [{'kind': 'column', 'column': 'created_at', 'operator': 'lt', 'values': [],
                                                                  'value_quote': 'antes de hoy', 'value_source': 'before_current_day'}]}}}}
        state = {'execute_scope_ids': ['s'], 'scopes': [{'scope_id': 's', 'selection_contract': contract, 'criteria': {
            'population': {'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': 'casos de Cobalto'},
            'created_before': criterion, 'priority': {'statement': 'Prioridad HIGH.', 'origin': 'user', 'evidence_quote': 'de prioridad HIGH'}}}]}
        found = r2_asm.accredited_temporal_criteria(state, '¿Y de prioridad HIGH?')
        self.assertEqual(found, {'s': {'created_before': {'period': 'before_current_day', 'value_quote': 'antes de hoy',
                                                          'evidence_quote': 'antes de hoy', 'basis': 'stored_selection'}}})

    def test_an_unaccredited_period_is_not_declared(self):
        state = {'execute_scope_ids': ['s'], 'scopes': [{'scope_id': 's', 'criteria': {
            'population': {'statement': 'Casos de hoy.', 'origin': 'user', 'evidence_quote': 'casos'},
            'periodo': {'statement': 'Creados hoy.', 'origin': 'documentation', 'evidence_quote': 'se crearon hoy'},
            'otro': {'statement': 'Creados ayer.', 'origin': 'user', 'evidence_quote': 'se crearon hoy'}}}]}
        self.assertEqual(r2_asm.accredited_temporal_criteria(state, P1_QUESTION), {})


# ---------------------------------------------------------------- P8 (R3)

class Reval2P8CorreccionMixtaTests(unittest.TestCase):
    def replies(self, correction=None):
        return {'QueryPlan': [r2_output('R3', 79)], 'AnalysisChange': [r2_output('R3', 80), correction or r2_output('R3', 81)],
                'AnalysisStateReview': [r2_output('R2', 90)]}  # la revisión de R2 P8, que pasó, para la corrección válida

    def test_the_recorded_correction_drops_status_and_is_now_stopped_before_the_review(self):
        second = json.loads(r2_output('R3', 81))
        self.assertEqual([c['key'] for c in second['scopes'][0]['changes']], ['population'])
        _, plan, service = prepare_replies(P8_QUESTION, self.replies(), domain='cobalto')
        self.assertEqual(formats(service), ['AnalysisChange', 'AnalysisChange'])
        self.assertIn('La corrección eliminó status, que contenía otro criterio', plan.steps[0].preparation_error)

    def test_the_rejection_tells_to_keep_status_and_remove_only_the_period(self):
        _, _, service = prepare_replies(P8_QUESTION, self.replies(), domain='cobalto')
        correction = service.client.calls[1]['input'][-1]['content']
        self.assertIn('Las keys status contienen además otro criterio: consérvalas con action=set, quita solo «hoy»', correction)
        self.assertNotIn('Las keys status son nuevas', correction)

    def test_a_correction_that_keeps_abiertos_passes(self):
        second = json.loads(r2_output('R3', 81))
        second['scopes'][0]['changes'].append({'action': 'set', 'key': 'status', 'statement': 'Casos abiertos.', 'origin': 'user',
                                               'evidence_quote': 'están abiertos', 'kind': 'membership'})  # fixture
        _, plan, _ = prepare_replies(P8_QUESTION, self.replies(json.dumps(second, ensure_ascii=False)), domain='cobalto')
        step = plan.steps[0]
        self.assertIsNone(step.preparation_error)
        self.assertIn('Casos abiertos.', step.query)

    def test_a_remove_of_the_mixed_key_is_not_treated_as_the_omission(self):
        second = json.loads(r2_output('R3', 81))
        second['scopes'][0]['changes'].append({'action': 'remove', 'key': 'status', 'statement': None, 'origin': 'user',
                                               'evidence_quote': 'están abiertos hoy', 'kind': 'membership'})  # fixture
        _, plan, _ = prepare_replies(P8_QUESTION, self.replies(json.dumps(second, ensure_ascii=False)), domain='cobalto')
        self.assertIn("'status' ya no está", plan.steps[0].preparation_error)

    def test_keeping_the_period_in_the_mixed_key_still_stops(self):
        second = json.loads(r2_output('R3', 81))
        second['scopes'][0]['changes'].append({'action': 'set', 'key': 'status', 'statement': 'Casos abiertos hoy.', 'origin': 'user',
                                               'evidence_quote': 'están abiertos hoy', 'kind': 'membership'})  # fixture
        _, plan, _ = prepare_replies(P8_QUESTION, self.replies(json.dumps(second, ensure_ascii=False)), domain='cobalto')
        self.assertIn('estado actual', plan.steps[0].preparation_error)

    def test_a_period_only_key_is_still_omitted(self):
        scope = {'criteria': {'date_scope': {'statement': 'Casos de hoy.', 'evidence_quote': 'hoy'},
                              'status': {'statement': 'Casos abiertos hoy.', 'evidence_quote': 'están abiertos hoy'}}}
        self.assertEqual(r2_ssm.period_only_keys(scope, ['date_scope', 'status']), ['date_scope'])
        message = r2_ssm.temporal_state_conflict_message(P8_QUESTION, ['date_scope', 'status'], [], ['date_scope'])
        self.assertIn('Las keys date_scope son nuevas en esta petición', message)
        self.assertIn('Las keys status contienen además otro criterio', message)

    def test_removed_mixed_keys_is_typed(self):
        candidate = {'scopes': [{'scope_id': 's', 'criteria': {'population': {}, 'status': {}}}]}
        self.assertEqual(r2_ssm.removed_mixed_keys(candidate, {('s', 'status')}), [])
        self.assertEqual(r2_ssm.removed_mixed_keys(candidate, {('s', 'estado'), ('s', 'status')}), [('s', 'estado')])


# ---------------------------------------------------------------- P6 (R1 y R3)

class Reval2P6CorreccionPlanTests(unittest.TestCase):
    def recorded(self, round_='R1', attempt=71):
        return R2PendingPlan.model_validate_json(r2_output(round_, attempt))

    def correct(self, plan, reply):
        calls = []

        def parse(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(output_parsed=reply if not isinstance(reply, str) else kwargs['text_format'].model_validate_json(reply))
        client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            result = r2_psm.correct_plan_identity(client, 'mock', plan, 'q', 'SISTEMA', 'USUARIO', type(plan))
        return result, calls, out.getvalue()

    def fixed(self, plan, **changes):
        data = plan.model_dump(mode='json')
        for key, value in changes.items():
            data['steps'][0][key] = value
        return json.dumps(data, ensure_ascii=False)

    def test_both_recorded_plans_depend_on_themselves(self):
        for round_, attempt in (('R1', 71), ('R3', 70)):
            plan = self.recorded(round_, attempt)
            with self.subTest(round=round_), self.assertRaisesRegex(ValueError, 'dependencias ausentes, circulares'):
                self.assertEqual(plan.steps[0].depends_on, ['step_1'])
                r2_om.OrchestratorService._normalize_plan_identity(plan)

    def test_a_valid_plan_makes_no_call(self):
        plan = R2PendingPlan.model_validate_json(self.fixed(self.recorded(), depends_on=[]))
        result, calls, _ = self.correct(plan, None)
        self.assertIs(result, plan)
        self.assertEqual(calls, [])

    def test_one_correction_that_only_changes_dependencies_is_accepted_and_revalidated(self):
        plan = self.recorded()
        result, calls, log = self.correct(plan, self.fixed(plan, depends_on=[]))  # fixture de la corrección
        self.assertEqual(len(calls), 1)
        self.assertEqual([m['role'] for m in calls[0]['input']], ['system', 'user', 'assistant', 'developer'])
        self.assertEqual((calls[0]['input'][0]['content'], calls[0]['input'][1]['content']), ('SISTEMA', 'USUARIO'))
        self.assertIn('dependencias ausentes, circulares', calls[0]['input'][3]['content'])
        self.assertEqual(result.steps[0].depends_on, [])
        r2_om.OrchestratorService._normalize_plan_identity(result)
        self.assertIn('"outcome": "corrected"', log)

    def test_a_correction_that_stays_invalid_is_stopped_by_the_orchestrator(self):
        plan = self.recorded()
        result, calls, log = self.correct(plan, self.fixed(plan))
        self.assertEqual(len(calls), 1)
        # Guarda de dependencias válidas (r18 revisada): repetir la autodependencia se rechaza antes de revalidar.
        self.assertIn('"outcome": "rejected_dependencies"', log)
        self.assertIs(result, plan)
        with self.assertRaises(ValueError):
            r2_om.OrchestratorService._normalize_plan_identity(result)

    def test_a_correction_that_changes_anything_else_is_discarded(self):
        plan = self.recorded()
        base = json.loads(self.fixed(plan, depends_on=[]))
        changed_query = copy.deepcopy(base); changed_query['steps'][0]['query'] = 'Otra consulta.'
        changed_fragment = copy.deepcopy(base); changed_fragment['steps'][0]['user_fragment'] = 'otra cosa'
        changed_status = copy.deepcopy(base); changed_status['resolved_question'] = 'Otra pregunta.'
        added_step = copy.deepcopy(base); added_step['steps'].append({**base['steps'][0], 'step_id': 'step_2'})
        removed_step = copy.deepcopy(base); removed_step['steps'] = []
        for name, reply in (('consulta', changed_query), ('fragmento', changed_fragment), ('pregunta resuelta', changed_status),
                            ('paso añadido', added_step), ('paso quitado', removed_step)):
            with self.subTest(cambio=name):
                result, calls, log = self.correct(plan, json.dumps(reply, ensure_ascii=False))
                self.assertIs(result, plan)  # se conserva el plan original, que el orquestador rechaza
                self.assertIn('"outcome": "rejected_other_changes"', log)
                with self.assertRaises(ValueError):
                    r2_om.OrchestratorService._normalize_plan_identity(result)

    def test_an_empty_correction_keeps_the_original(self):
        plan = self.recorded()
        result, _, log = self.correct(plan, None)
        self.assertIs(result, plan)
        self.assertIn('rejected_other_changes', log)

    def test_the_planner_calls_the_correction_once(self):
        plan = self.recorded()
        question = plan.steps[0].user_fragment or 'Contar los casos creados antes de hoy con prioridad HIGH'
        invalid = R2QueryPlan.model_validate({**json.loads(self.fixed(plan, user_fragment=question)), 'resolved_question': None})
        corrected = invalid.model_copy(deep=True)
        corrected.steps[0].depends_on = []
        replies = [invalid, corrected]
        calls = []

        def parse(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(output_parsed=replies[len(calls) - 1])
        service = r2_psm.PlannerService.__new__(r2_psm.PlannerService)
        service.model, service.client = 'mock', SimpleNamespace(responses=SimpleNamespace(parse=parse))
        with contextlib.redirect_stdout(io.StringIO()):
            result, _ = service.plan_with_metadata(question, catalog={'cobalto': {'name': 'Proyecto Cobalto', 'sql': {'configured': True}, 'monday': {'detected': False}, 'confluence': {'detected': False}}},
                                                   conversation_context={'status': 'available', 'turns': []})
        self.assertEqual(len(calls), 2)
        self.assertEqual(result.steps[0].depends_on, [])

    def test_the_maximum_is_one_additional_call(self):
        plan = self.recorded()
        _, calls, _ = self.correct(plan, self.fixed(plan))
        self.assertEqual(len(calls), 1)


# ---------------------------------------------------------------- Conservación

class Reval2ConservacionTests(unittest.TestCase):
    def test_every_recorded_valid_plan_makes_no_correction_call(self):
        total = 0
        for round_ in ('R1', 'R2', 'R3'):
            for line in (REVAL2 / round_ / 'registro' / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines():
                row = json.loads(line)
                if row.get('sent') and row['format'] in ('QueryPlan', 'PendingClarificationPlan'):
                    model = R2QueryPlan if row['format'] == 'QueryPlan' else R2PendingPlan
                    plan = model.model_validate_json(r2_output(round_, row['attempt']))
                    if plan.status != 'ready':
                        continue
                    try:
                        r2_om.OrchestratorService._normalize_plan_identity(plan)
                    except ValueError:
                        continue
                    total += 1
                    result, calls, _ = Reval2P6CorreccionPlanTests().correct(plan, None)
                    self.assertIs(result, plan)
                    self.assertEqual(calls, [])
        self.assertGreater(total, 50)

    def test_recorded_state_conflicts_keep_their_period_only_classification(self):
        """Las keys de solo periodo de las ejecuciones reales (date_scope con cita «hoy») siguen siendo omitibles."""
        r1 = BateriaP8CorreccionD10Tests()
        first = json.loads(bat_replies('R3', 'P8')['AnalysisChange'][0])
        scope = {'criteria': {c['key']: c for c in first['scopes'][0]['changes']}}
        self.assertEqual(r2_ssm.period_only_keys(scope, ['date_scope']), ['date_scope'])
        self.assertIsNotNone(r1)


class Reval2P7AsociacionColumnaTests(unittest.TestCase):
    """R2 P7: el plan asoció la cita literal «número» a status. Documenta en qué decisiones interviene (sin corregirlo)."""

    def test_the_recorded_plan_maps_numero_to_status_and_misses_invoice_number(self):
        log = (REVAL2 / 'R2' / 'P7' / 'log.txt').read_text(encoding='utf-8')
        plan = json.loads(next(line for line in log.splitlines() if line.startswith('[SQL OUTPUT PLAN] {')).split('] ', 1)[1])
        self.assertEqual([(f['request_quote'], f['columns']) for f in plan['fields']],
                         [('número', ['public.invoices.status']), ('número y su estado.', ['public.invoices.status'])])
        # La generación lo recibió, pero proyectó lo que pide la pregunta; el revisor (que no recibe el plan) lo aceptó.
        self.assertIn('[SQL STRUCTURED] SELECT "invoice_number", "status"', log)
        self.assertIn('"aspect":"output_fields","status":"satisfied"', log)


if __name__ == '__main__':
    unittest.main(verbosity=1)
