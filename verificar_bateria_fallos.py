"""Fallos de la batería de mediciones (f10781d): reproducción con las salidas reales grabadas y regresiones (sin red ni LLM).

Fuente: cierre_pre_mediciones/bateria_mediciones/salida/R{1,2,3}/registro (entradas y respuestas de cada intento) y las
llamadas de cada turno. Seis fallos: P7 en R1, R2 y R3; P3b, P6 y P8 en R3. Cada clase reproduce un fallo con la salida
real del modelo, demuestra la causa en el código anterior y comprueba la corrección. Las salidas grabadas no se modifican;
cuando una prueba necesita una salida que ninguna ejecución real produjo, se dice en la prueba.
"""
from verificar_periodos_robustez import *

import copy
import io
import json
import contextlib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.app.models.planner_models import PendingClarificationPlan, QueryPlan
from backend.app.models.sql_models import SQLGenerationResult
from backend.app.services import orchestrator_service as bat_om
from backend.app.services import sql_semantic_validator_service as bat_vm
from backend.app.services import text_to_sql_service as bat_tsm
from backend.app.services.analysis_state_service import AnalysisChange as BatAnalysisChange, merge_analysis_change as bat_merge
from backend.app.services.ordering_request_service import ordering_decision as bat_ordering_decision
from backend.app.services.sql_service import SQLService as BatSQLService, StructuredCountRequired as BatStructuredCountRequired
from backend.app.services.structured_sql_service import SQLCompilationError as BatSQLCompilationError
from backend.app.services.structured_sql_service import temporal_state_conflict_message as bat_conflict_message

BATERIA = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/bateria_mediciones/salida')
MARKER = 'CRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:'


def bat_registro(round_, name):
    return [json.loads(line) for line in (BATERIA / round_ / 'registro' / name).read_text(encoding='utf-8').splitlines()]


_OUT, _IN = {}, {}


def bat_output(round_, attempt):
    """Texto JSON de la salida real del intento (respuestas.jsonl)."""
    if round_ not in _OUT:
        _OUT[round_] = {}
        for row in bat_registro(round_, 'respuestas.jsonl'):
            texts = [c['text'] for o in row['body'].get('output') or [] for c in o.get('content') or [] if c.get('text')]
            _OUT[round_][row['attempt']] = texts[-1] if texts else None
    return _OUT[round_][attempt]


def bat_input(round_, attempt):
    """Último mensaje de usuario de la petición real del intento, como JSON."""
    if round_ not in _IN:
        _IN[round_] = {}
        for row in bat_registro(round_, 'entradas.jsonl'):
            body = row['body'] if isinstance(row['body'], dict) else json.loads(row['body'])
            _IN[round_][row['attempt']] = body
    body = _IN[round_][attempt]
    user = [m for m in body['input'] if m.get('role') == 'user'][-1]['content']
    return json.loads(user)


