"""Límite «antes de hoy» en la vía estructurada (sin red ni LLM)."""
from verificar_vinculo_valor_fila import *

import copy
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from openai.lib._parsing._responses import type_to_text_format_param

from backend.app.models.sql_models import (
    SQLCondition, SQLGenerationResult, SQLStructuredQuery, SQLTemporalCondition, SQLTemporalCriterionBinding,
)
from backend.app.services import sql_service as sm
from backend.app.services import text_to_sql_service as tts
from backend.app.services.sql_operation_facts_service import temporal_reference, uses_current_time
from backend.app.services.structured_sql_service import (
    accredited_temporal_bound, assert_repair_preserves_conditions, compile_structured_query, is_simple_count_query,
)


class TemporalQuery(SQLStructuredQuery):
    criteria: list[SQLTemporalCriterionBinding]


QUESTION = '¿Cuántos casos de Cobalto se crearon antes de hoy?'
SCHEMA_T = {'domain': 'cobalto', 'tables': [{'qualified_name': 'support.cases', 'columns': [
    {'name': 'created_at', 'type': 'timestamp without time zone'}, {'name': 'issue_date', 'type': 'date'},
    {'name': 'priority', 'type': 'text'}, {'name': 'attempts', 'type': 'integer'}],
    'categorical_values': {'priority': ['HIGH', 'LOW']}}]}


def criterion(statement='Casos creados antes de hoy.', evidence='se crearon antes de hoy', origin='user'):
    return {'statement': statement, 'origin': origin, 'evidence_quote': evidence}


def scope(bound=None, **extra):
    return {'domain': 'cobalto', 'entity': 'support.cases', 'scope_id': 's',
            'criteria': {'population': {'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': QUESTION},
                         'antes': bound or criterion(), **extra}}


def condition(**changes):
    return {'kind': 'column', 'column': 'created_at', 'duration': None, 'operator': 'lt', 'values': [], 'value_quote': 'antes de hoy',
            'value_source': 'before_current_day', 'derivation': None, **changes}


def query(*conditions, extra=()):
    return TemporalQuery(operation='count', columns=[], order_by=[], limit=None, criteria=[
        {'key': 'population', 'conditions': []}, {'key': 'antes', 'conditions': list(conditions)}, *extra])


def compile_(q=None, s=None, question=QUESTION):
    return compile_structured_query(q or query(condition()), s or scope(), SCHEMA_T, None, question=question)


class AntesDeHoyCompilacionTests(unittest.TestCase):
    def test_before_today_compiles_to_the_strict_day_boundary(self):
        self.assertEqual(compile_()['sql'], 'SELECT COUNT(*) AS count\nFROM support.cases\nWHERE ("created_at" < CURRENT_DATE);')

    def test_boundary_is_strict_not_inclusive(self):
        self.assertNotIn('<=', compile_()['sql'])

    def test_date_column_is_allowed(self):
        self.assertIn('"issue_date" < CURRENT_DATE', compile_(query(condition(column='issue_date')))['sql'])

    def test_combines_with_other_filters_as_conjunction(self):
        extra = {'prioridad': {'statement': 'Prioridad HIGH.', 'origin': 'user', 'evidence_quote': 'HIGH'}}
        q = query(condition(), extra=[{'key': 'prioridad', 'conditions': [
            {'kind': 'column', 'column': 'priority', 'duration': None, 'operator': 'eq', 'values': ['HIGH'], 'value_quote': 'HIGH', 'value_source': None, 'derivation': None}]}])
        sql = compile_(q, scope(**extra))['sql']
        self.assertIn('("created_at" < CURRENT_DATE)', sql)
        self.assertIn("\"priority\" = 'HIGH'", sql)
        self.assertIn('AND', sql)

    def test_compiled_sql_exposes_the_verified_utc_day(self):
        sql = compile_()['sql']
        self.assertTrue(uses_current_time(sql))
        reference = temporal_reference(sql, '2026-11-08T01:00:12.1Z', {'tables': []}, '2026-11-08')
        self.assertEqual((reference['day_basis'], reference['day_verified']), ('utc_transaction_day', True))

    def test_stored_binding_is_reused_in_a_follow_up_without_the_expression(self):
        first = compile_()
        follow = {**scope(), 'selection_contract': first['selection_contract']}
        q = TemporalQuery(operation='count', columns=[], order_by=[], limit=None, criteria=[{'key': 'population', 'conditions': []}])
        self.assertIn('CURRENT_DATE', compile_(q, follow, question='¿Y cuántos son en total?')['sql'])

    def test_repair_cannot_remove_the_bound(self):
        before = {'criteria': [{'key': 'antes', 'conditions': [condition()]}]}
        assert_repair_preserves_conditions(before, before)
        with self.assertRaises(ValueError):
            assert_repair_preserves_conditions(before, {'criteria': [{'key': 'antes', 'conditions': []}]})
        with self.assertRaises(ValueError):
            assert_repair_preserves_conditions(before, {'criteria': [{'key': 'antes', 'conditions': [condition(value_source='literal')]}]})


