"""D1 y D2 de la validación de periodos: literales temporales explícitos y periodo perdido en el estado (sin red ni LLM)."""
from verificar_periodos_relativos import *

import copy
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.app.models.planner_models import QueryPlan
from backend.app.services import orchestrator_service as om
from backend.app.services.analysis_state_service import AnalysisStateService
from backend.app.services.conversation_clarification_service import ScopeClarificationRequired
from backend.app.models.planner_models import PendingClarificationPlan
from backend.app.services import sql_service as sql_service_module
from backend.app.services.text_to_sql_service import build_sql_messages, build_sql_request_payload
from backend.app.services.structured_sql_service import temporal_period_hint, temporal_period_lost, temporal_periods_to_clarify, temporal_reading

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


R13_RECORDED = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos_r13/salida/F_periodos')
# Orden de ejecución real: cada generación SQL grabada y el turno que la produjo.
R13_GENERATIONS = (('P1', 6, None), ('P2', 14, None), ('P3', 21, None), ('P3b_respuesta_fijada', 29, 'P3'), ('P4', 36, None), ('P5', 43, None),
                   ('P6_respuesta_fijada', 51, 'P5'), ('P7', 58, None), ('P8', 65, None))
_R13_CACHE = {}


def r13_log():
    if not _R13_CACHE:
        entries = [json.loads(line) for line in (R13_RECORDED / 'registro/entradas.jsonl').read_text(encoding='utf-8').splitlines()]
        replies = [json.loads(line) for line in (R13_RECORDED / 'registro/respuestas.jsonl').read_text(encoding='utf-8').splitlines()]
        for entry, reply in zip(entries, replies):
            _R13_CACHE[entry['attempt']] = (entry, next(c['text'] for o in reply['body']['output'] for c in o.get('content') or [] if c.get('text')))
    return _R13_CACHE


def r13_internal(name):
    return json.loads((R13_RECORDED / name / 'resultado_interno.json').read_text(encoding='utf-8'))


def recorded_schema(text, domain):
    """El esquema autorizado que recibió el generador, reconstruido desde su propia solicitud grabada."""
    tables = []
    for line in text.splitlines():
        table = re.fullmatch(r'TABLE (\S+)', line)
        field = re.fullmatch(r'  - (\w+): ([^,]+), (?:NOT )?NULL(?: — (.*))?', line)
        if table:
            tables.append({'qualified_name': table[1], 'columns': [], 'categorical_values': {}})
        elif field and tables:
            tables[-1]['columns'].append({'name': field[1], 'type': field[2]})
            allowed = re.search(r'\[Valores permitidos: ([^\]]+)\]', field[3] or '')
            if allowed:
                tables[-1]['categorical_values'][field[1]] = [item.strip() for item in allowed[1].split(',')]
    return {'domain': domain, 'tables': tables}


def r13_replay(name, attempt, previous):
    """Compila la salida real del generador sobre el ámbito real de ese turno."""
    entry, reply = r13_log()[attempt]
    request = json.loads(entry['body']['input'][-1]['content'])
    scope_value = copy.deepcopy(r13_internal(name)['analysis_state']['scopes'][0])
    scope_value.pop('selection_contract', None)
    if previous:
        scope_value['selection_contract'] = copy.deepcopy(r13_internal(previous)['analysis_state']['scopes'][0]['selection_contract'])
    query_value = TemporalQuery.model_validate(json.loads(reply)['structured_query'])
    return request['current_question'], scope_value, compile_structured_query(query_value, scope_value, recorded_schema(request['authorized_schema'], scope_value['domain']), None, question=request['current_question'])


def recorded_sql(name):
    return r13_internal(name)['steps']['step_1']['result']['generated_sql']