def bat_turn_attempts(round_, turn):
    rows = [json.loads(line) for line in (BATERIA / round_ / turn / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    return [(row['attempt'], row['format']) for row in rows if row.get('sent')]


def bat_replies(round_, turn):
    found = {}
    for attempt, name in bat_turn_attempts(round_, turn):
        found.setdefault(name, []).append(bat_output(round_, attempt))
    return found


def bat_all_turns():
    for round_ in ('R1', 'R2', 'R3'):
        for turn in sorted(path.name for path in (BATERIA / round_).iterdir() if path.name != 'registro' and (path / 'llamadas.jsonl').exists()):
            yield round_, turn


def bat_format(payload, schema):
    """El formato estructurado que producción construye para esa petición (con el periodo tipado si estaba acreditado)."""
    return bat_tsm.initial_generation_format(copy.deepcopy(payload), schema)


def bat_question_with_scope(question, scope):
    return f'{question}\n\n{MARKER}\nAplica todos estos criterios.\n' + json.dumps(scope, ensure_ascii=False)


# ---------------------------------------------------------------- P8 (R3): corrección de D10 sobre una key nueva

class BateriaP8CorreccionD10Tests(unittest.TestCase):
    ROUND, TURN = 'R3', 'P8'

    def replies(self):
        replies = bat_replies(self.ROUND, self.TURN)
        # La revisión del estado no llegó a ejecutarse en R3: se usa la real de R2 P8 (misma pregunta, mismo estado).
        replies['AnalysisStateReview'] = bat_replies('R2', 'P8')['AnalysisStateReview']
        return replies

    def test_the_recorded_correction_removes_a_key_that_was_never_stored(self):
        first, second = (BatAnalysisChange.model_validate_json(text) for text in bat_replies(self.ROUND, self.TURN)['AnalysisChange'])
        self.assertIn('date_scope', [item.key for item in first.scopes[0].changes])
        removes = [item for item in second.scopes[0].changes if item.action == 'remove']
        self.assertEqual([item.key for item in removes], ['date_scope'])
        catalog = {'cobalto': {'sql': {'configured': True}, 'monday': {'detected': False}, 'confluence': {'detected': False}}}
        with self.assertRaisesRegex(ValueError, "'date_scope' ya no está en los criterios vigentes"):
            bat_merge(None, second, P8_TEXT, catalog)

    def test_with_the_correction_the_recorded_outputs_prepare_the_state_count(self):
        _, plan, service = prepare_replies(P8_TEXT, self.replies(), domain='cobalto')
        self.assertEqual(formats(service), ['AnalysisChange', 'AnalysisChange', 'AnalysisStateReview'])
        step = plan.steps[0]
        self.assertIsNone(step.preparation_error)
        self.assertNotIn('date_scope', step.query)
        self.assertIn('"status"', step.query)

    def test_the_correction_message_tells_to_omit_new_keys(self):
        _, _, service = prepare_replies(P8_TEXT, self.replies(), domain='cobalto')
        correction = service.client.calls[1]['input'][-1]['content']
        self.assertIn('date_scope son nuevas en esta petición', correction)
        self.assertIn('no uses action=remove para ellas', correction)
        self.assertNotIn('Corrige la extracción de la cita', correction)

    def test_inherited_keys_are_still_removed_with_remove(self):
        message = bat_conflict_message(P8_TEXT, ['date_scope', 'vigencia'], ['vigencia'])
        self.assertIn('date_scope son nuevas', message)
        self.assertIn('vigencia vienen del análisis vigente', message)
        self.assertIn('retíralas con action=remove', message)

    def test_a_remove_of_another_absent_key_is_still_rejected(self):
        replies = self.replies()
        second = json.loads(replies['AnalysisChange'][1])
        for item in second['scopes'][0]['changes']:
            if item['action'] == 'remove':
                item['key'] = 'prioridad'  # fixture: un remove de una key que el rechazo no señaló
        replies['AnalysisChange'][1] = json.dumps(second, ensure_ascii=False)
        _, plan, _ = prepare_replies(P8_TEXT, replies, domain='cobalto')
        self.assertIn("'prioridad' ya no está", plan.steps[0].preparation_error)

    def test_the_omission_changes_nothing_else(self):
        from backend.app.services.analysis_state_service import omit_rejected_new_keys
        second = BatAnalysisChange.model_validate_json(bat_replies(self.ROUND, self.TURN)['AnalysisChange'][1])
        scope_id = second.scopes[0].scope_id
        with contextlib.redirect_stdout(io.StringIO()):
            omitted = omit_rejected_new_keys(second, {(scope_id, 'date_scope')}, None)
        kept = [item for item in second.scopes[0].changes if item.key != 'date_scope']
        self.assertEqual(omitted.scopes[0].changes, kept)
        self.assertEqual((omitted.mode, omitted.execute_scope_ids), (second.mode, second.execute_scope_ids))

    def test_the_omission_does_not_apply_to_stored_or_unsignalled_keys(self):
        from backend.app.services.analysis_state_service import omit_rejected_new_keys
        second = BatAnalysisChange.model_validate_json(bat_replies(self.ROUND, self.TURN)['AnalysisChange'][1])
        scope_id = second.scopes[0].scope_id
        stored = {'scopes': [{'scope_id': scope_id, 'criteria': {'date_scope': {'statement': 'Hoy.', 'origin': 'user'}}}]}
        self.assertIs(omit_rejected_new_keys(second, {(scope_id, 'date_scope')}, stored), second)  # guardada: es un remove real
        self.assertIs(omit_rejected_new_keys(second, {(scope_id, 'otra')}, None), second)  # no señalada
        self.assertIs(omit_rejected_new_keys(second, {('otro_ambito', 'date_scope')}, None), second)  # otro ámbito

    def test_a_remove_in_the_first_attempt_is_not_omitted(self):
        replies = self.replies()
        replies['AnalysisChange'] = [replies['AnalysisChange'][1], replies['AnalysisChange'][1]]  # fixture: el remove llega en el primer intento
        _, plan, _ = prepare_replies(P8_TEXT, replies, domain='cobalto')
        self.assertIn("'date_scope' ya no está", plan.steps[0].preparation_error)

    def test_reintroducing_the_period_key_still_stops_without_sql(self):
        replies = self.replies()
        replies['AnalysisChange'][1] = replies['AnalysisChange'][0]  # fixture: la corrección repite el primer intento
        _, plan, _ = prepare_replies(P8_TEXT, replies, domain='cobalto')
        self.assertIn('estado actual', plan.steps[0].preparation_error)


# ---------------------------------------------------------------- P3b (R3): dependencia de un paso de un turno anterior

class BateriaP3bDependenciaTests(unittest.TestCase):
    """Una autodependencia no se puede atribuir con seguridad al turno anterior (podría faltar un paso del plan): se
    sigue rechazando. La corrección está en el contrato: los pasos previos ya no comparten nombre con los del plan."""
    ROUND, ATTEMPT = 'R3', 52

    def plan(self):
        return PendingClarificationPlan.model_validate_json(bat_output(self.ROUND, self.ATTEMPT))

    def test_the_recorded_self_dependency_is_still_rejected(self):
        plan = self.plan()
        self.assertEqual(plan.steps[0].depends_on, ['step_1'])
        with self.assertRaisesRegex(ValueError, 'dependencias ausentes, circulares'):
            bat_om.OrchestratorService._normalize_plan_identity(plan)

    def test_the_orchestrator_rejects_it_even_after_a_previous_step_1(self):
        from verificar_aclaraciones import orch
        ctx = {'status': 'available', 'turns': [{'question': 'Antes', 'status': 'success', 'executions': [{'step_id': 'step_1', 'tool': 'sql_query'}]}]}
        plan_json = json.loads(bat_output(self.ROUND, self.ATTEMPT))
        obj = orch(ctx, QueryPlan.model_validate({**plan_json, 'resolved_question': None}))
        with contextlib.redirect_stderr(io.StringIO()):
            result = obj.ask(plan_json['steps'][0]['user_fragment'], 'conv')
        self.assertEqual((result['status'], result['error']['type']), ('failed', 'plan_validation_error'))
        obj._prepare_sql_steps.assert_not_called()

    def test_other_invalid_dependencies_are_still_rejected(self):
        base = json.loads(bat_output(self.ROUND, self.ATTEMPT))
        doc = {**base['steps'][0], 'step_id': 'step_1', 'tool': 'rag_search', 'user_fragment': None, 'depends_on': []}
        for steps in ([{**base['steps'][0], 'depends_on': ['step_9']}],
                      [{**base['steps'][0], 'step_id': 'step_2', 'depends_on': ['step_1']}, {**doc, 'depends_on': []}],
                      [doc, {**base['steps'][0], 'step_id': 'step_2', 'depends_on': ['step_2']}]):
            with self.subTest(steps=[(s['step_id'], s['depends_on']) for s in steps]), self.assertRaises(ValueError):
                bat_om.OrchestratorService._normalize_plan_identity(PendingClarificationPlan.model_validate({**base, 'steps': steps}))

    def test_a_valid_dependency_on_an_earlier_step_of_the_plan_is_kept(self):
        base = json.loads(bat_output(self.ROUND, self.ATTEMPT))
        doc = {**base['steps'][0], 'step_id': 'step_1', 'tool': 'rag_search', 'user_fragment': None, 'depends_on': []}
        sql = {**base['steps'][0], 'step_id': 'step_2', 'depends_on': ['step_1']}
        normalized = bat_om.OrchestratorService._normalize_plan_identity(PendingClarificationPlan.model_validate({**base, 'steps': [doc, sql]}))
        self.assertEqual(normalized.steps[1].depends_on, ['step_1'])

    def test_the_planner_context_names_previous_steps_apart(self):
        from backend.app.services.planner_service import prepare_planner_context
        recorded = bat_input(self.ROUND, self.ATTEMPT)['conversation_context']
        self.assertIn('"step_id": "step_1"', json.dumps(recorded))  # así lo vio el planificador en R3
        prepared = prepare_planner_context(recorded)
        text = json.dumps(prepared, ensure_ascii=False)
        self.assertNotIn('"step_id"', text)
        self.assertIn('"previous_turn_step": "step_1"', text)
        # Solo cambia el nombre de la clave: la ejecución anterior (consulta con sus criterios, SQL, contrato) se conserva.
        before = copy.deepcopy(recorded['turns'][0]['executions'][0])
        before['previous_turn_step'] = before.pop('step_id')
        self.assertEqual(prepared['turns'][0]['executions'][0], before)
        self.assertIn('CRITERIOS VIGENTES INCORPORADOS POR EL BACKEND', prepared['turns'][0]['executions'][0]['query'])

    def test_the_follow_up_keeps_its_context_without_depends_on(self):
        """El seguimiento que pasó (R2 P3b) no declaró dependencia: el periodo heredado llega por el análisis vigente."""
        plan = PendingClarificationPlan.model_validate_json(bat_output('R2', 52))
        self.assertEqual(plan.steps[0].depends_on, [])
        bat_om.OrchestratorService._normalize_plan_identity(plan)
        saved = bat_input('R2', 52)['conversation_context']['saved_sql_analysis']
        context = {'status': 'available', 'turns': [{'question': '¿Cuántos casos de Cobalto se crearon esta semana?', 'status': 'success',
                                                     'analysis_state': saved}]}
        service = AnalysisStateService.__new__(AnalysisStateService)
        service.client, service.model = Client({'AnalysisChange': [bat_output('R2', 53)], 'AnalysisStateReview': [bat_output('R2', 54)]}), 'mock'
        orchestrator = bat_om.OrchestratorService.__new__(bat_om.OrchestratorService)
        orchestrator.analysis_state_service = service
        question = plan.steps[0].user_fragment
        with contextlib.redirect_stdout(io.StringIO()):
            orchestrator._prepare_sql_steps(question, plan, context, {'cobalto': {'sql': {'configured': True}, 'monday': {'detected': False},
                                                                                  'confluence': {'detected': False}}})
        step = plan.steps[0]
        self.assertIsNone(step.preparation_error)
        bound = json.loads(step.query.rsplit('\n', 1)[-1])
        inherited = [key for key, value in bound['criteria'].items() if value.get('evidence_quote') == 'esta semana']
        self.assertEqual(len(inherited), 1)  # el periodo del turno anterior sigue en el paso
        self.assertIn('priority', bound['criteria'])

    def test_the_contract_says_depends_on_only_names_this_plan(self):
        from backend.app.services.planner_service import PLANNER_SYSTEM_PROMPT
        self.assertIn('previous_turn_step', PLANNER_SYSTEM_PROMPT)
        self.assertIn('Si un paso necesita información que ningún paso de este', PLANNER_SYSTEM_PROMPT)
        self.assertIn('Nunca el propio paso ni pasos de turnos anteriores', json.dumps(QueryPlan.model_json_schema(), ensure_ascii=False))


# ---------------------------------------------------------------- P6 (R3): filtro HIGH tomado como agrupación

class BateriaP6AgrupacionTests(unittest.TestCase):
    ROUND, PLAN, GENERATION, REPAIR = 'R3', 73, 74, 75

    def payload(self):
        return bat_input(self.ROUND, self.PLAN)

    def plan(self):
        return bat_tsm.RequestedOutputPlan.model_validate_json(bat_output(self.ROUND, self.PLAN))

    def generation(self):
        generation = bat_tsm.full_sql_generation_format().model_validate_json(bat_output(self.ROUND, self.GENERATION))
        payload = self.payload()
        for name, value in (('_requires_full_sql', False), ('_documentary_predicate_reviews', []), ('_generation_mode', 'sql'),
                            ('_ordering_decision', None), ('_requested_output', self.plan().model_dump(mode='json')),
                            ('_grouping_only_columns', bat_tsm.grouping_only_columns(self.plan(), payload['analysis_scope'],
                                                                                    payload['current_question']))):
            object.__setattr__(generation, name, value)
        return generation

    def structured_repair(self, mutate=None):
        # Salida real estructurada de la misma pregunta en R2 (P6 tras la aclaración): conteo con priority eq HIGH.
        # Fixture: su key temporal se llamaba created_at en R2; aquí lleva la key del contrato de R3 (created_before).
        result = json.loads(bat_output('R2', 80))
        for binding in result['structured_query']['criteria']:
            if binding['key'] == 'created_at':
                binding['key'] = 'created_before'
        if mutate:
            mutate(result)
        return bat_format(self.payload(), bat_input('R2', 81)['schema']).model_validate(result)

    def question(self):
        return bat_question_with_scope(self.payload()['current_question'], self.payload()['analysis_scope'])

    def test_the_plan_takes_the_filter_as_the_only_reason_for_full_sql(self):
        payload = self.payload()
        self.assertEqual([field.columns for field in self.plan().fields], [['support.cases.priority']])
        self.assertEqual(bat_tsm.grouping_only_columns(self.plan(), payload['analysis_scope'], payload['current_question']),
                         ['support.cases.priority'])

    def test_before_the_correction_the_repair_could_never_pass(self):
        """La vía SQL obliga a structured_query=null en la reparación, y el conteo simple exige structured_query."""
        self.assertIs(bat_tsm.full_sql_generation_format().model_fields['structured_query'].annotation, type(None))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(BatStructuredCountRequired) as caught:
            BatSQLService.__new__(BatSQLService)._execute_checked(self.generation(), self.question(), 'cobalto', None)
        self.assertEqual(caught.exception.grouping_only_columns, ['support.cases.priority'])
        self.assertIn('fija cada una de esas columnas a un único valor', str(caught.exception))

    def run_ask(self, repair):
        service = BatSQLService.__new__(BatSQLService)
        service.text_to_sql = Mock()
        service.text_to_sql.generate.return_value = self.generation()
        service.text_to_sql.repair.return_value = repair
        real = BatSQLService._execute_checked
        calls = []

        def checked(self_, generation, question, domain, dependency_context):
            calls.append(generation)
            if len(calls) == 1:
                return real(self_, generation, question, domain, dependency_context)
            return {'rows': [{'count': 10}], 'columns': ['count'], 'row_count': 1, 'returned_row_count': 1, 'total_row_count': 1,
                    'truncated': False, 'tables_used': ['support.cases'], 'temporal_reference': None}
        out = io.StringIO()
        with patch.object(BatSQLService, '_execute_checked', checked), contextlib.redirect_stdout(out):
            try:
                result = service.ask(self.question(), 'cobalto')
            except Exception as exc:
                return None, exc, service, out.getvalue()
        return result, None, service, out.getvalue()

    def test_a_degenerate_grouping_accepts_the_structured_count(self):
        result, error, service, log = self.run_ask(self.structured_repair())
        self.assertIsNone(error)
        self.assertTrue(result['sql_repaired'])
        self.assertIsNone(service.text_to_sql.repair.call_args.kwargs['generation_mode'])
        self.assertIn('[SQL DEGENERATE GROUPING]', log)

    def test_a_real_grouping_is_still_rejected(self):
        def two_values(result):
            for binding in result['structured_query']['criteria']:
                if binding['key'] == 'priority':
                    binding['conditions'][0].update(operator='in', values=['HIGH', 'LOW'])
        for mutate in (two_values, lambda result: result['structured_query']['criteria'].pop()):
            with self.subTest(mutate=mutate):
                _, error, _, _ = self.run_ask(self.structured_repair(mutate))
                self.assertIn('volvió a la vía estructurada', str(error))

    def test_the_structured_return_keeps_every_filter(self):
        def drop_period(result):
            result['structured_query']['criteria'] = [b for b in result['structured_query']['criteria'] if b['key'] != 'created_before']

        def empty_period(result):
            for binding in result['structured_query']['criteria']:
                if binding['key'] == 'created_before':
                    binding['conditions'] = []
        for mutate in (drop_period, empty_period):
            with self.subTest(mutate=mutate.__name__):
                _, error, _, _ = self.run_ask(self.structured_repair(mutate))
                self.assertIn('volvió a la vía estructurada', str(error))

    def test_structured_repair_keeps_criteria_is_typed(self):
        scope = self.payload()['analysis_scope']
        query = self.structured_repair().structured_query.model_dump(mode='json')
        self.assertTrue(bat_tsm.structured_repair_keeps_criteria(query, scope))
        self.assertFalse(bat_tsm.structured_repair_keeps_criteria({**query, 'criteria': query['criteria'][1:]}, scope))
        no_population = {**query, 'criteria': [b for b in query['criteria'] if b['key'] != 'population']}
        self.assertFalse(bat_tsm.structured_repair_keeps_criteria(no_population, scope))

    def test_the_recorded_sql_repair_is_still_rejected(self):
        repair = bat_tsm.full_sql_generation_format().model_validate_json(bat_output(self.ROUND, self.REPAIR))
        _, error, _, _ = self.run_ask(repair)
        self.assertIsInstance(error, BatStructuredCountRequired)

    def test_degenerate_grouping_is_typed(self):
        scope = self.payload()['analysis_scope']
        query = json.loads(bat_output('R2', 80))['structured_query']
        self.assertTrue(bat_tsm.degenerate_grouping(query, ['support.cases.priority'], scope))
        self.assertFalse(bat_tsm.degenerate_grouping(query, ['support.cases.status'], scope))
        self.assertFalse(bat_tsm.degenerate_grouping(query, [], scope))
        documentary = copy.deepcopy(scope)
        documentary['criteria']['priority']['origin'] = 'documentation'
        self.assertFalse(bat_tsm.degenerate_grouping(query, ['support.cases.priority'], documentary))

    def run_generate(self, round_, plan_attempt, generation_attempt, schema_attempt):
        payload = bat_input(round_, plan_attempt)
        replies = {'AuthorizedOutputPlan': bat_output(round_, plan_attempt), 'generation': bat_output(round_, generation_attempt)}

        def parse(**kwargs):
            name = kwargs['text_format'].__name__
            text = replies['AuthorizedOutputPlan' if name == 'AuthorizedOutputPlan' else 'generation']
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate_json(text))
        service = bat_tsm.TextToSQLService.__new__(bat_tsm.TextToSQLService)
        service.client, service.model = SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'mock'
        schema = bat_input(*schema_attempt)['schema']
        with contextlib.redirect_stdout(io.StringIO()), patch.object(bat_tsm, 'build_sql_context', lambda domain: payload['authorized_schema']), \
                patch.object(bat_tsm, 'get_domain_schema', lambda domain: copy.deepcopy(schema)):
            return service.generate(question=bat_question_with_scope(payload['current_question'], payload['analysis_scope']),
                                    domain=payload['domain'], dependency_context=None)

    def test_the_real_generation_marks_the_grouping_only_columns(self):
        generation = self.run_generate('R3', self.PLAN, self.GENERATION, ('R2', 81))
        self.assertEqual(generation._generation_mode, 'sql')
        self.assertEqual(generation._grouping_only_columns, ['support.cases.priority'])

    def test_a_structured_generation_marks_nothing(self):
        generation = self.run_generate('R2', 79, 80, ('R2', 81))  # R2 P6 tras la aclaración: conteo sin campos
        self.assertEqual((generation._generation_mode, generation._grouping_only_columns), ('structured', []))

    def test_the_output_plan_prompt_separates_filters_from_fields(self):
        self.assertIn('no es un campo de salida ni una agrupación', bat_tsm.OUTPUT_PLAN_PROMPT)


# ---------------------------------------------------------------- P7 (R1, R2, R3): orden acreditado, campo no pedido, revisor

class BateriaP7CampoNoPedidoTests(unittest.TestCase):
    """R2 y R3: el plan de salida añadió invoice_id con la cita «facturas de Atlas» (solo selección)."""

    def filtered(self, round_, attempt):
        payload = bat_input(round_, attempt)
        plan = bat_tsm.RequestedOutputPlan.model_validate_json(bat_output(round_, attempt))
        with contextlib.redirect_stdout(io.StringIO()):
            return plan, bat_tsm.without_selection_only_fields(plan, payload['analysis_scope'], payload['current_question'])

    def test_r3_drops_the_identifier_without_own_text(self):
        before, after = self.filtered('R3', 80)
        self.assertIn(['public.invoices.invoice_id'], [field.columns for field in before.fields])
        self.assertEqual([field.columns for field in after.fields], [['public.invoices.invoice_number'], ['public.invoices.status']])

    def test_r2_is_not_decidable_and_is_kept(self):
        """Límite: en R2 la cita de la población es la pregunta entera, así que ningún campo tiene texto propio
        acreditable y la regla no actúa (conservadora). Ahí dependen del prompt y de la revisión de la operación."""
        payload = bat_input('R2', 87)
        self.assertEqual(payload['analysis_scope']['criteria']['population']['evidence_quote'], payload['current_question'])
        before, after = self.filtered('R2', 87)
        self.assertEqual(after, before)

    def test_the_output_plan_stage_applies_the_filter(self):
        payload = bat_input('R3', 80)
        schema = {'domain': 'atlas', 'tables': [{'qualified_name': 'public.invoices', 'columns': [
            {'name': name} for name in ('invoice_id', 'invoice_number', 'status', 'created_at')]}]}

        def parse(**kwargs):
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate_json(bat_output('R3', 80)))
        client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
        with contextlib.redirect_stdout(io.StringIO()):
            plan = bat_tsm.plan_requested_output(client, 'mock', payload, schema)
        self.assertEqual([field.columns for field in plan.fields], [['public.invoices.invoice_number'], ['public.invoices.status']])

    def test_r2_with_a_default_identifier_declaration_keeps_only_the_requested_fields(self):
        payload = bat_input('R2', 87)
        plan = json.loads(bat_output('R2', 87))
        plan['fields'][0]['request_kind'] = 'default_identifier'  # fixture: la declaración que pide el contrato nuevo
        plan = bat_tsm.RequestedOutputPlan.model_validate(plan)
        with contextlib.redirect_stdout(io.StringIO()):
            after = bat_tsm.without_selection_only_fields(plan, payload['analysis_scope'], payload['current_question'])
        self.assertEqual([field.columns for field in after.fields], [['public.invoices.invoice_number'], ['public.invoices.status']])

    def test_requested_fields_are_never_removed(self):
        payload = bat_input('R2', 87)
        plan = bat_tsm.RequestedOutputPlan.model_validate_json(bat_output('R2', 87))  # todo requested (salida grabada)
        self.assertEqual(bat_tsm.without_selection_only_fields(plan, payload['analysis_scope'], payload['current_question']), plan)
        only_defaults = json.loads(bat_output('R2', 87))
        for field in only_defaults['fields']:
            field['request_kind'] = 'default_identifier'  # fixture: listado sin campos especificados
        only_defaults = bat_tsm.RequestedOutputPlan.model_validate(only_defaults)
        self.assertEqual(bat_tsm.without_selection_only_fields(only_defaults, payload['analysis_scope'], payload['current_question']), only_defaults)

    def test_counts_and_groupings_are_never_touched(self):
        for round_, turn in (('R1', 'E3b'), ('R1', 'E6'), ('R1', 'P5')):
            attempt = next(a for a, name in bat_turn_attempts(round_, turn) if name == 'AuthorizedOutputPlan')
            plan = json.loads(bat_output(round_, attempt))
            for field in plan['fields']:
                field['request_kind'] = 'default_identifier'  # fixture: aunque se declarase, un conteo no se filtra
            plan = bat_tsm.RequestedOutputPlan.model_validate(plan)
            payload = bat_input(round_, attempt)
            with self.subTest(turn=turn):
                self.assertEqual(bat_tsm.without_selection_only_fields(plan, payload['analysis_scope'], payload['current_question']), plan)

    def test_the_generation_does_not_receive_request_kind(self):
        plan = bat_tsm.RequestedOutputPlan.model_validate_json(bat_output('R3', 80))
        self.assertNotIn('request_kind', json.dumps(bat_tsm.requested_output_payload(plan)))
        self.assertIn('request_kind', json.dumps(bat_tsm.RequestedOutputPlan.model_json_schema()))

    def test_r1_keeps_its_fields(self):
        before, after = self.filtered('R1', 85)
        self.assertEqual(after, before)

    def test_a_listing_without_specified_fields_keeps_the_identifier(self):
        payload = bat_input('R3', 80)
        plan = json.loads(bat_output('R3', 80))
        plan['fields'] = plan['fields'][:1]  # fixture: solo el identificador citado con la selección
        plan = bat_tsm.RequestedOutputPlan.model_validate(plan)
        self.assertEqual(bat_tsm.without_selection_only_fields(plan, payload['analysis_scope'], payload['current_question']), plan)


