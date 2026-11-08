"""D1 y D2 de la validación de periodos: literales temporales explícitos y periodo perdido en el estado (sin red ni LLM)."""
from verificar_periodos_relativos import *

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.app.models.planner_models import QueryPlan
from backend.app.services import orchestrator_service as om
from backend.app.services.analysis_state_service import AnalysisStateService
from backend.app.services.conversation_clarification_service import ScopeClarificationRequired
from backend.app.services.structured_sql_service import temporal_period_hint, temporal_period_lost, temporal_reading

SCHEMA_L = {'domain': 'cobalto', 'tables': [{'qualified_name': 'support.cases', 'columns': [
    {'name': 'd', 'type': 'date'}, {'name': 't', 'type': 'timestamp without time zone'}, {'name': 'z', 'type': 'timestamp with time zone'}, {'name': 'texto', 'type': 'text'}],
    'categorical_values': {}}]}
RECORDED = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos/salida/F_periodos')
QUESTION_P2 = '¿Cuántas facturas de Atlas se crearon ayer?'


def literal_query(column, values, operator='ge'):
    return SQLStructuredQuery(operation='count', columns=[], order_by=[], limit=None, criteria=[{'key': 'population', 'conditions': []}, {'key': 'k', 'conditions': [
        {'kind': 'column', 'column': column, 'duration': None, 'operator': operator, 'values': list(values), 'value_quote': 'x', 'value_source': 'literal', 'derivation': None}]}])


def literal_scope(statement='Registros.'):
    return {'domain': 'cobalto', 'entity': 'support.cases', 'scope_id': 's', 'criteria': {
        'population': {'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': 'casos'}, 'k': {'statement': statement, 'origin': 'user', 'evidence_quote': 'x'}}}


class LiteralesTemporalesTests(unittest.TestCase):
    def accepted(self, column, value):
        return compile_structured_query(literal_query(column, [value]), literal_scope(f'Desde {value}.'), SCHEMA_L)['sql']

    def rejected(self, column, value):
        with self.assertRaises(ValueError):
            compile_structured_query(literal_query(column, [value]), literal_scope(f'Desde {value}.'), SCHEMA_L)

    def test_special_postgresql_words_are_rejected_on_every_temporal_type(self):
        for value in ('today', 'yesterday', 'tomorrow', 'now', 'infinity', '-infinity', 'epoch', 'allballs', 'TODAY', 'Yesterday', ' now '):
            for column in ('d', 't', 'z'):
                with self.subTest(value=value, column=column):
                    self.rejected(column, value)

    def test_date_column_accepts_only_a_date(self):
        self.assertIn("'2026-09-01'", self.accepted('d', '2026-09-01'))
        self.rejected('d', '2026-09-01 10:00')

    def test_timestamp_column_accepts_dates_and_instants_without_zone(self):
        for value in ('2026-09-01', '2026-09-01 10:00', '2026-09-01T10:00:30', '2026-09-01 10:00:30.123456'):
            with self.subTest(value=value):
                self.assertIn(value, self.accepted('t', value))

    def test_naive_timestamp_rejects_a_zone_postgresql_would_silently_ignore(self):
        for value in ('2026-09-01 10:00+05', '2026-09-01T10:00:00Z'):
            with self.subTest(value=value):
                self.rejected('t', value)

    def test_timestamptz_accepts_explicit_zones(self):
        for value in ('2026-09-01', '2026-09-01 10:00', '2026-09-01T10:00:00Z', '2026-09-01 10:00+00', '2026-09-01 10:00:00+05:30'):
            with self.subTest(value=value):
                self.assertIn(value, self.accepted('z', value))

    def test_impossible_or_other_formats_are_rejected(self):
        for value in ('2026-13-01', '2026-02-30', '26-01-01', '01/02/2026', '2026-9-1', '2026-09-01 25:00', 'hoy', ''):
            with self.subTest(value=value):
                self.rejected('t', value)

    def test_every_value_of_a_list_is_checked(self):
        with self.assertRaises(ValueError):
            compile_structured_query(literal_query('d', ['2026-09-01', 'today'], operator='in'), literal_scope('Fechas 2026-09-01.'), SCHEMA_L)

    def test_non_temporal_columns_are_unchanged(self):
        self.assertIn("'today'", compile_structured_query(literal_query('texto', ['today'], operator='eq'), literal_scope(), SCHEMA_L)['sql'])

    def test_null_checks_are_unchanged(self):
        self.assertIn('IS NULL', compile_structured_query(literal_query('d', [], operator='is_null'), literal_scope(), SCHEMA_L)['sql'])

    def test_recorded_p2_condition_is_now_rejected_inside_population(self):
        scope_value = {'domain': 'cobalto', 'entity': 'support.cases', 'scope_id': 's', 'criteria': {'population': {'statement': 'Registros.', 'origin': 'user', 'evidence_quote': QUESTION_P2}}}
        conditions = [{'kind': 'column', 'column': 't', 'duration': None, 'operator': op, 'values': [value], 'value_quote': 'ayer', 'value_source': 'literal', 'derivation': None}
                      for op, value in (('ge', 'yesterday'), ('lt', 'today'))]
        query_value = SQLStructuredQuery(operation='count', columns=[], order_by=[], limit=None, criteria=[{'key': 'population', 'conditions': conditions}])
        with self.assertRaises(ValueError):
            compile_structured_query(query_value, scope_value, SCHEMA_L, None, question=QUESTION_P2)


