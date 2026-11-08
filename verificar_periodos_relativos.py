"""Periodos relativos en la vía estructurada: hoy, ayer, antes de hoy, esta semana y últimos siete días (sin red ni LLM)."""
from verificar_limite_temporal_estructurado import *

import json
import unittest
from unittest.mock import patch

from backend.app.services import sql_executor as executor_module
from backend.app.services.execution_scope_service import scope_descriptions
from backend.app.services.structured_sql_service import RELATIVE_PERIODS, _relative_period, accredited_bound_for_request

WEEK = "date_trunc('week', CURRENT_DATE)::date"
CASES = {
    'current_day': ('¿Cuántos casos se crearon hoy?', 'Casos creados hoy.', 'se crearon hoy', 'hoy', 'eq',
                    '"created_at" >= CURRENT_DATE AND "created_at" < CURRENT_DATE + 1'),
    'previous_day': ('¿Cuántos casos se crearon ayer?', 'Casos creados ayer.', 'se crearon ayer', 'ayer', 'eq',
                     '"created_at" >= CURRENT_DATE - 1 AND "created_at" < CURRENT_DATE'),
    'before_current_day': ('¿Cuántos casos se crearon antes de hoy?', 'Casos creados antes de hoy.', 'se crearon antes de hoy', 'antes de hoy', 'lt',
                           '"created_at" < CURRENT_DATE'),
    'current_week': ('¿Cuántos casos se crearon esta semana?', 'Casos creados esta semana.', 'se crearon esta semana', 'esta semana', 'eq',
                     f'"created_at" >= {WEEK} AND "created_at" < {WEEK} + 7'),
    'last_seven_days': ('¿Cuántos casos se crearon en los últimos siete días?', 'Casos creados en los últimos siete días.', 'últimos siete días', 'últimos siete días', 'eq',
                        '"created_at" >= CURRENT_DATE - 6 AND "created_at" < CURRENT_DATE + 1'),
}


def period_condition(source, quote, operator, **changes):
    return {'kind': 'column', 'column': 'created_at', 'duration': None, 'operator': operator, 'values': [], 'value_quote': quote, 'value_source': source, 'derivation': None, **changes}


def period_scope(statement, evidence, question, **extra):
    return {'domain': 'cobalto', 'entity': 'support.cases', 'scope_id': 's', 'criteria': {
        'population': {'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': question},
        'periodo': {'statement': statement, 'origin': 'user', 'evidence_quote': evidence}, **extra}}


def period_query(condition_value, extra=()):
    return TemporalQuery(operation='count', columns=[], order_by=[], limit=None, criteria=[
        {'key': 'population', 'conditions': []}, {'key': 'periodo', 'conditions': [condition_value]}, *extra])


def compile_period(source, **changes):
    question, statement, evidence, quote, operator, _ = CASES[source]
    operator = changes.pop('operator', operator)
    return compile_structured_query(period_query(period_condition(source, quote, operator, **changes)), period_scope(statement, evidence, question), SCHEMA_T, None, question=question)