class BateriaP7OrdenAcreditadoTests(unittest.TestCase):
    """R1: el plan acreditó implicit_selection; el revisor lo objetó y la guarda impidió retirarlo."""

    def decision(self):
        plan = bat_tsm.RequestedOutputPlan.model_validate_json(bat_output('R1', 85))
        context = {'current_output_texts': [], 'previous_request_output': False}
        return bat_ordering_decision(plan.ordering, bat_input('R1', 85)['current_question'], context)

    def issues(self):
        return [issue for issue in json.loads(bat_output('R1', 87))['issues']]

    def test_the_recorded_objection_targets_an_accredited_order(self):
        decision = self.decision()
        self.assertEqual((decision['effective'], decision['basis']), ('implicit_selection', 'user_literal'))
        self.assertTrue(bat_vm.accredited_order_objected(decision, self.issues()))
        self.assertFalse(bat_vm.accredited_order_objected({**decision, 'effective': 'none_by_interpretation'}, self.issues()))
        self.assertFalse(bat_vm.accredited_order_objected({**decision, 'basis': None}, self.issues()))
        self.assertFalse(bat_vm.accredited_order_objected(decision, [{**issue, 'ordering_claim': 'order_not_respected'} for issue in self.issues()]))

    def run_ask(self, repair_attempt):
        payload = bat_input('R1', 85)
        entity_format = bat_format(payload, bat_input('R1', 87)['schema'])
        generation = entity_format.model_validate_json(bat_output('R1', 86))
        for name, value in (('_requires_full_sql', False), ('_documentary_predicate_reviews', []), ('_generation_mode', 'structured'),
                            ('_ordering_decision', self.decision()), ('_requested_output', json.loads(bat_output('R1', 85))),
                            ('_grouping_only_columns', [])):
            object.__setattr__(generation, name, value)
        service = BatSQLService.__new__(BatSQLService)
        service.text_to_sql = Mock()
        service.text_to_sql.generate.return_value = generation
        service.text_to_sql.repair.return_value = entity_format.model_validate_json(bat_output('R1', repair_attempt))
        calls = []

        def checked(self_, generation, question, domain, dependency_context):
            calls.append(generation)
            if len(calls) == 1:
                error = ValueError('Operación SQL rechazada: ' + '; '.join(issue['reason'] for issue in self.issues()))
                error.operation_issues = self.issues()  # el rechazo real del revisor de R1 (intento 87)
                raise error
            return {'rows': [], 'columns': [], 'row_count': 0, 'returned_row_count': 0, 'total_row_count': 0,
                    'truncated': False, 'tables_used': ['public.invoices'], 'temporal_reference': None}
        question = bat_question_with_scope(payload['current_question'], payload['analysis_scope'])
        out = io.StringIO()
        with patch.object(BatSQLService, '_execute_checked', checked), contextlib.redirect_stdout(out):
            try:
                return service.ask(question, 'atlas'), None, service, out.getvalue()
            except Exception as exc:
                return None, exc, service, out.getvalue()

    def test_the_repair_is_told_to_keep_the_accredited_order(self):
        _, error, service, log = self.run_ask(88)
        request = service.text_to_sql.repair.call_args.kwargs['database_error']
        self.assertIn('conserva su ORDER BY', request)
        self.assertIn('Muéstrame 3 facturas de Atlas creadas antes de hoy', request)
        self.assertIn('[SQL REPAIR ACCREDITED ORDER]', log)
        # La reparación grabada retiró el orden: la guarda sigue rechazándola (no se relaja).
        self.assertIsInstance(error, BatSQLCompilationError)
        self.assertIn('orden por invoice_id', str(error))

    def test_a_repair_that_keeps_the_order_passes_the_guard(self):
        result, error, _, _ = self.run_ask(86)  # fixture: la reparación conserva el candidato original
        self.assertIsNone(error)
        self.assertTrue(result['sql_repaired'])