def recorded_responses():
    entries = [json.loads(line) for line in (RECORDED / 'registro/entradas.jsonl').read_text(encoding='utf-8').splitlines()]
    replies = [json.loads(line) for line in (RECORDED / 'registro/respuestas.jsonl').read_text(encoding='utf-8').splitlines()]
    found = {}
    for entry, reply in zip(entries, replies):
        if entry['attempt'] <= 8:  # P1
            continue
        name = entry['body']['text']['format']['name']
        text = next(c['text'] for o in reply['body']['output'] for c in o.get('content') or [] if c.get('text'))
        found.setdefault(name, []).append(text)
    return found


class Client:
    """Devuelve, en orden, las salidas reales grabadas del caso P2."""

    def __init__(self, replies):
        self.replies, self.calls = {k: list(v) for k, v in replies.items()}, []
        self.responses = SimpleNamespace(parse=self.parse)

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        name = kwargs['text_format'].__name__
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate_json(self.replies[name].pop(0)))


def prepare_recorded():
    replies = recorded_responses()
    plan = QueryPlan.model_validate_json(replies['QueryPlan'][0])
    service = AnalysisStateService.__new__(AnalysisStateService)
    service.client, service.model = Client(replies), 'mock'
    orchestrator = om.OrchestratorService.__new__(om.OrchestratorService)
    orchestrator.analysis_state_service = service
    with contextlib.redirect_stdout(io.StringIO()):
        orchestrator._prepare_sql_steps(QUESTION_P2, plan, {'status': 'available', 'turns': []}, {'atlas': {'sql': {'configured': True}, 'monday': {'detected': False}, 'confluence': {'detected': False}}})
    return orchestrator, plan, service