class PeriodosCompilacionTests(unittest.TestCase):
    def test_each_period_compiles_to_its_interval(self):
        for source, (*_, predicate) in CASES.items():
            with self.subTest(source=source):
                self.assertEqual(compile_period(source)['sql'], f'SELECT COUNT(*) AS count\nFROM support.cases\nWHERE ({predicate});')

    def test_digit_form_of_seven_days(self):
        question, evidence = '¿Cuántos casos se crearon en los últimos 7 días?', 'últimos 7 días'
        compiled = compile_structured_query(period_query(period_condition('last_seven_days', 'últimos 7 días', 'eq')),
                                            period_scope('Casos creados en los últimos 7 días.', evidence, question), SCHEMA_T, None, question=question)
        self.assertIn('CURRENT_DATE - 6', compiled['sql'])

    def test_today_variant(self):
        self.assertEqual(_relative_period('Casos creados el día de hoy.')[0], 'current_day')

    def test_week_starts_on_monday_through_iso_truncation(self):
        self.assertEqual(next(item for item in RELATIVE_PERIODS if item[0] == 'current_week')[3], WEEK)

    def test_bounds_are_declared_with_the_same_expressions_as_the_sql(self):
        for source in CASES:
            with self.subTest(source=source):
                compiled = compile_period(source)
                bound = compiled['relative_bounds'][0]
                self.assertEqual((bound['period'], bound['column']), (source, 'created_at'))
                self.assertIn(bound['upper'], compiled['sql'])
                if bound['lower']:
                    self.assertIn(bound['lower'], compiled['sql'])

    def test_combines_with_other_filters(self):
        question, statement, evidence, quote, operator, predicate = CASES['current_week']
        extra = {'prioridad': {'statement': 'Prioridad HIGH.', 'origin': 'user', 'evidence_quote': 'HIGH'}}
        q = period_query(period_condition('current_week', quote, operator), extra=[{'key': 'prioridad', 'conditions': [
            {'kind': 'column', 'column': 'priority', 'duration': None, 'operator': 'eq', 'values': ['HIGH'], 'value_quote': 'HIGH', 'value_source': None, 'derivation': None}]}])
        sql = compile_structured_query(q, period_scope(statement, evidence, question, **extra), SCHEMA_T, None, question=question)['sql']
        self.assertIn(f'({predicate})', sql)
        self.assertIn("(\"priority\" = 'HIGH')", sql)

    def test_listing_uses_the_same_interval(self):
        question, statement, evidence, quote, operator, predicate = CASES['previous_day']
        q = TemporalQuery(operation='list', columns=['created_at'], order_by=[], limit=5, criteria=[{'key': 'population', 'conditions': []}, {'key': 'periodo', 'conditions': [period_condition('previous_day', quote, operator)]}])
        self.assertIn(predicate, compile_structured_query(q, period_scope(statement, evidence, question), SCHEMA_T, None, question=question)['sql'])

    def test_date_column(self):
        self.assertIn('"issue_date" >= CURRENT_DATE', compile_period('current_day', column='issue_date')['sql'])


class PeriodosActivacionIndebidaTests(unittest.TestCase):
    def rejected(self, source, **changes):
        with self.assertRaises(ValueError):
            compile_period(source, **changes)

    def test_each_period_requires_its_operator(self):
        for source, (*_, operator, _predicate) in CASES.items():
            with self.subTest(source=source):
                self.rejected(source, operator='ne')

    def test_values_are_rejected(self):
        for source in CASES:
            self.rejected(source, values=['2026-01-01'])

    def test_non_temporal_and_unauthorized_columns(self):
        for column in ('priority', 'attempts', 'secreto'):
            self.rejected('current_week', column=column)

    def test_quote_must_be_the_period(self):
        self.rejected('previous_day', value_quote='hoy')

    def test_source_must_match_the_accredited_period(self):
        question, statement, evidence, _, _, _ = CASES['current_day']
        q = period_query(period_condition('previous_day', 'ayer', 'eq'))
        with self.assertRaises(ValueError):
            compile_structured_query(q, period_scope(statement, evidence, question), SCHEMA_T, None, question=question)

    def test_question_must_contain_the_period(self):
        _, statement, evidence, quote, operator, _ = CASES['current_week']
        q = period_query(period_condition('current_week', quote, operator))
        with self.assertRaises(ValueError):
            compile_structured_query(q, period_scope(statement, evidence, '¿Cuántos casos hay?'), SCHEMA_T, None, question='¿Cuántos casos hay?')

    def test_unsupported_or_mixed_expressions_are_not_periods(self):
        for text in ('antes de ayer', 'desde hoy', 'hasta hoy', 'la semana pasada', 'la próxima semana', 'este mes', 'últimos 8 días', 'últimos siete días y ayer',
                     'hoy y ayer', 'mañana', 'no se crearon hoy', 'hoyos', 'ayeres', 'hace dos días', 'hoy a las 10'):
            with self.subTest(text=text):
                self.assertIsNone(_relative_period(text))

    def test_supported_expressions_are_recognised(self):
        for text, source in (('hoy', 'current_day'), ('el día de hoy', 'current_day'), ('ayer', 'previous_day'), ('antes de hoy', 'before_current_day'),
                             ('esta semana', 'current_week'), ('últimos siete días', 'last_seven_days'), ('ultimos 7 dias', 'last_seven_days')):
            with self.subTest(text=text):
                self.assertEqual(_relative_period(text)[0], source)

    def test_documentary_and_population_criteria_cannot_use_them(self):
        criterion_value = {'statement': 'Casos de hoy.', 'origin': 'documentation', 'evidence_quote': 'hoy'}
        self.assertIsNone(accredited_temporal_bound('k', criterion_value, 'hoy'))
        self.assertIsNone(accredited_temporal_bound('population', {**criterion_value, 'origin': 'user'}, 'hoy'))

    def test_free_sql_count_is_still_rejected_for_every_period(self):
        service = sm.SQLService.__new__(sm.SQLService)
        for source, (question, statement, evidence, *_rest) in CASES.items():
            generation = SQLGenerationResult(answerable=True, structured_query=None, sql='SELECT COUNT(*) FROM support.cases c WHERE c.created_at >= CURRENT_DATE', tables_used=['support.cases'],
                                             explanation='Se necesita SQL completo para este periodo.')
            with self.subTest(source=source), self.assertRaises(sm.StructuredCountRequired):
                service._execute_checked(generation, t_scope_text(question, period_scope(statement, evidence, question)), 'cobalto', None)