def attempts_of(name):
    return [json.loads(line)['attempt'] for line in (R13_RECORDED / name / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]


def r13_state_replies(name):
    found = {}
    for attempt in attempts_of(name):
        entry, text = r13_log()[attempt]
        found.setdefault(entry['body']['text']['format']['name'], []).append(text)
    return found


class RepeticionSecuenciasGrabadasTests(unittest.TestCase):
    """Las salidas reales de r13 sobre el código actual: lo que no cambia conserva su evidencia."""

    def test_recorded_generations_compile_to_the_same_sql_except_the_repeated_condition(self):
        for name, attempt, previous in R13_GENERATIONS[:-1]:
            with self.subTest(name=name):
                self.assertEqual(r13_replay(name, attempt, previous)[2]['sql'], recorded_sql(name))

    def test_recorded_p8_no_longer_repeats_the_status_condition(self):
        sql = r13_replay(*R13_GENERATIONS[-1])[2]['sql']
        self.assertEqual(sql.count('"status" IN'), 1)
        self.assertEqual(sql, recorded_sql('P8').replace("\n  AND (\"status\" IN ('OPEN', 'IN_PROGRESS'))", ''))

    def test_recorded_scopes_keep_their_periods(self):
        for name, attempt, previous in R13_GENERATIONS:
            with self.subTest(name=name):
                question, scope_value, _ = r13_replay(name, attempt, previous)
                self.assertEqual(temporal_period_lost(question, scope_value), [])
                self.assertEqual(temporal_periods_to_clarify(question, scope_value), [])

    def test_recorded_bounds_are_unchanged(self):
        for name, attempt, previous in R13_GENERATIONS:
            with self.subTest(name=name):
                recorded = r13_internal(name)['steps']['step_1']['result'].get('temporal_reference') or {}
                expected = [{field: item[field] for field in ('key', 'column', 'period', 'lower', 'upper')} for item in recorded.get('relative_bounds') or []]
                self.assertEqual(r13_replay(name, attempt, previous)[2]['relative_bounds'], expected)

    def test_recorded_state_phase_makes_the_same_calls(self):
        domains = {'P1': 'cobalto', 'P2': 'atlas', 'P3': 'cobalto', 'P4': 'atlas', 'P5': 'cobalto', 'P7': 'atlas', 'P8': 'cobalto'}
        for name, domain in domains.items():
            with self.subTest(name=name):
                replies = r13_state_replies(name)
                question = r13_internal(name)['question']
                expected = [item for item in (r13_log()[attempt][0]['body']['text']['format']['name'] for attempt in attempts_of(name)) if item in ('AnalysisChange', 'AnalysisStateReview')]
                _, plan, service = prepare_replies(question, replies, domain=domain)
                self.assertEqual(formats(service), expected)
                self.assertIsNone(plan.steps[0].preparation_error)

    def test_recorded_corrections_are_requested_with_the_same_text(self):
        for name, domain in (('P1', 'cobalto'), ('P2', 'atlas')):
            with self.subTest(name=name):
                _, _, service = prepare_replies(r13_internal(name)['question'], r13_state_replies(name), domain=domain)
                recorded = [r13_log()[attempt][0] for attempt in attempts_of(name) if r13_log()[attempt][0]['body']['text']['format']['name'] == 'AnalysisChange']
                self.assertEqual(service.client.calls[1]['input'][-1]['content'], recorded[1]['body']['input'][-1]['content'])

    def test_recorded_state_question_was_not_offered_a_period(self):
        self.assertNotIn('accredited_temporal_bounds', r13_log()[65][0]['body']['input'][-1]['content'])


class RecorridoDesdeEstadoTests(unittest.TestCase):
    '''Desde el estado de análisis hasta la compilación, con el código actual y las salidas reales de r13: reproducción offline, no ejecución real.'''

    DOMAINS = {'P1': 'cobalto', 'P2': 'atlas', 'P3': 'cobalto', 'P3b_respuesta_fijada': 'cobalto', 'P4': 'atlas', 'P5': 'cobalto', 'P6_respuesta_fijada': 'cobalto', 'P7': 'atlas', 'P8': 'cobalto'}
    CLARIFICATIONS = {'P3b_respuesta_fijada': 'P3b', 'P6_respuesta_fijada': 'P6'}

    def replay(self, name):
        '''Plan grabado -> estado (resolve, guardas, vínculo) -> solicitud SQL -> compilación de la salida real del generador.'''
        replies, domain, internal = r13_state_replies(name), self.DOMAINS[name], r13_internal(name)
        plan_text = replies.get('PendingClarificationPlan', replies.get('QueryPlan'))[0]
        plan = (PendingClarificationPlan if 'PendingClarificationPlan' in replies else QueryPlan).model_validate_json(plan_text)
        turns, original = [], None
        if name in self.CLARIFICATIONS:
            pending = r13_internal(self.CLARIFICATIONS[name])
            turns = [{'question': pending['question'], 'analysis_state': pending['analysis_state'], 'pending_clarification': pending['pending_clarification']}]
            original = internal['question']
        service = AnalysisStateService.__new__(AnalysisStateService)
        service.client, service.model = Client(replies), 'mock'
        orchestrator = om.OrchestratorService.__new__(om.OrchestratorService)
        orchestrator.analysis_state_service = service
        catalog = {domain: {'sql': {'configured': True}, 'monday': {'detected': False}, 'confluence': {'detected': False}}}
        with contextlib.redirect_stdout(io.StringIO()):
            orchestrator._prepare_sql_steps(internal.get('resolved_question') or internal['question'], plan, {'status': 'available', 'turns': turns}, catalog, original_question=original)
        return plan.steps[0], domain, service

    def generation(self, name):
        attempt = next(item[1] for item in R13_GENERATIONS if item[0] == name)
        entry, reply = r13_log()[attempt]
        return entry['body']['input'], json.loads(reply)

    def payload(self, name):
        step, domain, service = self.replay(name)
        self.assertIsNone(step.preparation_error)
        recorded_input, _ = self.generation(name)
        schema_text = json.loads(recorded_input[-1]['content'])['authorized_schema']
        return build_sql_request_payload(step.query, domain, None, schema_context=schema_text), recorded_input, schema_text, domain, service

    def test_state_phase_of_every_case_prepares_the_step_with_the_recorded_calls(self):
        for name in self.DOMAINS:
            with self.subTest(name=name):
                step, _, service = self.replay(name)
                self.assertIsNone(step.preparation_error)
                expected = [r13_log()[attempt][0]['body']['text']['format']['name'] for attempt in attempts_of(name)]
                self.assertEqual(formats(service), [item for item in expected if item in ('AnalysisChange', 'AnalysisStateReview')])

    def test_rebuilt_sql_request_is_the_recorded_contract(self):
        for name in self.DOMAINS:
            with self.subTest(name=name):
                payload, recorded_input, *_ = self.payload(name)
                rebuilt = build_sql_messages(dict(payload))
                self.assertEqual(rebuilt[0]['content'], recorded_input[0]['content'])
                self.assertEqual(rebuilt[1]['content'], recorded_input[1]['content'])

    def test_rebuilt_request_offers_the_recorded_period(self):
        for name in self.DOMAINS:
            with self.subTest(name=name):
                payload, recorded_input, *_ = self.payload(name)
                recorded = json.loads(recorded_input[-1]['content'])
                self.assertEqual(payload['current_question'], recorded['current_question'])
                self.assertEqual(payload.get('accredited_temporal_bounds'), recorded.get('accredited_temporal_bounds'))

    def test_state_to_compilation_gives_the_recorded_sql_and_bounds(self):
        for name in self.DOMAINS:
            with self.subTest(name=name):
                payload, recorded_input, schema_text, domain, _ = self.payload(name)
                _, reply = self.generation(name)
                compiled = compile_structured_query(TemporalQuery.model_validate(reply['structured_query']), payload['analysis_scope'], recorded_schema(schema_text, domain), None, question=payload['current_question'])
                expected = recorded_sql(name) if name != 'P8' else recorded_sql(name).replace("\n  AND (\"status\" IN ('OPEN', 'IN_PROGRESS'))", '')
                self.assertEqual(compiled['sql'], expected)
                reference = r13_internal(name)['steps']['step_1']['result'].get('temporal_reference') or {}
                self.assertEqual(compiled['relative_bounds'], [{field: item[field] for field in ('key', 'column', 'period', 'lower', 'upper')} for item in reference.get('relative_bounds') or []])


class P8FrenteAmbiguoTests(unittest.TestCase):
    '''La regla que separa P8 de D5: el backend solo aclara si la frase no fija la lectura.'''

    P8 = '¿Cuántos casos de Cobalto están abiertos hoy?'
    D5 = '¿Cuántos casos de Cobalto abiertos hoy?'
    CRITERIA = {'population': {'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': 'casos de Cobalto'},
                'status': {'statement': 'Casos abiertos.', 'origin': 'user', 'evidence_quote': 'abiertos hoy'},
                'date_scope': {'statement': 'Casos vigentes hoy.', 'origin': 'user', 'evidence_quote': 'hoy'}}

    def test_the_verb_fixes_the_reading(self):
        self.assertEqual(temporal_reading(self.P8), 'state')
        self.assertEqual(temporal_reading(self.D5), 'ambiguous')

    def test_with_the_same_criteria_only_the_form_without_verb_asks(self):
        scope_value = {'criteria': self.CRITERIA}
        self.assertEqual(temporal_periods_to_clarify(self.P8, scope_value), [])
        self.assertEqual(temporal_periods_to_clarify(self.D5, scope_value), ['hoy'])

    def test_neither_form_is_offered_a_creation_period_silently(self):
        self.assertIsNone(accredited_temporal_bound('date_scope', self.CRITERIA['date_scope'], self.P8))
        self.assertEqual(temporal_period_lost(self.P8, {'criteria': self.CRITERIA}), [])

    def test_recorded_p8_is_answered_without_a_backend_clarification(self):
        step, _, _ = RecorridoDesdeEstadoTests().replay('P8')
        self.assertIsNone(step.preparation_error)
        self.assertEqual(step.analysis_scope_id, r13_internal('P8')['analysis_state']['execute_scope_ids'][0])

    def test_recorded_interpreter_output_on_the_form_without_verb_asks(self):
        replies = r13_state_replies('P8')
        change = json.loads(replies['AnalysisChange'][0])
        for scope_change in change['scopes']:
            for item in scope_change['changes']:
                if item.get('evidence_quote') and 'están abiertos hoy' in item['evidence_quote']:
                    item['evidence_quote'] = item['evidence_quote'].replace('están abiertos hoy', 'abiertos hoy')
                if item.get('evidence_quote') == self.P8:
                    item['evidence_quote'] = self.D5
        replies['AnalysisChange'] = [json.dumps(change, ensure_ascii=False)]
        with self.assertRaises(ScopeClarificationRequired):
            prepare_replies(self.D5, replies, domain='cobalto')


class LecturaPeriodoCierreTests(unittest.TestCase):
    def test_creation_period_and_current_state_are_told_apart(self):
        for question, expected in (('¿Cuántos casos están cerrados hoy?', 'state'), ('¿Cuántos casos siguen cerrados hoy?', 'state'), ('¿Cuántas facturas están registradas hoy?', 'state'),
                                   ('¿Cuántos casos se están creando hoy?', 'event'), ('¿Cuántos casos se cerraron hoy?', 'event'), ('¿Cuántos casos cerrados hoy?', 'event'),
                                   ('¿Cuántos casos están cerrados ayer?', 'event'), ('¿Cuántos casos abiertos hoy?', 'ambiguous')):
            with self.subTest(question=question):
                self.assertEqual(temporal_reading(question), expected)

    def test_withdrawn_period_is_not_requested(self):
        for question in ('Quita el filtro de ayer', 'Elimina el periodo de esta semana', 'Ignora lo de hoy', '¿Y sin el filtro de ayer?', 'Sin contar los de ayer, ¿cuántos casos hay?'):
            with self.subTest(question=question):
                self.assertIsNone(temporal_reading(question))
                self.assertEqual(temporal_period_lost(question, {'criteria': {}}), [])
                self.assertEqual(temporal_period_hint(question), '')

    def test_words_that_only_look_like_a_withdrawal_keep_the_period(self):
        for question in ('¿Cuántos casos sin asignar se crearon ayer?', '¿Cuántas facturas retiradas se crearon ayer?', '¿No se crearon casos ayer?'):
            with self.subTest(question=question):
                self.assertEqual(temporal_period_lost(question, {'criteria': {}}), ['ayer'])

    def test_withdrawal_is_never_accredited_as_a_period(self):
        criterion_value = {'statement': 'Filtro de ayer.', 'origin': 'user', 'evidence_quote': 'filtro de ayer'}
        self.assertIsNone(accredited_temporal_bound('k', criterion_value, 'Quita el filtro de ayer'))

    def test_a_quote_without_the_period_in_its_statement_does_not_keep_it(self):
        question = '¿Cuántos casos de prioridad HIGH se crearon ayer?'
        criteria = {'priority': {'statement': 'Casos de prioridad HIGH.', 'origin': 'user', 'evidence_quote': question}}
        self.assertEqual(temporal_period_lost(question, {'criteria': criteria}), ['ayer'])
        criteria['ayer'] = {'statement': 'Creados ayer.', 'origin': 'user', 'evidence_quote': 'se crearon ayer'}
        self.assertEqual(temporal_period_lost(question, {'criteria': criteria}), [])

    def test_period_named_differently_still_counts_when_it_is_the_same_period(self):
        question = '¿Cuántas facturas se crearon en los últimos siete días?'
        criteria = {'periodo': {'statement': 'Creadas en los últimos 7 días.', 'origin': 'user', 'evidence_quote': 'los últimos siete días'}}
        self.assertEqual(temporal_period_lost(question, {'criteria': criteria}), [])

    def prepare(self, question, scope_value):
        candidate = {'scopes': [scope_value], 'execute_scope_ids': [scope_value['scope_id']]}
        plan = QueryPlan.model_validate_json(r12_attempts(56, 56)['QueryPlan'][0])
        plan.steps[0].user_fragment = question
        orchestrator = om.OrchestratorService.__new__(om.OrchestratorService)
        orchestrator.analysis_state_service = SimpleNamespace(resolve=Mock(return_value=candidate))
        with contextlib.redirect_stdout(io.StringIO()), patch.object(om, 'bind_analysis_criteria', side_effect=lambda *a, **k: None):
            orchestrator._prepare_sql_steps(question, plan, {'status': 'available', 'turns': []}, {'atlas': {'sql': {'configured': True}, 'monday': {'detected': False}, 'confluence': {'detected': False}}})
        return plan

    AMBIGUOUS = '¿Cuántos casos abiertos hoy?'

    def scope_value(self, **extra):
        return {'scope_id': 's', 'domain': 'atlas', 'entity': 'public.invoices', 'criteria': {
            'population': {'statement': 'Casos.', 'origin': 'user', 'evidence_quote': 'casos'},
            'hoy': {'statement': 'Casos abiertos hoy.', 'origin': 'user', 'evidence_quote': 'abiertos hoy'}}, **extra}

    def test_ambiguous_reading_asks_even_if_the_interpreter_chose_a_key(self):
        with self.assertRaises(ScopeClarificationRequired) as raised:
            self.prepare(self.AMBIGUOUS, self.scope_value())
        self.assertIn('«hoy»', str(raised.exception))

    def test_ambiguous_reading_of_a_period_already_held_does_not_ask(self):
        binding = {'criterion': {}, 'binding': {'conditions': [{'value_source': 'current_day'}]}}
        plan = self.prepare(self.AMBIGUOUS, self.scope_value(selection_contract={'version': 1, 'bindings': {'hoy': binding}}))
        self.assertIsNone(plan.steps[0].preparation_error)

    def test_ambiguous_reading_of_another_stored_period_asks(self):
        binding = {'criterion': {}, 'binding': {'conditions': [{'value_source': 'previous_day'}]}}
        with self.assertRaises(ScopeClarificationRequired):
            self.prepare(self.AMBIGUOUS, self.scope_value(selection_contract={'version': 1, 'bindings': {'hoy': binding}}))

    def test_withdrawal_passes_preparation_without_a_period(self):
        scope_value = {'scope_id': 's', 'domain': 'atlas', 'entity': 'public.invoices', 'criteria': {'population': {'statement': 'Facturas.', 'origin': 'user', 'evidence_quote': 'facturas'}}}
        self.assertIsNone(self.prepare('Quita el filtro de ayer', scope_value).steps[0].preparation_error)

    def test_repeated_identical_conditions_are_emitted_once_and_others_are_kept(self):
        status = {'kind': 'column', 'column': 'priority', 'duration': None, 'operator': 'eq', 'values': ['HIGH'], 'value_quote': 'HIGH', 'value_source': None, 'derivation': None}
        scope_value = {'domain': 'cobalto', 'entity': 'support.cases', 'scope_id': 's', 'criteria': {
            'population': {'statement': 'Casos.', 'origin': 'user', 'evidence_quote': 'casos'}, 'a': {'statement': 'Prioridad HIGH.', 'origin': 'user', 'evidence_quote': 'HIGH'},
            'b': {'statement': 'Vigentes HIGH.', 'origin': 'user', 'evidence_quote': 'HIGH'}, 'c': {'statement': 'Otra LOW.', 'origin': 'user', 'evidence_quote': 'LOW'}}}
        other = {**status, 'values': ['LOW'], 'value_quote': 'LOW'}
        query_value = SQLStructuredQuery(operation='count', columns=[], order_by=[], limit=None, criteria=[{'key': 'population', 'conditions': []}, {'key': 'a', 'conditions': [status]}, {'key': 'b', 'conditions': [status]}, {'key': 'c', 'conditions': [other]}])
        compiled = compile_structured_query(query_value, scope_value, SCHEMA_T, None, question='casos HIGH LOW')
        self.assertEqual(compiled['sql'].count("'HIGH'"), 1)
        self.assertEqual(compiled['sql'].count("'LOW'"), 1)
        self.assertEqual({check['key'] for check in compiled['checks']}, {'population', 'a', 'b', 'c'})
        self.assertEqual(set(compiled['selection_contract']['bindings']), {'population', 'a', 'b', 'c'})


class PeriodoViaTipadaTests(unittest.TestCase):
    def payload(self, bounds):
        return {'analysis_scope': {'criteria': {}, 'domain': 'atlas', 'entity': 'public.invoices'}, 'current_question': 'q', **({'accredited_temporal_bounds': bounds} if bounds else {})}

    def run_check(self, bounds, mode):
        generation = SimpleNamespace(answerable=True, structured_query=None, sql='SELECT invoice_number FROM public.invoices', tables_used=[], _requires_full_sql=False, _generation_mode=mode)
        service = sql_service_module.SQLService.__new__(sql_service_module.SQLService)
        with patch.object(sql_service_module, 'build_sql_request_payload', return_value=self.payload(bounds)), \
                patch.object(sql_service_module, 'cached_count_query', return_value=None), patch.object(sql_service_module, 'is_simple_count_query', return_value=False), \
                patch.object(sql_service_module, 'execute_read_only_sql', side_effect=AssertionError('no debe ejecutarse')) as execute, \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                service._execute_checked(generation=generation, question='q', domain='atlas', dependency_context=None)
            except sql_service_module.StructuredCountRequired as exc:
                return 'exigido', execute, str(exc)
            except Exception as exc:
                return type(exc).__name__, execute, str(exc)
        return 'sin bloqueo', execute, ''

    def test_free_listing_with_an_accredited_period_is_not_executed(self):
        outcome, execute, message = self.run_check({'p': {'value_source': 'previous_day'}}, 'structured')
        self.assertEqual(outcome, 'exigido')
        self.assertIn('accredited_temporal_bounds', message)
        execute.assert_not_called()

    def test_backend_required_full_sql_is_not_blocked_by_this_rule(self):
        outcome, _, message = self.run_check({'p': {'value_source': 'previous_day'}}, 'sql')
        self.assertNotIn('accredited_temporal_bounds', message)
        self.assertNotEqual(outcome, 'exigido')

    def test_requests_without_a_period_are_not_blocked_by_this_rule(self):
        outcome, _, message = self.run_check({}, 'structured')
        self.assertNotIn('accredited_temporal_bounds', message)
        self.assertNotEqual(outcome, 'exigido')


if __name__ == '__main__':
    unittest.main(verbosity=1)