class BateriaP7RevisorTests(unittest.TestCase):
    """El revisor recibe el orden acreditado; las comprobaciones superadas tienen su sitio y una contradicción bloquea."""

    def review(self, round_, attempt, output, ordering_decision=None):
        payload = bat_input(round_, attempt)
        captured = {}

        def parse(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output_parsed=bat_vm.SQLOperationReview.model_validate(output))
        generator = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=parse)))
        developer = next(m['content'] for m in _IN[round_][attempt]['input'] if m['role'] == 'developer')
        contract = json.loads(developer[developer.index('{"domain_entity_binding"'):])
        scope = {'entity': contract['domain_entity_binding']['entity'], 'criteria': contract['authorized_criteria']}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                bat_vm.validate_sql_operation(generator, payload['current_question'], scope, payload['schema'], payload['sql'],
                                              contract['criterion_checks'], 'atlas', ordering_decision=ordering_decision)
                error = None
            except ValueError as exc:
                error = exc
        return error, captured, out.getvalue()

    def test_the_reviewer_receives_the_accredited_ordering(self):
        decision = BateriaP7OrdenAcreditadoTests().decision()
        error, captured, _ = self.review('R1', 87, json.loads(bat_output('R1', 87)), decision)
        developer = captured['input'][1]['content']
        self.assertIn('"accredited_ordering": {"effective": "implicit_selection", "basis": "user_literal"', developer)
        self.assertIn('Muéstrame 3 facturas de Atlas creadas antes de hoy', developer)
        self.assertIsNotNone(error)  # la salida grabada sigue bloqueando: no se ignora ningún defecto declarado

    def test_the_recorded_r3_rereview_still_blocks(self):
        error, _, _ = self.review('R3', 84, json.loads(bat_output('R3', 84)))
        self.assertIn('[output_fields]', str(error))

    def test_a_satisfied_check_with_the_same_issue_is_a_contradictory_review(self):
        output = json.loads(bat_output('R3', 84))
        output['aspect_checks'] = [{'aspect': 'output_fields', 'status': 'satisfied', 'reason': 'Devuelve número y estado.'}]
        error, _, _ = self.review('R3', 84, output)
        self.assertIn('Revisión contradictoria: el aspecto output_fields', str(error))
        self.assertIn('Revisión no concluyente', str(error))
        self.assertNotIn('[output_fields]', str(error))

    def test_satisfied_checks_without_issues_accept(self):
        output = {'aspect_checks': [{'aspect': 'output_fields', 'status': 'satisfied', 'reason': 'Número y estado.'},
                                    {'aspect': 'ordering', 'status': 'not_applicable', 'reason': 'Sin ORDER BY.'}],
                  'grouping_kind': 'none', 'entity_grouping_checks': [], 'issues': [], 'valid': True}
        error, _, _ = self.review('R3', 84, output)
        self.assertIsNone(error)

    def test_a_defect_check_without_its_issue_still_blocks(self):
        output = {'aspect_checks': [{'aspect': 'output_fields', 'status': 'defect', 'reason': 'Falta el estado.'}],
                  'grouping_kind': 'none', 'entity_grouping_checks': [], 'issues': [], 'valid': True}
        error, _, _ = self.review('R3', 84, output)
        self.assertIn('[output_fields] Falta el estado.', str(error))

    def test_the_model_schema_has_checks_first_and_no_free_errors(self):
        schema = bat_vm.SQLOperationReview.model_json_schema()
        self.assertEqual(list(schema['properties'])[0], 'aspect_checks')
        self.assertNotIn('errors', schema['properties'])
        self.assertNotIn('errors', schema.get('required', []))
        # Las salidas grabadas con errors siguen siendo legibles (el backend conserva el campo).
        self.assertEqual(bat_vm.SQLOperationReview.model_validate_json(bat_output('R1', 87)).errors, [])