class PeriodosSeguimientoTests(unittest.TestCase):
    def first(self):
        question, statement, evidence, quote, operator, _ = CASES['current_week']
        scope_value = period_scope(statement, evidence, question)
        return scope_value, compile_structured_query(period_query(period_condition('current_week', quote, operator)), scope_value, SCHEMA_T, None, question=question)

    def test_follow_up_keeps_the_relative_period_not_fixed_dates(self):
        scope_value, compiled = self.first()
        follow = {**scope_value, 'selection_contract': compiled['selection_contract']}
        q = TemporalQuery(operation='count', columns=[], order_by=[], limit=None, criteria=[{'key': 'population', 'conditions': []}])
        again = compile_structured_query(q, follow, SCHEMA_T, None, question='¿Y cuántos son en total?')
        self.assertIn(WEEK, again['sql'])
        self.assertNotRegex(again['sql'], r"\d{4}-\d{2}-\d{2}")
        self.assertEqual(again['relative_bounds'][0]['period'], 'current_week')

    def test_follow_up_request_is_offered_the_typed_period(self):
        scope_value, compiled = self.first()
        follow = {**scope_value, 'selection_contract': compiled['selection_contract']}
        payload = payload_for('¿Y cuántos son en total?', follow)
        self.assertEqual(payload['accredited_temporal_bounds']['periodo']['value_source'], 'current_week')

    def test_new_period_in_a_follow_up_replaces_the_binding(self):
        scope_value, compiled = self.first()
        question, statement, evidence, quote, operator, predicate = CASES['previous_day']
        changed = {**period_scope(statement, evidence, question), 'selection_contract': compiled['selection_contract']}
        sql = compile_structured_query(period_query(period_condition('previous_day', quote, operator)), changed, SCHEMA_T, None, question=question)['sql']
        self.assertIn(predicate, sql)
        self.assertNotIn(WEEK, sql)

    def test_uncredited_kept_binding_is_not_offered(self):
        criterion_value = {'statement': 'Prioridad HIGH.', 'origin': 'user', 'evidence_quote': 'HIGH'}
        self.assertIsNone(accredited_bound_for_request('k', criterion_value, {'selection_contract': {'version': 1, 'bindings': {'k': {'criterion': {'statement': 'Prioridad HIGH.', 'origin': 'user'}, 'binding': {'conditions': []}}}}}, 'x'))