class SecuenciaPeriodoPerdidoTests(unittest.TestCase):
    def test_observed_sequence_is_reproduced_and_stops_before_any_sql(self):
        orchestrator, plan, service = prepare_recorded()
        step = plan.steps[0]
        # D3: la corrección que pierde el periodo se rechaza antes de la revisión, que en r11 la aceptó y ya no se paga.
        self.assertEqual([call['text_format'].__name__ for call in service.client.calls], ['AnalysisChange', 'AnalysisChange'])
        self.assertIn('ayer', step.preparation_error)
        self.assertIn('no quedó en los criterios', step.preparation_error)
        orchestrator.sql_service = Mock()
        outcome = orchestrator._execute_step_safely(step, None)
        self.assertEqual((outcome['status'], outcome['error']['type']), ('failed', 'analysis_preparation_failed'))
        orchestrator.sql_service.ask.assert_not_called()

    def test_failed_step_produces_no_count_for_synthesis(self):
        orchestrator, plan, _ = prepare_recorded()
        orchestrator.sql_service = Mock()
        outcome = orchestrator._execute_step_safely(plan.steps[0], None)
        self.assertIsNone(outcome['result'])

    def test_correction_names_the_period_without_adding_attempts(self):
        _, _, service = prepare_recorded()
        correction = service.client.calls[1]['input'][-1]['content']
        self.assertIn('«ayer»', correction)
        self.assertIn('key propia', correction)
        self.assertEqual(sum(c['text_format'].__name__ == 'AnalysisChange' for c in service.client.calls), 2)

    def test_variant_sql_without_any_temporal_filter(self):
        scope_value = {'scope_id': 's', 'criteria': {'population': {'statement': 'Facturas de Atlas.', 'origin': 'user', 'evidence_quote': QUESTION_P2}}}
        self.assertEqual(temporal_period_lost(QUESTION_P2, scope_value), ['ayer'])
        compiled = compile_structured_query(SQLStructuredQuery(operation='count', columns=[], order_by=[], limit=None, criteria=[{'key': 'population', 'conditions': []}]),
                                            {'domain': 'cobalto', 'entity': 'support.cases', 'scope_id': 's', 'criteria': scope_value['criteria']}, SCHEMA_L, None, question=QUESTION_P2)
        self.assertNotIn('WHERE', compiled['sql'])  # sería un conteo sin periodo: solo la preparación lo impide

    def test_guard_also_stops_when_the_generator_would_omit_the_filter(self):
        orchestrator, plan, _ = prepare_recorded()
        self.assertIsNotNone(plan.steps[0].preparation_error)
        self.assertIsNone(plan.steps[0].analysis_scope_id)

    def test_period_kept_in_its_own_key_is_not_lost(self):
        criteria = {'population': {'statement': 'Facturas.', 'origin': 'user', 'evidence_quote': QUESTION_P2}, 'ayer': {'statement': 'Creadas ayer.', 'origin': 'user', 'evidence_quote': 'se crearon ayer'}}
        self.assertEqual(temporal_period_lost(QUESTION_P2, {'criteria': criteria}), [])

    def test_a_population_quote_does_not_count_as_keeping_it(self):
        criteria = {'population': {'statement': 'Facturas de ayer.', 'origin': 'user', 'evidence_quote': QUESTION_P2}}
        self.assertEqual(temporal_period_lost(QUESTION_P2, {'criteria': criteria}), ['ayer'])

    def test_documentary_quote_does_not_count_as_keeping_it(self):
        criteria = {'x': {'statement': 'Ayer.', 'origin': 'documentation', 'evidence_quote': 'ayer'}}
        self.assertEqual(temporal_period_lost(QUESTION_P2, {'criteria': criteria}), ['ayer'])

    def test_every_period_of_the_lexicon_is_guarded(self):
        for text in ('creados hoy', 'creados ayer', 'creados antes de hoy', 'creados esta semana', 'creados en los últimos siete días'):
            with self.subTest(text=text):
                self.assertTrue(temporal_period_lost(f'¿Cuántos casos {text}?', {'criteria': {}}))

    def test_accredited_key_must_use_the_typed_period(self):
        question, statement, evidence, *_ = CASES['previous_day']
        with self.assertRaises(ValueError):
            compile_structured_query(period_query({'kind': 'column', 'column': 'priority', 'duration': None, 'operator': 'eq', 'values': ['HIGH'], 'value_quote': 'HIGH', 'value_source': 'literal', 'derivation': None}),
                                     period_scope(statement, evidence, question), SCHEMA_T, None, question=question)

    def test_questions_without_a_period_get_no_hint(self):
        self.assertEqual(temporal_period_hint('¿Cuántas facturas de Atlas hay?'), '')


