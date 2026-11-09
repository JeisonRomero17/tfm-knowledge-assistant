"""D1 y D2 de la validación de periodos: literales temporales explícitos y periodo perdido en el estado (sin red ni LLM)."""
from verificar_periodos_relativos import *

import copy
import json
import re
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.app.models.planner_models import QueryPlan
from backend.app.services import orchestrator_service as om
from backend.app.services.analysis_state_service import AnalysisStateService
from backend.app.services.conversation_clarification_service import ScopeClarificationRequired, latest_pending, resolve_clarification_reply
from backend.app.models.planner_models import PendingClarificationPlan
from backend.app.services import sql_service as sql_service_module
from backend.app.services.text_to_sql_service import build_sql_messages, build_sql_request_payload
from backend.app.models.synthesis_models import SynthesisGeneration, SynthesisResult
from backend.app.services.synthesis_service import SynthesisService
from backend.app.services.structured_sql_service import (temporal_period_hint, temporal_period_lost, temporal_periods_to_clarify, temporal_reading,
                                                         temporal_state_conflict_message, temporal_state_conflicts)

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
        domains = {'P1': 'cobalto', 'P2': 'atlas', 'P3': 'cobalto', 'P4': 'atlas', 'P5': 'cobalto', 'P7': 'atlas'}  # P8: P8EstadoCoherenteTests (D10)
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

    DOMAINS = {'P1': 'cobalto', 'P2': 'atlas', 'P3': 'cobalto', 'P3b_respuesta_fijada': 'cobalto', 'P4': 'atlas', 'P5': 'cobalto', 'P6_respuesta_fijada': 'cobalto', 'P7': 'atlas'}  # P8: P8EstadoCoherenteTests (D10)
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


R14_RECORDED = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos_r14/salida/F_p8')


def r14_replies():
    entries = [json.loads(line) for line in (R14_RECORDED / 'registro/entradas.jsonl').read_text(encoding='utf-8').splitlines()]
    replies = [json.loads(line) for line in (R14_RECORDED / 'registro/respuestas.jsonl').read_text(encoding='utf-8').splitlines()]
    found = {}
    for entry, reply in zip(entries, replies):
        text = next(c['text'] for o in reply['body']['output'] for c in o.get('content') or [] if c.get('text'))
        found.setdefault(entry['body']['text']['format']['name'], []).append(text)
    return found


def without_period_key(reply):
    '''Fixture: la salida real sin su clave de solo periodo; ninguna ejecución real ha llegado a esta corrección.'''
    change = json.loads(reply)
    change['scopes'][0]['changes'] = [item for item in change['scopes'][0]['changes'] if item['key'] != 'date_scope']
    return json.dumps(change, ensure_ascii=False)


P8_TEXT = '¿Cuántos casos de Cobalto están abiertos hoy?'


def scope_with(**criteria):
    return {'scope_id': 's', 'criteria': {'population': {'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': 'casos de Cobalto'},
                                          **{key: {'statement': value[0], 'origin': 'user', 'evidence_quote': value[1]} for key, value in criteria.items()}}}