class PeriodosLimitesMostradosTests(unittest.TestCase):
    def steps(self, source, reference):
        compiled = compile_period(source)
        result = {'selection_contract': compiled['selection_contract'], 'generated_sql': compiled['sql'], 'rows': [{'count': 0}]}
        if reference is not None:
            result['temporal_reference'] = reference
        return {'s': {'status': 'success', 'tool': 'sql_query', 'domain': 'cobalto', 'result': result}}

    def reference(self, source, start, end, **changes):
        return {'instant_utc': '2026-11-08T19:43:28.8Z', 'day_basis': 'utc_transaction_day', 'day_verified': True, 'transaction_day_utc': '2026-11-08',
                'relative_bounds': [{'key': 'periodo', 'column': 'created_at', 'period': source, 'lower': 'x' if start else None, 'upper': 'y', 'from': start, 'to': end}], **changes}

    def text(self, source, start, end, **changes):
        return ' '.join(scope_descriptions(self.steps(source, self.reference(source, start, end, **changes))))

    def test_interval_and_zone_are_shown_for_each_period(self):
        for source, name, start, end in (('current_day', 'hoy', '2026-11-08', '2026-11-09'), ('previous_day', 'ayer', '2026-11-07', '2026-11-08'),
                                         ('current_week', 'esta semana', '2026-11-02', '2026-11-09'), ('last_seven_days', 'últimos siete días', '2026-11-02', '2026-11-09')):
            with self.subTest(source=source):
                self.assertIn(f'created_at, {name}: desde {start} 00:00 UTC (incluido) hasta {end} 00:00 UTC (excluido)', self.text(source, start, end))

    def test_before_today_shows_only_its_upper_bound(self):
        self.assertIn('created_at, antes de hoy: anterior a 2026-11-08 00:00 UTC (excluido)', self.text('before_current_day', None, '2026-11-08'))

    def test_unverified_day_never_shows_limits(self):
        text = self.text('current_day', '2026-11-08', '2026-11-09', day_verified=False)
        self.assertIn('hoy (límites no comprobados)', text)
        self.assertNotIn('2026-11-08', text)

    def test_missing_bound_never_invents_limits(self):
        text = ' '.join(scope_descriptions(self.steps('current_week', {'day_verified': True, 'relative_bounds': []})))
        self.assertIn('esta semana (límites no comprobados)', text)


