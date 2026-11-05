"""Regresión acumulada: procedencia de los valores en el compilador estructurado.

Distingue cifras literales, constantes derivadas de una expresión inequívoca y
valores documentales. Simulado: respuestas del LLM, validación semántica del SQL
(LLM) y cursor de PostgreSQL. Real: compilador, SQLService.ask y su reparación,
validador SQL, execute_read_only_sql, orquestador y síntesis.
"""
from verificar_salida_peticion import *
from backend.app.models.sql_models import SQLGenerationResult
from backend.app.services import sql_service as sql_service_module
from backend.app.services.structured_sql_service import SQLCompilationError, semantic_meanings

# Caso reportado en la comprobación real; solo existe en esta prueba.
NEGATIVE_QUESTION = 'Muéstrame las facturas de Atlas cuyo importe total sea negativo.'
NEGATIVE_STATEMENT = 'Facturas de Atlas cuyo importe total sea negativo.'
COLUMNS = ['invoice_id', 'issue_date', 'status', 'total_amount']


def scope_with(statement, origin='user', key='amount_filter'):
    return {'scope_id': 'atlas.invoices', 'domain': 'atlas', 'entity': 'public.invoices', 'criteria': {
        'population': {'statement': 'Facturas de Atlas.', 'origin': 'user', 'evidence_quote': 'facturas de Atlas'},
        key: {'statement': statement, 'origin': origin, 'evidence_quote': statement}}}


def condition(operator='lt', values=('0',), column='total_amount', source=None, meaning=None, quote=None):
    item = {'kind': 'column', 'column': column, 'duration': None, 'operator': operator,
            'values': list(values), 'value_quote': ''}
    if source is not None:
        item['value_source'] = source
    if meaning is not None:
        item['derivation'] = {'meaning': meaning, 'expression_quote': quote}
    return item


def structured(*conditions, key='amount_filter'):
    return SQLStructuredQuery(operation='list', columns=COLUMNS, order_by=[], criteria=[
        {'key': 'population', 'conditions': []}, {'key': key, 'conditions': list(conditions)}])


def compile_with(statement, *conditions, origin='user'):
    return compile_structured_query(structured(*conditions), scope_with(statement, origin), ATLAS_SCHEMA)['sql']


def derived(meaning, quote, operator, values=('0',), **kwargs):
    return condition(operator, values, source='derived', meaning=meaning, quote=quote, **kwargs)


class SemanticExpressionTests(unittest.TestCase):
    def test_unambiguous_expressions_compile_to_their_constant(self):
        cases = [
            (NEGATIVE_STATEMENT, 'negative', 'importe total sea negativo', 'lt', '"total_amount" < \'0\''),
            ('Facturas con importe positivo.', 'positive', 'positivo', 'gt', '"total_amount" > \'0\''),
            ('Facturas cuyo importe no es negativo.', 'non_negative', 'no es negativo', 'ge', '"total_amount" >= \'0\''),
            ('Facturas cuyo importe no sea positivo.', 'non_positive', 'no sea positivo', 'le', '"total_amount" <= \'0\''),
            ('Facturas con importe igual a cero.', 'zero', 'cero', 'eq', '"total_amount" = \'0\''),
            ('Facturas con importe mayor que cero.', 'zero', 'cero', 'gt', '"total_amount" > \'0\''),
        ]
        for statement, meaning, quote, operator, predicate in cases:
            with self.subTest(statement=statement):
                self.assertIn(predicate, compile_with(statement, derived(meaning, quote, operator)))

    def test_meanings_detect_negation_and_ambiguity(self):
        self.assertEqual(semantic_meanings('importe negativo'), {'negative'})
        self.assertEqual(semantic_meanings('importe no negativo'), {'non_negative'})
        self.assertEqual(semantic_meanings('facturas sin importe negativo'), {'ambiguous'})
        self.assertEqual(semantic_meanings('importe distinto de cero'), {'zero'})
        self.assertEqual(semantic_meanings('importe superior a 100'), set())


class LiteralQuantityTests(unittest.TestCase):
    def test_written_figures_remain_literal(self):
        sql = compile_with('Facturas con importe mayor que 100.', condition('gt', ['100']))
        self.assertIn('"total_amount" > \'100\'', sql)
        sql = compile_with('Facturas con importe menor que 0.', condition('lt', ['0'], source='literal'))
        self.assertIn('"total_amount" < \'0\'', sql)

    def test_literal_figures_must_match_the_statement(self):
        for statement, values in (('Facturas con importe mayor que 100.', ['50']),
                                  ('Facturas con importe mayor que 100.', [])):
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    compile_with(statement, condition('gt', values))

    def test_reported_literal_zero_without_derivation_is_still_rejected(self):
        # Primer intento del log: 0 como literal sin cifra en la statement.
        with self.assertRaisesRegex(ValueError, 'value_source=derived'):
            compile_with(NEGATIVE_STATEMENT, condition('lt', ['0']))