class EstadoActualHoyTests(unittest.TestCase):
    OPEN_HOY = '¿Cuántos casos de Cobalto están abiertos hoy?'

    def test_readings(self):
        for question, expected in ((self.OPEN_HOY, 'state'), ('¿Cuántos casos hay hoy?', 'state'), ('¿Cuántos casos siguen abiertos hoy?', 'state'),
                                   ('¿Cuántos casos se crearon hoy?', 'event'), ('¿Cuántos casos se abrieron hoy?', 'event'), ('¿Hay casos creados hoy?', 'event'),
                                   ('¿Cuántos casos están abiertos ayer?', 'event'), ('¿Cuántos casos abiertos hoy?', 'ambiguous'), ('¿Cuántos casos de hoy?', 'ambiguous'), ('¿Cuántos casos hay?', None)):
            with self.subTest(question=question):
                self.assertEqual(temporal_reading(question), expected)

    def test_state_reading_requires_no_period(self):
        criteria = {'population': {'statement': 'Casos.', 'origin': 'user', 'evidence_quote': self.OPEN_HOY}, 'estado': {'statement': 'Abiertos.', 'origin': 'user', 'evidence_quote': 'abiertos'}}
        self.assertEqual(temporal_period_lost(self.OPEN_HOY, {'criteria': criteria}), [])

    def test_state_reading_is_not_offered_the_typed_period(self):
        criterion_value = {'statement': 'Casos abiertos hoy.', 'origin': 'user', 'evidence_quote': 'abiertos hoy'}
        self.assertIsNone(accredited_temporal_bound('estado', criterion_value, self.OPEN_HOY))

    def test_state_reading_compiles_only_the_status_filter(self):
        scope_value = {'domain': 'cobalto', 'entity': 'support.cases', 'scope_id': 's', 'criteria': {
            'population': {'statement': 'Casos.', 'origin': 'user', 'evidence_quote': self.OPEN_HOY}, 'estado': {'statement': 'Prioridad HIGH.', 'origin': 'user', 'evidence_quote': 'abiertos'}}}
        query_value = SQLStructuredQuery(operation='count', columns=[], order_by=[], limit=None, criteria=[{'key': 'population', 'conditions': []}, {'key': 'estado', 'conditions': [
            {'kind': 'column', 'column': 'priority', 'duration': None, 'operator': 'eq', 'values': ['HIGH'], 'value_quote': 'HIGH', 'value_source': None, 'derivation': None}]}])
        sql = compile_structured_query(query_value, scope_value, SCHEMA_T, None, question=self.OPEN_HOY)['sql']
        self.assertNotIn('CURRENT_DATE', sql)

    def prepare(self, question, criteria):
        candidate = {'scopes': [{'scope_id': 's', 'domain': 'atlas', 'entity': 'public.invoices', 'criteria': criteria}], 'execute_scope_ids': ['s']}
        plan = QueryPlan.model_validate_json(recorded_responses()['QueryPlan'][0])
        plan.steps[0].user_fragment = question
        orchestrator = om.OrchestratorService.__new__(om.OrchestratorService)
        orchestrator.analysis_state_service = SimpleNamespace(resolve=Mock(return_value=candidate))
        with contextlib.redirect_stdout(io.StringIO()):
            return orchestrator._prepare_sql_steps(question, plan, {'status': 'available', 'turns': []}, {'atlas': {'sql': {'configured': True}, 'monday': {'detected': False}, 'confluence': {'detected': False}}}), plan

    def test_ambiguous_today_without_a_criterion_asks_instead_of_failing(self):
        criteria = {'population': {'statement': 'Facturas de Atlas.', 'origin': 'user', 'evidence_quote': '¿Cuántas facturas de Atlas de hoy?'}}
        with self.assertRaises(ScopeClarificationRequired) as raised:
            self.prepare('¿Cuántas facturas de Atlas de hoy?', criteria)
        self.assertIn('estado actual', str(raised.exception))

    def test_state_question_passes_preparation(self):
        question = '¿Cuántas facturas de Atlas están abiertas hoy?'
        criteria = {'population': {'statement': 'Facturas de Atlas.', 'origin': 'user', 'evidence_quote': question}}
        with patch.object(om, 'bind_analysis_criteria', side_effect=lambda *a, **k: None):
            _, plan = self.prepare(question, criteria)
        self.assertIsNone(plan.steps[0].preparation_error)