class P8EstadoCoherenteTests(unittest.TestCase):
    '''D10, con las dos salidas reales de P8: la que duplicó el estado (r13) y la que declaró answerable=false (r14).'''

    SOURCES = (('r13_estado_duplicado', lambda: r13_state_replies('P8')), ('r14_answerable_false', r14_replies))

    def run_case(self, replies, second):
        replies['AnalysisChange'] = [replies['AnalysisChange'][0], second]
        return prepare_replies(P8_TEXT, replies, domain='cobalto')

    def test_both_real_outputs_use_the_existing_correction_and_continue(self):
        for name, load in self.SOURCES:
            with self.subTest(name=name):
                replies = load()
                _, plan, service = self.run_case(replies, without_period_key(replies['AnalysisChange'][0]))
                self.assertEqual(formats(service), ['AnalysisChange', 'AnalysisChange', 'AnalysisStateReview'])
                correction = service.client.calls[1]['input'][-1]['content']
                self.assertIn('date_scope', correction)
                self.assertIn('estado actual', correction)
                step = plan.steps[0]
                self.assertIsNone(step.preparation_error)
                self.assertNotIn('date_scope', step.query)
                self.assertIn('Casos abiertos', step.query)

    def test_both_real_outputs_stop_without_sql_if_the_key_returns(self):
        for name, load in self.SOURCES:
            with self.subTest(name=name):
                replies = load()
                orchestrator, plan, service = self.run_case(replies, replies['AnalysisChange'][0])
                self.assertEqual(formats(service), ['AnalysisChange', 'AnalysisChange'])
                step = plan.steps[0]
                self.assertIn('estado actual', step.preparation_error)
                orchestrator.sql_service = Mock()
                outcome = orchestrator._execute_step_safely(step, None)
                self.assertEqual((outcome['status'], outcome['error']['type'], outcome['result']), ('failed', 'analysis_preparation_failed', None))
                orchestrator.sql_service.ask.assert_not_called()

    def test_corrected_state_generates_the_registered_filter(self):
        replies = r14_replies()
        _, plan, _ = self.run_case(replies, without_period_key(replies['AnalysisChange'][0]))
        entry, reply = r13_log()[65]
        schema_text = json.loads(entry['body']['input'][-1]['content'])['authorized_schema']
        payload = build_sql_request_payload(plan.steps[0].query, 'cobalto', None, schema_context=schema_text)
        self.assertNotIn('accredited_temporal_bounds', payload)
        generated = json.loads(reply)['structured_query']
        generated['criteria'] = [item for item in generated['criteria'] if item['key'] != 'date_scope']  # Fixture: el contrato corregido ya no pide esa clave.
        compiled = compile_structured_query(TemporalQuery.model_validate(generated), payload['analysis_scope'], recorded_schema(schema_text, 'cobalto'), None, question=payload['current_question'])
        self.assertEqual(compiled['sql'], "SELECT COUNT(*) AS count\nFROM support.cases\nWHERE (\"status\" IN ('OPEN', 'IN_PROGRESS'));")
        self.assertEqual(compiled['relative_bounds'], [])

    def test_meaning_decides_not_the_key_name_or_the_exact_quote(self):
        for key, statement, quote in (('date_scope', 'Casos abiertos hoy.', 'hoy'), ('vigencia', 'Casos vigentes hoy.', 'hoy'), ('estado', 'Casos abiertos hoy.', 'están abiertos hoy'),
                                      ('momento', 'Casos vigentes.', 'el día de hoy'), ('corte', 'Solo los de hoy.', 'de hoy'), ('vigente', 'Casos vigentes.', 'de hoy'), ('tramo', 'Casos vigentes.', 'en el hoy')):
            with self.subTest(key=key, quote=quote):
                self.assertEqual(temporal_state_conflicts(P8_TEXT, scope_with(**{key: (statement, quote)})), [key])

    def test_legitimate_state_filters_are_kept(self):
        for statement, quote in (('Casos abiertos.', 'están abiertos'), ('Casos abiertos.', 'están abiertos hoy'), ('Casos abiertos.', P8_TEXT)):
            with self.subTest(quote=quote):
                self.assertEqual(temporal_state_conflicts(P8_TEXT, scope_with(status=(statement, quote))), [])

    def test_population_cannot_carry_the_period_either(self):
        scope_value = scope_with()
        scope_value['criteria']['population'] = {'statement': 'Casos de Cobalto abiertos hoy.', 'origin': 'user', 'evidence_quote': P8_TEXT}
        self.assertEqual(temporal_state_conflicts(P8_TEXT, scope_value), ['population'])

    def test_inherited_creation_period_is_not_reviewed(self):
        inherited = scope_with(creacion=('Casos creados hoy.', 'se crearon hoy'))
        self.assertEqual(temporal_state_conflicts(P8_TEXT, scope_with(creacion=('Casos creados hoy.', 'se crearon hoy'), status=('Casos abiertos.', 'están abiertos')), inherited), [])

    def test_a_changed_key_is_reviewed_even_if_it_existed(self):
        inherited = scope_with(status=('Casos abiertos.', 'están abiertos'))
        self.assertEqual(temporal_state_conflicts(P8_TEXT, scope_with(status=('Casos abiertos hoy.', 'están abiertos hoy')), inherited), ['status'])

    def test_explicit_creation_periods_are_not_conflicts(self):
        for question, quote in (('¿Cuántos casos se crearon hoy?', 'se crearon hoy'), ('¿Cuántos casos se crearon y están abiertos hoy?', 'se crearon y están abiertos hoy'), ('¿Cuántos casos creados ayer están abiertos?', 'creados ayer')):
            with self.subTest(question=question):
                self.assertEqual(temporal_reading(question), 'event')
                self.assertEqual(temporal_state_conflicts(question, scope_with(creacion=('Casos creados hoy o ayer.', quote))), [])

    def test_questions_without_a_period_are_not_reviewed(self):
        self.assertEqual(temporal_state_conflicts('¿Cuántos casos hay?', scope_with(status=('Casos de hoy.', 'hoy'))), [])

    def test_message_names_the_period_and_the_keys(self):
        message = temporal_state_conflict_message(P8_TEXT, ['date_scope', 'vigencia'])
        for text in ('«hoy»', 'date_scope, vigencia', 'estado actual', 'Conserva los demás criterios'):
            self.assertIn(text, message)

    def test_valid_state_adds_no_call(self):
        replies = r14_replies()
        replies['AnalysisChange'] = [without_period_key(replies['AnalysisChange'][0])]
        _, plan, service = prepare_replies(P8_TEXT, replies, domain='cobalto')
        self.assertEqual(formats(service), ['AnalysisChange', 'AnalysisStateReview'])
        self.assertIsNone(plan.steps[0].preparation_error)