# ---------------------------------------------------------------- Conservación: lo que pasó sigue igual

class BateriaConservacionTests(unittest.TestCase):
    """Todas las salidas reales de las tres rondas por las etapas corregidas: solo cambian los fallos diagnosticados."""

    def test_output_plans_change_only_for_p7_r3(self):
        changed, total = [], 0
        for round_, turn in bat_all_turns():
            for attempt, name in bat_turn_attempts(round_, turn):
                if name != 'AuthorizedOutputPlan':
                    continue
                total += 1
                payload = bat_input(round_, attempt)
                plan = bat_tsm.RequestedOutputPlan.model_validate_json(bat_output(round_, attempt))
                with contextlib.redirect_stdout(io.StringIO()):
                    if bat_tsm.without_selection_only_fields(plan, payload.get('analysis_scope'), payload['current_question']) != plan:
                        changed.append((round_, turn))
        self.assertGreater(total, 30)
        self.assertEqual(changed, [('R3', 'P7')])

    def test_grouping_only_columns_appear_only_in_p6_r3(self):
        found = []
        for round_, turn in bat_all_turns():
            for attempt, name in bat_turn_attempts(round_, turn):
                if name != 'AuthorizedOutputPlan':
                    continue
                payload = bat_input(round_, attempt)
                plan = bat_tsm.RequestedOutputPlan.model_validate_json(bat_output(round_, attempt))
                if payload.get('analysis_scope') and bat_tsm.grouping_only_columns(plan, payload['analysis_scope'], payload['current_question']):
                    found.append((round_, turn))
        self.assertEqual(found, [('R3', 'P6')])

    def test_only_the_p3b_r3_plan_is_rejected(self):
        rejected, total = [], 0
        for round_, turn in bat_all_turns():
            for attempt, name in bat_turn_attempts(round_, turn):
                if name not in ('QueryPlan', 'PendingClarificationPlan'):
                    continue
                model = QueryPlan if name == 'QueryPlan' else PendingClarificationPlan
                plan = model.model_validate_json(bat_output(round_, attempt))
                if plan.status != 'ready':
                    continue
                total += 1
                try:
                    bat_om.OrchestratorService._normalize_plan_identity(plan)
                except ValueError:
                    rejected.append((round_, turn))
        self.assertGreater(total, 50)
        self.assertEqual(rejected, [('R3', 'P3b_respuesta_fijada')])

    def test_previous_turn_steps_never_share_names_in_any_recorded_planner_context(self):
        from backend.app.services.planner_service import prepare_planner_context
        for round_, turn in bat_all_turns():
            for attempt, name in bat_turn_attempts(round_, turn):
                if name in ('QueryPlan', 'PendingClarificationPlan'):
                    context = bat_input(round_, attempt).get('conversation_context')
                    with self.subTest(round=round_, turn=turn):
                        self.assertNotIn('"step_id"', json.dumps(prepare_planner_context(context)))

    def test_recorded_operation_reviews_keep_their_verdict_shape(self):
        for round_, turn in bat_all_turns():
            for attempt, name in bat_turn_attempts(round_, turn):
                if name == 'SQLOperationReview':
                    review = bat_vm.SQLOperationReview.model_validate_json(bat_output(round_, attempt))
                    self.assertEqual(review.aspect_checks, [])  # sin comprobaciones: no hay contradicción posible


if __name__ == '__main__':
    unittest.main(verbosity=1)