R12_RECORDED = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos_r12/salida/F_periodos')
QUESTION_P7 = 'Muéstrame 3 facturas de Atlas creadas antes de hoy, con su número y su estado.'
QUESTION_P3 = '¿Cuántos casos de Cobalto se crearon esta semana?'


def r12_attempts(first, last):
    entries = [json.loads(line) for line in (R12_RECORDED / 'registro/entradas.jsonl').read_text(encoding='utf-8').splitlines()]
    replies = [json.loads(line) for line in (R12_RECORDED / 'registro/respuestas.jsonl').read_text(encoding='utf-8').splitlines()]
    found = {}
    for entry, reply in zip(entries, replies):
        if first <= entry['attempt'] <= last:
            text = next(c['text'] for o in reply['body']['output'] for c in o.get('content') or [] if c.get('text'))
            found.setdefault(entry['body']['text']['format']['name'], []).append(text)
    return found


def p7_correction(with_period):
    """Fixture: la salida grabada de P7 con population limpia y, si with_period, el periodo en su key (P7 real nunca llegó a corregirse)."""
    change = json.loads(r12_attempts(57, 57)['AnalysisChange'][0])
    population = next(item for item in change['scopes'][0]['changes'] if item['key'] == 'population')
    population.update(statement='Facturas de Atlas.', evidence_quote='facturas de Atlas')
    if with_period:
        change['scopes'][0]['changes'].append({'action': 'set', 'key': 'created_before', 'statement': 'Creadas antes de hoy.', 'origin': 'user', 'evidence_quote': 'creadas antes de hoy', 'kind': 'membership'})
    return json.dumps(change, ensure_ascii=False)


def prepare_replies(question, replies, domain='atlas'):
    plan = QueryPlan.model_validate_json(replies['QueryPlan'][0])
    plan.steps[0].user_fragment = question
    service = AnalysisStateService.__new__(AnalysisStateService)
    service.client, service.model = Client(replies), 'mock'
    orchestrator = om.OrchestratorService.__new__(om.OrchestratorService)
    orchestrator.analysis_state_service = service
    with contextlib.redirect_stdout(io.StringIO()):
        orchestrator._prepare_sql_steps(question, plan, {'status': 'available', 'turns': []}, {domain: {'sql': {'configured': True}, 'monday': {'detected': False}, 'confluence': {'detected': False}}})
    return orchestrator, plan, service


def formats(service):
    return [call['text_format'].__name__ for call in service.client.calls]