def recorded_r14_generation():
    return SynthesisGeneration.model_validate_json(r14_replies()['SynthesisGeneration'][0])


def generation_with(answer, used=(), resolved=False):
    return SimpleNamespace(answer=answer, used_evidence_ids=list(used), operations=[SimpleNamespace(resolved=resolved)])


class SalidaAclaracionTests(unittest.TestCase):
    '''Una pregunta que sustituye a la respuesta usa el contrato de aclaración; una imposibilidad se sigue explicando.'''

    NOT_ANSWERABLE = {'step_1': {'step_id': 'step_1', 'tool': 'sql_query', 'domain': 'cobalto', 'status': 'success', 'depends_on': [],
                                 'result': {'status': 'not_answerable', 'explanation': 'Falta precisar.', 'rows': [], 'row_count': 0, 'columns': [], 'truncated': False}}}

    def test_recorded_r14_answer_is_detected_as_a_question(self):
        generation = recorded_r14_generation()
        self.assertEqual(SynthesisService.question_replacing_answer(generation), generation.answer.strip())

    def test_recorded_r14_synthesis_returns_the_question_for_the_orchestrator(self):
        service = SynthesisService.__new__(SynthesisService)
        service.model = 'mock'
        generation = recorded_r14_generation()
        service.client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=generation))))
        with contextlib.redirect_stdout(io.StringIO()):
            result = service.synthesize(P8_TEXT, copy.deepcopy(self.NOT_ANSWERABLE))
        self.assertEqual(result.clarification_question, generation.answer.strip())
        self.assertFalse(result.evidence_sufficient)

    def test_real_answers_are_never_turned_into_questions(self):
        for name in ('P1', 'P2', 'P3', 'P4', 'P5', 'P7', 'P8', 'P3b_respuesta_fijada', 'P6_respuesta_fijada'):
            with self.subTest(name=name):
                text = next(r13_log()[attempt][1] for attempt in reversed(attempts_of(name)) if r13_log()[attempt][0]['body']['text']['format']['name'] == 'SynthesisGeneration')
                self.assertIsNone(SynthesisService.question_replacing_answer(SynthesisGeneration.model_validate_json(text)))

    def test_impossibility_stays_an_explanation(self):
        for answer in ('Las fuentes autorizadas no contienen esa información.', 'No dispongo de ese dato. ¿Quieres consultar otro proyecto?'):
            with self.subTest(answer=answer):
                self.assertIsNone(SynthesisService.question_replacing_answer(generation_with(answer)))

    def test_questions_are_detected_with_or_without_a_following_sentence(self):
        for answer in ('¿Te refieres a A o a B?', '¿A o B? Necesito esa precisión.', 'Para continuar, ¿te refieres a A o a B?', '  ¿A o B?  '):
            with self.subTest(answer=answer):
                self.assertTrue(SynthesisService.question_replacing_answer(generation_with(answer)))

    def test_an_answer_with_evidence_or_a_resolved_operation_is_kept(self):
        self.assertIsNone(SynthesisService.question_replacing_answer(generation_with('¿A o B?', used=['e1'])))
        self.assertIsNone(SynthesisService.question_replacing_answer(generation_with('¿A o B?', resolved=True)))

    def ask(self, question_text):
        ready = plan(steps=[{'step_id': 's1', 'tool': 'sql_query', 'domain': 'cobalto', 'user_fragment': P8_TEXT}])
        service = orch({'turns': []}, ready)
        service._execute_validated_plan = Mock(return_value={'status': 'success', 'answer': 'cuerpo', 'steps': {'s1': {'status': 'success'}}, 'sources': [], 'evidence_sufficient': False, 'error': None,
                                                             'plan': {}, 'question': P8_TEXT, 'clarification_question': question_text})
        service._prepare_sql_steps = Mock(return_value={'execute_scope_ids': []})
        service.plan_validator = SimpleNamespace(validate=Mock(return_value={'valid': True, 'issues': [], 'blocked': []}))
        return service, service.ask(P8_TEXT, 'conversation-A')

    def test_question_is_published_with_the_clarification_contract(self):
        service, result = self.ask('¿Te refieres a A o a B?')
        self.assertEqual(result['status'], 'clarification_required')
        self.assertEqual(result['answer'], '¿Te refieres a A o a B?')
        self.assertTrue(result['clarification']['id'])
        self.assertTrue(result['clarification']['accepts_free_text'])
        self.assertEqual(result['pending_clarification']['id'], result['clarification']['id'])
        self.assertNotIn('clarification_question', result)
        self.assertIsNone(result['evidence_sufficient'])

    def test_the_clarification_can_be_answered(self):
        _, result = self.ask('¿Te refieres a A o a B?')
        context = {'turns': [result]}
        reply, immediate = resolve_clarification_reply('Los abiertos actualmente', context, result['clarification']['id'])
        self.assertEqual((reply, immediate), ('Los abiertos actualmente', None))
        self.assertEqual(latest_pending(context)['id'], result['clarification']['id'])

    def execute(self, outcomes, **synthesis):
        question = P8_TEXT
        steps = [{'step_id': f's{index}', 'tool': 'sql_query', 'domain': 'cobalto', 'query': question, 'user_fragment': question, 'depends_on': []} for index in range(len(outcomes))]
        service = O['OrchestratorService'].__new__(O['OrchestratorService'])
        service._build_dependency_context = Mock(return_value=None)
        service._execute_step_safely = Mock(side_effect=outcomes)
        service.synthesis_service = SimpleNamespace(synthesize=Mock(return_value=SynthesisResult(answer='¿A o B?', sources=[], evidence_sufficient=False, clarification_question='¿A o B?', **synthesis)))
        helper = load_code('orchestrator_service.py', {'public_failed_query'})['public_failed_query']
        with patch.dict(O, {'re': re, 'public_failed_query': helper}), contextlib.redirect_stdout(io.StringIO()):
            return service._execute_validated_plan(question, plan(steps=steps), {}, {'valid': True}, {}, time.perf_counter())

    SUCCESS = {'status': 'success', 'result': {'status': 'not_answerable'}, 'error': None}
    FAILED = {'status': 'failed', 'result': None, 'error': {'type': 'tool_execution_error', 'message': 'Error', 'retryable': False}}

    def test_a_question_without_failures_reaches_the_orchestrator(self):
        self.assertEqual(self.execute([dict(self.SUCCESS)])['clarification_question'], '¿A o B?')

    def test_a_failed_step_is_never_turned_into_a_clarification(self):
        self.assertIsNone(self.execute([dict(self.SUCCESS), dict(self.FAILED)])['clarification_question'])

    def test_a_partial_synthesis_is_never_turned_into_a_clarification(self):
        self.assertIsNone(self.execute([dict(self.SUCCESS)], partial_synthesis=True)['clarification_question'])

    def test_ordinary_answers_keep_their_status(self):
        _, result = self.ask(None)
        self.assertEqual(result['status'], 'success')
        self.assertNotIn('clarification_question', result)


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