class AntesDeHoyActivacionIndebidaTests(unittest.TestCase):
    def rejected(self, q=None, s=None, question=QUESTION):
        with self.assertRaises(ValueError):
            compile_(q, s, question)

    def test_without_the_question_it_is_not_accredited(self):
        self.rejected(question=None)

    def test_only_a_model_statement_does_not_activate_it(self):
        self.rejected(question='¿Cuántos casos de Cobalto hay?')
        self.rejected(s=scope(criterion(evidence='hay casos')), question='¿Cuántos casos de Cobalto hay?')

    def test_evidence_must_contain_the_expression(self):
        self.rejected(s=scope(criterion(evidence='se crearon')))

    def test_statement_must_contain_the_expression(self):
        self.rejected(s=scope(criterion(statement='Casos recientes.')))

    def test_documentary_criterion_cannot_use_it(self):
        self.rejected(s=scope(criterion(origin='documentation')))

    def test_population_cannot_use_it(self):
        self.assertIsNone(accredited_temporal_bound('population', criterion(), QUESTION))

    def test_negated_expression_is_not_accredited(self):
        question = '¿Cuántos casos no se crearon antes de hoy?'
        self.rejected(s=scope(criterion(statement='Casos no creados antes de hoy.', evidence='no se crearon antes de hoy')), question=question)
        self.rejected(question=question)  # la cita acotada no esconde la negación de la pregunta

    def test_other_time_expressions_are_not_accredited(self):
        for text in ('antes de hoy hace 2 días', 'antes de hoy y desde ayer', 'antes de hoy de esta semana'):
            with self.subTest(text=text):
                self.assertIsNone(accredited_temporal_bound('antes', criterion(statement=f'Casos {text}.'), QUESTION))

    def test_other_expressions_alone_are_not_accredited(self):
        # Ajuste: «hoy» es ahora un periodo admitido; la prueba de sus variantes está en verificar_periodos_relativos.
        for text in ('antes de ayer', 'después de hoy', 'antes de hoyos'):
            with self.subTest(text=text):
                self.assertIsNone(accredited_temporal_bound('antes', criterion(statement=f'Casos {text}.', evidence=text), f'¿Cuántos casos {text}?'))

    def test_only_operator_lt(self):
        for operator in ('le', 'gt', 'ge', 'eq', 'ne'):
            with self.subTest(operator=operator):
                self.rejected(query(condition(operator=operator)))

    def test_values_must_be_empty(self):
        self.rejected(query(condition(values=['2026-01-01'])))

    def test_quote_must_be_the_expression(self):
        self.rejected(query(condition(value_quote='hoy')))

    def test_non_temporal_or_unauthorized_columns(self):
        self.rejected(query(condition(column='priority')))
        self.rejected(query(condition(column='attempts')))
        self.rejected(query(condition(column='secreto')))

    def test_duration_condition_cannot_use_it(self):
        self.rejected(query(condition(kind='duration', column=None, duration={
            'start_column': 'created_at', 'end_column': 'created_at', 'status_column': 'priority', 'finished_values': [], 'running_values': [], 'unit': 'hours', 'evidence_quote': 'x'})))

    def test_derivation_cannot_accompany_it(self):
        self.rejected(query(condition(derivation={'meaning': 'zero', 'expression_quote': 'x'})))

    def test_current_date_as_a_literal_value_stays_quoted(self):
        q = query(condition(value_source='literal', values=['CURRENT_DATE']))
        try:
            sql = compile_(q)['sql']
        except ValueError:
            return
        self.assertIn("'CURRENT_DATE'", sql)
        self.assertNotIn('< CURRENT_DATE', sql)

    def test_base_condition_model_rejects_the_source(self):
        with self.assertRaises(ValueError):
            SQLCondition.model_validate(condition())