class CorreccionPeriodoPropioTests(unittest.TestCase):
    def p7(self, with_period):
        replies = r12_attempts(56, 58)
        replies['AnalysisChange'].append(p7_correction(with_period))
        return prepare_replies(QUESTION_P7, replies)

    def test_recorded_p7_uses_the_existing_correction_and_continues(self):
        _, plan, service = self.p7(True)
        self.assertEqual(formats(service), ['AnalysisChange', 'AnalysisChange', 'AnalysisStateReview'])
        step = plan.steps[0]
        self.assertIsNone(step.preparation_error)
        self.assertEqual(step.analysis_scope_id, 'atlas.invoices')
        self.assertIn('created_before', step.query)

    def test_corrected_p7_period_is_accredited_for_the_typed_bound(self):
        criterion_value = {'statement': 'Creadas antes de hoy.', 'origin': 'user', 'evidence_quote': 'creadas antes de hoy'}
        self.assertTrue(accredited_temporal_bound('created_before', criterion_value, QUESTION_P7))

    def test_correction_names_the_period_of_p7(self):
        _, _, service = self.p7(True)
        correction = service.client.calls[1]['input'][-1]['content']
        self.assertIn('«antes de hoy»', correction)
        self.assertIn('key propia', correction)
        self.assertIn('no quedó en los criterios', correction)

    def test_p7_without_the_period_again_stops_without_sql_or_count(self):
        orchestrator, plan, service = self.p7(False)
        self.assertEqual(formats(service), ['AnalysisChange', 'AnalysisChange'])
        step = plan.steps[0]
        self.assertIn('«antes de hoy»', step.preparation_error)
        self.assertIsNone(step.analysis_scope_id)
        orchestrator.sql_service = Mock()
        outcome = orchestrator._execute_step_safely(step, None)
        self.assertEqual((outcome['status'], outcome['error']['type'], outcome['result']), ('failed', 'analysis_preparation_failed', None))
        orchestrator.sql_service.ask.assert_not_called()

    def test_initially_valid_recorded_plan_adds_no_call(self):
        _, plan, service = prepare_replies(QUESTION_P3, r12_attempts(17, 19), domain='cobalto')
        self.assertEqual(formats(service), ['AnalysisChange', 'AnalysisStateReview'])
        self.assertIsNone(plan.steps[0].preparation_error)

    def cobalto(self, question, changes):
        replies = r12_attempts(17, 19)
        change = json.loads(replies['AnalysisChange'][0])
        change['scopes'][0]['changes'] = changes
        replies['AnalysisChange'] = [json.dumps(change, ensure_ascii=False)]
        return prepare_replies(question, replies, domain='cobalto')

    POPULATION = {'action': 'set', 'key': 'population', 'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': 'casos de Cobalto', 'kind': 'membership'}

    def test_question_without_period_adds_no_call(self):
        _, plan, service = self.cobalto('¿Cuántos casos de Cobalto hay?', [self.POPULATION])
        self.assertEqual(formats(service), ['AnalysisChange', 'AnalysisStateReview'])
        self.assertIsNone(plan.steps[0].preparation_error)

    def test_state_today_keeps_current_state_without_correction(self):
        _, plan, service = self.cobalto('¿Cuántos casos de Cobalto están abiertos hoy?', [self.POPULATION])
        self.assertEqual(formats(service), ['AnalysisChange', 'AnalysisStateReview'])
        self.assertIsNone(plan.steps[0].preparation_error)

    def test_ambiguous_today_asks_without_spending_the_correction(self):
        replies = r12_attempts(17, 19)
        change = json.loads(replies['AnalysisChange'][0])
        change['scopes'][0]['changes'] = [self.POPULATION]
        replies['AnalysisChange'] = [json.dumps(change, ensure_ascii=False)]
        with self.assertRaises(ScopeClarificationRequired) as raised:
            prepare_replies('¿Cuántos casos de Cobalto de hoy?', replies, domain='cobalto')
        self.assertIn('estado actual', str(raised.exception))

    def test_hint_never_pushes_a_state_or_ambiguous_reading_to_a_period(self):
        for question in ('¿Cuántos casos de Cobalto están abiertos hoy?', '¿Cuántos casos abiertos hoy?', '¿Cuántos casos de hoy?'):
            with self.subTest(question=question):
                self.assertEqual(temporal_period_hint(question), '')

    def test_final_guard_remains_if_a_candidate_ever_reaches_it(self):
        candidate = {'scopes': [{'scope_id': 's', 'domain': 'atlas', 'entity': 'public.invoices', 'criteria': {
            'population': {'statement': 'Facturas de Atlas.', 'origin': 'user', 'evidence_quote': QUESTION_P7}}}], 'execute_scope_ids': ['s']}
        plan = QueryPlan.model_validate_json(r12_attempts(56, 56)['QueryPlan'][0])
        orchestrator = om.OrchestratorService.__new__(om.OrchestratorService)
        orchestrator.analysis_state_service = SimpleNamespace(resolve=Mock(return_value=candidate))
        with contextlib.redirect_stdout(io.StringIO()):
            orchestrator._prepare_sql_steps(QUESTION_P7, plan, {'status': 'available', 'turns': []}, {'atlas': {'sql': {'configured': True}, 'monday': {'detected': False}, 'confluence': {'detected': False}}})
        self.assertIn('no quedó en los criterios', plan.steps[0].preparation_error)


if __name__ == '__main__':
    unittest.main(verbosity=1)