class UnjustifiedConstantTests(unittest.TestCase):
    def assert_rejected(self, statement, item, origin='user'):
        with self.assertRaises(ValueError):
            compile_with(statement, item, origin=origin)

    def test_derived_constant_cannot_be_arbitrary(self):
        self.assert_rejected(NEGATIVE_STATEMENT, derived('negative', 'negativo', 'lt', ['5']))
        self.assert_rejected(NEGATIVE_STATEMENT, derived('negative', 'negativo', 'lt', ['0', '1']))
        self.assert_rejected(NEGATIVE_STATEMENT, derived('negative', 'negativo', 'lt', ['cero']))

    def test_operator_must_match_meaning(self):
        self.assert_rejected(NEGATIVE_STATEMENT, derived('negative', 'negativo', 'gt'))
        self.assert_rejected(NEGATIVE_STATEMENT, derived('negative', 'negativo', 'le'))

    def test_quote_and_meaning_must_be_verifiable(self):
        self.assert_rejected(NEGATIVE_STATEMENT, derived('negative', 'importe por debajo del umbral', 'lt'))
        self.assert_rejected(NEGATIVE_STATEMENT, derived('positive', 'negativo', 'gt'))
        self.assert_rejected('Facturas cuyo importe supera el promedio.', derived('negative', 'negativo', 'lt'))

    def test_negated_or_ambiguous_expressions_are_not_derived(self):
        self.assert_rejected('Facturas cuyo importe no es negativo.', derived('negative', 'negativo', 'lt'))
        self.assert_rejected('Facturas sin importe negativo.', derived('negative', 'importe negativo', 'lt'))

    def test_derivation_requires_numeric_column_and_user_criterion(self):
        self.assert_rejected('Facturas en estado negativo.', derived('negative', 'negativo', 'lt', column='status'))
        self.assert_rejected(NEGATIVE_STATEMENT, derived('negative', 'negativo', 'lt'), origin='documentation')

    def test_source_and_derivation_must_be_consistent(self):
        self.assert_rejected(NEGATIVE_STATEMENT, condition('lt', ['0'], source='derived'))
        self.assert_rejected(NEGATIVE_STATEMENT, condition('lt', ['0'], source='literal',
                                                           meaning='negative', quote='negativo'))
        self.assert_rejected(NEGATIVE_STATEMENT, condition('lt', ['0'], source='documentation'))
        self.assert_rejected('Importe documentado.', condition('lt', ['0'], source='literal'), origin='documentation')


# ---------------- Reparación e integración ----------------

LOGGED_SCOPE = {'domain': 'atlas', 'entity': 'public.invoices', 'scope_id': 'atlas.invoices', 'criteria': {
    'population': {'origin': 'user', 'statement': 'Facturas electrónicas procesadas por Atlas.',
                   'evidence_quote': 'facturas de Atlas'},
    'amount_total_negative': {'statement': NEGATIVE_STATEMENT, 'origin': 'user', 'evidence_quote': NEGATIVE_QUESTION}},
    'selection_contract': {'domain': 'atlas', 'entity': 'public.invoices', 'version': 1, 'bindings': {
        'population': {'binding': {'key': 'population', 'conditions': []},
                       'criterion': {'origin': 'user', 'statement': 'Facturas electrónicas procesadas por Atlas.'}}}}}


def generation(*conditions):
    return SQLGenerationResult.model_validate({
        'answerable': True, 'sql': '', 'tables_used': [], 'explanation': 'Listado.',
        'structured_query': {'operation': 'list', 'columns': COLUMNS, 'order_by': [], 'limit': None, 'criteria': [
            {'key': 'population', 'conditions': []},
            {'key': 'amount_total_negative', 'conditions': list(conditions)}]}})


LOGGED_FIRST = generation(condition('lt', ['0']))
LOGGED_REPAIR = generation(condition('lt', []))
NULL_REPAIR = generation(condition('not_null', []))
DERIVED_REPAIR = generation(derived('negative', 'importe total sea negativo', 'lt'))


def bound_question():
    state = {'execute_scope_ids': ['atlas.invoices'], 'scopes': [copy.deepcopy(LOGGED_SCOPE)]}
    proposed = plan(steps=[{'step_id': 'step_1', 'tool': 'sql_query', 'domain': 'atlas',
                            'analysis_scope_id': 'atlas.invoices', 'query': NEGATIVE_QUESTION}])
    bind_analysis_criteria(proposed, state)
    return proposed.steps[0].query


def sql_pipeline(first, repair, rows=()):
    """SQLService real; LLM y cursor simulados. Devuelve servicio, cursores y ejecutor."""
    service = SQLService.__new__(SQLService)
    service.text_to_sql = Mock(generate=Mock(return_value=first.model_copy(deep=True)),
                               repair=Mock(return_value=repair.model_copy(deep=True)))
    cursors = []

    def execute(sql, domain, max_rows=100):
        cursor = FakeCursor(COLUMNS, list(rows))
        connection = FakeConnection(cursor)
        with patch.object(executor_module, 'get_connection', return_value=connection):
            result = executor_module.execute_read_only_sql(sql=sql, domain=domain, max_rows=max_rows)
        cursors.append(cursor)
        return result
    executor = Mock(side_effect=execute)
    patches = [patch.object(sql_service_module, 'get_domain_schema', return_value=copy.deepcopy(ATLAS_SCHEMA)),
               patch.object(sql_service_module, 'validate_sql_operation', return_value=None),
               patch.object(sql_service_module, 'execute_read_only_sql', executor)]
    return service, cursors, executor, patches