def t_scope_text(question, scope_value):
    return f'{question}\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\nAplica.\n{json.dumps(scope_value, ensure_ascii=False)}'


class ConteoEstructuradoObligatorioTests(unittest.TestCase):
    FREE_SQL = 'SELECT COUNT(*) FROM support.cases c WHERE c.created_at < CURRENT_DATE'

    def generation(self, explanation):
        return SQLGenerationResult(answerable=True, structured_query=None, sql=self.FREE_SQL, tables_used=['support.cases'], explanation=explanation)

    def test_free_sql_count_with_current_date_is_still_a_simple_count(self):
        self.assertTrue(is_simple_count_query(self.FREE_SQL, scope()))

    def test_model_declaration_does_not_disable_structured_query(self):
        service = sm.SQLService.__new__(sm.SQLService)
        for explanation in ('Se necesita habilitar el modo SQL.', 'structured_query no aplica: requiere SQL completo.', ''):
            with self.subTest(explanation=explanation), self.assertRaises(sm.StructuredCountRequired):
                service._execute_checked(self.generation(explanation), t_scope_text(QUESTION, scope()), 'cobalto', None)

    def test_generation_flag_is_not_settable_from_the_model_output(self):
        self.assertNotIn('_requires_full_sql', SQLGenerationResult.model_fields)


def payload_for(question, scope_value):
    return tts.build_sql_request_payload(t_scope_text(question, scope_value), 'cobalto', None, schema_context=None)


class FormatoSolicitudesTests(unittest.TestCase):
    def schema_of(self, payload):
        result = tts.initial_generation_format(payload, SCHEMA_T)
        return type_to_text_format_param(result)['schema'], result

    def test_accredited_request_offers_the_typed_bound(self):
        payload = payload_for(QUESTION, scope())
        self.assertEqual(payload['accredited_temporal_bounds']['antes']['value_source'], 'before_current_day')
        self.assertIn('before_current_day', json.dumps(self.schema_of(payload)[0]))
        self.assertIn('accredited_temporal_bounds', json.dumps(tts.build_sql_messages(payload), ensure_ascii=False))

    def test_ordinary_count_has_no_key_and_no_typed_bound(self):
        ordinary = {'domain': 'cobalto', 'entity': 'support.cases', 'scope_id': 's', 'criteria': {
            'population': {'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': 'casos'},
            'prioridad': {'statement': 'Prioridad HIGH.', 'origin': 'user', 'evidence_quote': 'HIGH'}}}
        payload = payload_for('¿Cuántos casos HIGH hay?', ordinary)
        self.assertNotIn('accredited_temporal_bounds', payload)
        self.assertNotIn('before_current_day', json.dumps(self.schema_of(payload)[0]))

    def test_ordinary_count_still_compiles_with_literal_values(self):
        extra = {'prioridad': {'statement': 'Prioridad HIGH.', 'origin': 'user', 'evidence_quote': 'HIGH'}}
        ordinary = {'domain': 'cobalto', 'entity': 'support.cases', 'scope_id': 's', 'criteria': {
            'population': {'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': 'casos'}, **extra}}
        q = SQLStructuredQuery(operation='count', columns=[], order_by=[], limit=None, criteria=[{'key': 'population', 'conditions': []}, {'key': 'prioridad', 'conditions': [
            {'kind': 'column', 'column': 'priority', 'duration': None, 'operator': 'eq', 'values': ['HIGH'], 'value_quote': 'HIGH', 'value_source': None, 'derivation': None}]}])
        sql = compile_structured_query(q, ordinary, SCHEMA_T)['sql']
        self.assertEqual(sql, "SELECT COUNT(*) AS count\nFROM support.cases\nWHERE (\"priority\" = 'HIGH');")

    def recorded(self):
        folder = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/revalidacion_r8/salida/F2_c5/registro')
        entries = [json.loads(line)['body'] for line in (folder / 'entradas.jsonl').read_text(encoding='utf-8').splitlines()]
        return next(e for e in entries if e.get('text', {}).get('format', {}).get('name') == 'EntitySQLGenerationResult')

    def test_recorded_r8_request_is_unchanged_for_requests_without_the_bound(self):
        body = self.recorded()
        schema = body['text']['format']['schema']
        keys = tuple(schema['$defs']['ContractBinding']['properties']['key']['enum'])
        columns = schema['$defs']['EntityOrderItem']['properties']['column']['enum']
        scope_value = {'domain': 'atlas', 'entity': 'public.invoices', 'scope_id': 's',
                       'criteria': {key: {'statement': 'x', 'origin': 'user', 'evidence_quote': 'x'} for key in keys}}
        table = {'domain': 'atlas', 'tables': [{'qualified_name': 'public.invoices', 'columns': [{'name': c, 'type': 'text'} for c in columns]}]}
        result = tts.initial_generation_format({'analysis_scope': scope_value, 'current_question': 'x'}, table)
        self.assertEqual(type_to_text_format_param(result)['schema'], schema)

    def test_system_prompt_is_the_recorded_one(self):
        self.assertEqual(self.recorded()['input'][0]['content'], tts.SYSTEM_PROMPT)