class PeriodosEjecutorTests(unittest.TestCase):
    class Cursor:
        description = [type('C', (), {'name': 'n'})]

        def __init__(self, answers):
            self.statements, self.answers = [], list(answers)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql):
            self.statements.append(sql)

        def fetchone(self):
            return self.answers.pop(0)

        def fetchmany(self, size):
            return [(0,)]

    def run_bounds(self, sql, bounds, answers):
        cursor = self.Cursor(answers)
        connection = unittest.mock.Mock()
        connection.cursor.return_value = cursor
        with patch.object(executor_module, 'get_connection', return_value=connection), patch.object(executor_module, 'validate_sql', return_value={'tables_used': []}):
            result = executor_module.execute_read_only_sql(sql=sql, domain='cobalto', relative_bounds=bounds)
        return cursor, result

    def test_bounds_are_read_in_the_same_transaction_before_the_query(self):
        sql = 'SELECT COUNT(*) FROM support.cases WHERE "c" >= CURRENT_DATE - 1 AND "c" < CURRENT_DATE'
        bounds = [{'key': 'k', 'column': 'c', 'period': 'previous_day', 'lower': 'CURRENT_DATE - 1', 'upper': 'CURRENT_DATE'}]
        cursor, result = self.run_bounds(sql, bounds, [('2026-11-08T01:00:00.0Z', '2026-11-08'), ('2026-11-07', '2026-11-08')])
        self.assertEqual(len(cursor.statements), 6)
        self.assertIn('(CURRENT_DATE - 1)::date::text, (CURRENT_DATE)::date::text', cursor.statements[4])
        self.assertEqual(cursor.statements[5], sql)
        self.assertEqual((result['transaction_relative_bounds'][0]['from'], result['transaction_relative_bounds'][0]['to']), ('2026-11-07', '2026-11-08'))

    def test_before_today_reads_only_the_upper_bound(self):
        sql = 'SELECT COUNT(*) FROM support.cases WHERE "c" < CURRENT_DATE'
        bounds = [{'key': 'k', 'column': 'c', 'period': 'before_current_day', 'lower': None, 'upper': 'CURRENT_DATE'}]
        _, result = self.run_bounds(sql, bounds, [('2026-11-08T01:00:00.0Z', '2026-11-08'), ('2026-11-08',)])
        self.assertEqual((result['transaction_relative_bounds'][0]['from'], result['transaction_relative_bounds'][0]['to']), (None, '2026-11-08'))

    def test_service_passes_the_compiled_bounds_to_the_executor_and_the_reference(self):
        question, statement, evidence, quote, operator, _ = CASES['previous_day']
        scope_value = period_scope(statement, evidence, question)
        generation = SQLGenerationResult(answerable=True, structured_query=period_query(period_condition('previous_day', quote, operator)), sql='', tables_used=[], explanation='')
        evaluated = [{'key': 'periodo', 'column': 'created_at', 'period': 'previous_day', 'lower': 'CURRENT_DATE - 1', 'upper': 'CURRENT_DATE', 'from': '2026-11-07', 'to': '2026-11-08'}]
        execution = {'rows': [{'count': 0}], 'columns': ['count'], 'row_count': 1, 'returned_row_count': 1, 'total_row_count': 1, 'truncated': False,
                     'transaction_instant': '2026-11-08T01:00:00.0Z', 'transaction_current_date': '2026-11-08', 'transaction_relative_bounds': evaluated}
        with patch.object(sm, 'get_domain_schema', return_value=SCHEMA_T), patch.object(sm, 'validate_sql'), patch.object(sm, 'validate_sql_operation'), \
                patch.object(sm, 'execute_read_only_sql', return_value=execution) as run:
            service = sm.SQLService.__new__(sm.SQLService)
            service.text_to_sql = None
            with contextlib.redirect_stdout(io.StringIO()):
                result = service._execute_checked(generation, t_scope_text(question, scope_value), 'cobalto', None)
        self.assertEqual(run.call_args.kwargs['relative_bounds'][0]['period'], 'previous_day')
        self.assertEqual(result['temporal_reference']['relative_bounds'], evaluated)

    def test_ordinary_query_runs_no_extra_statement(self):
        cursor, result = self.run_bounds('SELECT 1 FROM support.cases', (), [])
        self.assertEqual(len(cursor.statements), 4)
        self.assertNotIn('transaction_relative_bounds', result)


class PeriodosConsultasExistentesTests(unittest.TestCase):
    def test_full_sql_request_does_not_receive_the_accreditation(self):
        from backend.app.services.text_to_sql_service import initial_generation_format
        question, statement, evidence, *_ = CASES['current_week']
        payload = payload_for(question, period_scope(statement, evidence, question))
        plan = type('P', (), {'operation': 'other', 'count_target': 'other', 'unsupported_features': [], 'fields': []})()
        with patch.object(tts, 'grouping_dimensions', return_value=[]):
            result = initial_generation_format(payload, SCHEMA_T, plan)
        self.assertNotIn('accredited_temporal_bounds', payload)
        self.assertIs(result.model_fields['structured_query'].annotation, type(None))

    def test_requests_without_a_period_get_no_accreditation(self):
        ordinary = {'domain': 'cobalto', 'entity': 'support.cases', 'scope_id': 's', 'criteria': {
            'population': {'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': 'casos'},
            'prioridad': {'statement': 'Prioridad HIGH.', 'origin': 'user', 'evidence_quote': 'HIGH'}}}
        self.assertNotIn('accredited_temporal_bounds', payload_for('¿Cuántos casos HIGH hay?', ordinary))

    def test_recorded_e6_answer_is_unchanged(self):
        from backend.app.services.execution_scope_service import append_scope
        result = json.loads(Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/revalidacion_r9/salida/F4_e6/E6_r1/resultado_interno.json').read_text(encoding='utf-8'))
        body = result['answer'].split('\n\n**Criterios aplicados**')[0]
        self.assertEqual(append_scope(body, result['steps']), result['answer'])


if __name__ == '__main__':
    unittest.main(verbosity=1)