class RepairPreservationTests(unittest.TestCase):
    def run_ask(self, repair):
        service, cursors, executor, patches = sql_pipeline(LOGGED_FIRST, repair)
        output = io.StringIO()
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(output):
            for item in patches:
                stack.enter_context(item)
            try:
                return service.ask(bound_question(), 'atlas'), executor, output.getvalue(), service
            except ValueError as exc:
                return exc, executor, output.getvalue(), service

    def test_logged_repair_that_drops_the_operand_is_rejected(self):
        error, executor, log, service = self.run_ask(LOGGED_REPAIR)
        self.assertIsInstance(error, SQLCompilationError)
        self.assertIn('eliminó una comparación o su operando', str(error))
        self.assertIn('[SQL REPAIR REJECTED]', log)
        executor.assert_not_called()
        # El error enviado a la reparación indica cómo conservar la condición.
        sent = service.text_to_sql.repair.call_args.kwargs['database_error']
        self.assertIn('value_source=derived', sent)
        self.assertIn('No elimines el valor ni la condición', sent)

    def test_repair_cannot_replace_comparison_with_null_check(self):
        error, executor, _, _ = self.run_ask(NULL_REPAIR)
        self.assertIsInstance(error, SQLCompilationError)
        executor.assert_not_called()

    def test_repair_with_justified_constant_executes(self):
        result, executor, _, _ = self.run_ask(DERIVED_REPAIR)
        self.assertNotIsInstance(result, Exception)
        self.assertTrue(result['sql_repaired'])
        self.assertIn('("total_amount" < \'0\')', result['generated_sql'])
        executor.assert_called_once()

    def test_prompt_states_value_sources_without_case_specifics(self):
        from backend.app.services.text_to_sql_service import SYSTEM_PROMPT
        rule = SYSTEM_PROMPT.split('PROCEDENCIA DE LOS VALORES (value_source):', 1)[1]
        for fragment in ('literal:', 'derived:', 'documentation:', 'No elimines el operando'):
            self.assertIn(fragment, rule)
        for specific in ('Atlas', 'factura', 'total_amount', 'importe'):
            self.assertNotIn(specific, rule)


class NegativeAmountIntegrationTests(unittest.TestCase):
    def test_reported_request_reaches_executor_and_synthesis_with_empty_result(self):
        service, cursors, executor, patches = sql_pipeline(LOGGED_FIRST, DERIVED_REPAIR, rows=())
        orchestrator = OrchestratorService.__new__(OrchestratorService)
        orchestrator.sql_service = service
        orchestrator.synthesis_service = synthesis_service(
            answer='No hay facturas de Atlas con importe total negativo.', used=['step_1_sql'])
        proposed = QueryPlan(reasoning='prueba', status='ready', steps=[
            PlanStep(step_id='step_1', tool='sql_query', domain='atlas', query=bound_question())])
        output = io.StringIO()
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(output):
            for item in patches:
                stack.enter_context(item)
            result = orchestrator._execute_validated_plan(
                question=NEGATIVE_QUESTION, plan=proposed, catalog={'atlas': {'sql': {'configured': True}}},
                validation={'valid': True}, monday_contexts={}, start_time=time.perf_counter())
        self.assertEqual(result['status'], 'success')
        self.assertTrue(result['evidence_sufficient'])
        self.assertTrue(result['answer'].startswith('No hay facturas de Atlas con importe total negativo.'))
        # El backend añade el criterio realmente aplicado, no un aviso de límite.
        self.assertIn('**Criterios aplicados**', result['answer'])
        # El ejecutor real recibió la condición conservada y devolvió vacío.
        executed = [s for s in cursors[0].statements if s.lstrip().upper().startswith('SELECT')]
        self.assertEqual(len(executed), 1)
        self.assertIn('("total_amount" < \'0\')', executed[0])
        # La síntesis recibió un resultado vacío completo.
        sent = orchestrator.synthesis_service.client.responses.parse.call_args.kwargs['input']
        evidence = json.loads(sent.split('EVIDENCIA RECUPERADA POR EL SISTEMA:', 1)[1]
                              .split('Genera una respuesta final', 1)[0])
        item = next(e for e in evidence if e.get('step_id') == 'step_1')
        self.assertIs(item['empty_result'], True)
        self.assertEqual({k: item['result_summary'][k] for k in ('returned_count', 'total_count', 'truncated',
                                                               'metadata_consistent')},
                         {'returned_count': 0, 'total_count': 0, 'truncated': False, 'metadata_consistent': True})
        size_lines = [line for line in output.getvalue().splitlines() if line.startswith('[RESULT SIZE]')]
        self.assertEqual(len(size_lines), 1)
        self.assertNotIn('Resultados limitados o no confirmados', result['answer'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