class PresentacionAntesDeHoyTests(unittest.TestCase):
    ROOT = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/revalidacion_r9/salida')

    def step(self, reference):
        compiled = compile_()
        result = {'selection_contract': compiled['selection_contract'], 'generated_sql': compiled['sql'], 'rows': [{'count': 40}]}
        if reference:
            result['temporal_reference'] = reference
        return {'s': {'status': 'success', 'tool': 'sql_query', 'domain': 'cobalto', 'result': result}}

    def reference(self, **changes):
        return {'instant_utc': '2026-11-08T19:43:28.8Z', 'session_time_zone': 'UTC', 'zones_applied_by_sql': [], 'day_basis': 'utc_transaction_day',
                'transaction_day_utc': '2026-11-08', 'day_verified': True, 'columns_without_documented_zone': [], 'schema_available': True,
                'relative_bounds': [{'key': 'antes', 'column': 'created_at', 'period': 'before_current_day', 'lower': None, 'upper': 'CURRENT_DATE', 'from': None, 'to': '2026-11-08'}], **changes}

    def text(self, reference):
        from backend.app.services.execution_scope_service import scope_descriptions
        return ' '.join(scope_descriptions(self.step(reference)))

    def test_shows_the_complete_bound_with_the_verified_day(self):
        text = self.text(self.reference())
        self.assertIn('created_at, antes de hoy: anterior a 2026-11-08 00:00 UTC (excluido)', text)
        self.assertNotIn('menor que', text)

    def test_is_coherent_with_the_temporal_note(self):
        from backend.app.services.execution_scope_service import append_scope
        answer = append_scope('Hay 40.', self.step(self.reference()))
        self.assertIn('anterior a 2026-11-08 00:00 UTC', answer)
        self.assertIn('**Criterios aplicados**', answer)

    def test_never_states_a_day_that_was_not_verified(self):
        for reference in (self.reference(day_verified=False), None):
            with self.subTest(reference=reference):
                text = self.text(reference)
                self.assertIn('created_at, antes de hoy (límites no comprobados)', text)
                self.assertNotIn('2026-11-08', text)

    def test_does_not_state_a_zone_for_the_column(self):
        self.assertNotIn('created_at está', self.text(self.reference()))

    def test_ordinary_less_than_is_unchanged(self):
        from backend.app.services.execution_scope_service import scope_descriptions
        contract = {'bindings': {'k': {'criterion': {}, 'binding': {'conditions': [
            {'kind': 'column', 'column': 'attempts', 'operator': 'lt', 'values': ['3'], 'value_source': None}]}}}}
        steps = {'s': {'status': 'success', 'tool': 'sql_query', 'domain': 'cobalto', 'result': {'selection_contract': contract}}}
        self.assertIn('attempts: menor que 3', ' '.join(scope_descriptions(steps)))

    def recorded(self, turn):
        return json.loads((self.ROOT / turn / 'resultado_interno.json').read_text(encoding='utf-8'))

    def test_recorded_answers_change_only_in_the_bound_line(self):
        from backend.app.services.execution_scope_service import append_scope
        # Las respuestas grabadas con r9 no traen límites evaluados: el texto debe declararlos no comprobados.
        for turn, before, after in (('F3_temporal/T1', 'created_at: menor que', 'created_at, antes de hoy (límites no comprobados)'),
                                    ('F3_temporal/T2', 'created_at: menor que', 'created_at, antes de hoy (límites no comprobados)')):
            with self.subTest(turn=turn):
                result = self.recorded(turn)
                body = result['answer'].split('\n\n**Criterios aplicados**')[0]
                rebuilt = append_scope(body, result['steps'])
                self.assertEqual(rebuilt, result['answer'].replace(before, after))

    def test_recorded_e6_answer_is_unchanged(self):
        from backend.app.services.execution_scope_service import append_scope
        result = self.recorded('F4_e6/E6_r1')
        body = result['answer'].split('\n\n**Criterios aplicados**')[0]
        self.assertEqual(append_scope(body, result['steps']), result['answer'])

    def test_recorded_compilation_and_requests_do_not_depend_on_the_text(self):
        result = self.recorded('F3_temporal/T1')
        step = result['steps']['step_1']
        self.assertEqual(compile_structured_query(
            query(condition()), {**step['result'].get('analysis_scope', {}), **scope()}, SCHEMA_T, None, question=QUESTION)['sql'], step['result']['generated_sql'])
        registry = self.ROOT / 'F3_temporal/registro/entradas.jsonl'
        entries = [json.loads(line)['body'] for line in registry.read_text(encoding='utf-8').splitlines()]
        generation = next(e for e in entries if e.get('text', {}).get('format', {}).get('name') == 'EntitySQLGenerationResult')
        self.assertEqual(generation['input'][0]['content'], tts.SYSTEM_PROMPT)
        self.assertNotIn('límites no comprobados', json.dumps(entries, ensure_ascii=False))

    def test_evidence_for_the_model_is_independent_of_the_text(self):
        steps = self.step(self.reference())
        steps['s'].update({'step_id': 's', 'query': None, 'depends_on': [], 'error': None})
        steps['s']['result'].update({'columns': ['count'], 'tables': [], 'row_count': 1, 'returned_row_count': 1, 'total_row_count': 1, 'truncated': False})
        with contextlib.redirect_stdout(io.StringIO()):
            payload, _ = SynthesisService.__new__(SynthesisService)._build_evidence(steps)
        self.assertNotIn('00:00 UTC', str(payload))

    def test_only_the_composition_functions_use_the_text(self):
        services = Path('backend/app/services')
        users = sorted(p.name for p in services.glob('*.py') if ' OLD' not in p.name and 'backup' not in p.name and 'scope_descriptions' in p.read_text(encoding='utf-8'))
        self.assertEqual(users, ['execution_scope_service.py'])

    def test_stored_answer_never_reaches_the_planner(self):
        from backend.app.services.planner_service import prepare_planner_context
        context = {'status': 'available', 'turns': [{'status': 'success', 'answer': 'created_at: antes de 2026-11-08', 'analysis_state': None, 'executions': []}]}
        self.assertNotIn('antes de 2026-11-08', json.dumps(prepare_planner_context(context), ensure_ascii=False, default=str))


if __name__ == '__main__':
    unittest.main(verbosity=1)
