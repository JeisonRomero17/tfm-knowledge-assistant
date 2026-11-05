"""Regresión acumulada: dirección de ordenación y cambio de representación.

Incluye una reproducción del fallo real (listado con la fecha más reciente):
el código real de TextToSQLService (plan de salida, generación y reparación),
SQLService, compilador, validador SQL, execute_read_only_sql, orquestador y
síntesis. Solo están simuladas las respuestas del LLM, copiadas del log, y el
cursor de PostgreSQL. Cada respuesta simulada se valida con el formato real que
el código pide al modelo, como haría la salida estructurada.
"""
from verificar_suficiencia_operaciones import *
from pydantic import ValidationError
from backend.app.models.sql_models import SQLOrderItem
from backend.app.services import text_to_sql_service as tts_module
from backend.app.services.text_to_sql_service import TextToSQLService, initial_generation_format
from backend.app.services.structured_sql_service import (
    SQLCompilationError, assert_repair_preserves_output)

# Caso reportado en la comprobación real; solo existe en esta prueba.
QUESTION = 'Muéstrame las 3 facturas de Atlas con la fecha de emisión más reciente.'
INVOICES = {'domain': 'atlas', 'tables': [{'qualified_name': 'public.invoices', 'columns': [
    {'name': n, 'type': t} for n, t in [('invoice_id', 'integer'), ('invoice_number', 'text'),
                                        ('issue_date', 'date'), ('status', 'text'),
                                        ('total_amount', 'numeric')]],
    'categorical_values': {'status': ['ISSUED', 'PAID', 'REJECTED']}}]}
SCOPE = {'scope_id': 'atlas.invoices', 'domain': 'atlas', 'entity': 'public.invoices', 'criteria': {
    'population': {'statement': 'Facturas electrónicas procesadas por Atlas.', 'origin': 'user',
                   'evidence_quote': QUESTION}}}
FILTERED_SCOPE = copy.deepcopy(SCOPE)
FILTERED_SCOPE['criteria']['status'] = {'statement': 'Estado REJECTED.', 'origin': 'user',
                                        'evidence_quote': 'rechazadas'}
LOGGED_PLAN = {'count_target': 'none', 'operation': 'list', 'fields': [
    {'request_quote': 'las 3 facturas', 'columns': ['public.invoices.invoice_id', 'public.invoices.invoice_number'],
     'resolved': True, 'derivation': 'none'},
    {'request_quote': 'la fecha de emisión más reciente', 'columns': ['public.invoices.issue_date'],
     'resolved': True, 'derivation': 'none'}],
    'unsupported_features': [], 'explanation': 'Listado de 3 facturas por fecha de emisión.'}


def structured(order_by, limit=3, columns=('invoice_id', 'invoice_number', 'issue_date'), criteria=None):
    return {'answerable': True, 'sql': '', 'tables_used': [], 'explanation': 'Listado.',
            'structured_query': {'operation': 'list', 'columns': list(columns), 'order_by': order_by,
                                 'criteria': criteria or [{'key': 'population', 'conditions': []}],
                                 'limit': limit}}


def free_sql(sql):
    return {'answerable': True, 'sql': sql, 'structured_query': None,
            'tables_used': ['public.invoices'], 'explanation': 'SQL completo.'}


LOGGED_FIRST = structured(['issue_date'])
LOGGED_REPAIR = structured(['issue_date DESC'])
DESC_REPAIR = structured([{'column': 'issue_date', 'direction': 'desc'}])
SQL_REPAIR = free_sql('SELECT i.invoice_id, i.invoice_number, i.issue_date\nFROM public.invoices AS i\n'
                      'ORDER BY i.issue_date DESC\nLIMIT 3;')
REVIEW_ERROR = ('Operación SQL rechazada: La ordenación no respeta ‘fecha de emisión más reciente’: '
                '`ORDER BY "issue_date"` está en ascendente implícito; debe ser descendente.')
ROWS = [(30, 'INV-1030', '2026-09-30'), (29, 'INV-1029', '2026-09-29'), (28, 'INV-1028', '2026-09-28')]


def bound(scope=SCOPE, question=QUESTION):
    return question + '\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\n' + json.dumps(scope, ensure_ascii=False)


def llm(*outputs):
    """Cliente simulado: cada salida se valida con el text_format real pedido."""
    queue = list(outputs)
    formats = []

    def parse(**kwargs):
        formats.append(kwargs['text_format'])
        data = queue.pop(0)
        if isinstance(data, Exception):
            raise data
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))
    return SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))), formats


def pipeline(first, repair, operation_errors=(None,), rows=ROWS):
    """SQLService y TextToSQLService reales con LLM y cursor simulados."""
    generator = TextToSQLService.__new__(TextToSQLService)
    generator.model = 'mock'
    generator.client, formats = llm(LOGGED_PLAN, first, *([repair] if repair is not None else []))
    service = SQLService.__new__(SQLService)
    service.text_to_sql = generator
    cursors = []

    def execute(sql, domain, max_rows=100):
        cursor = FakeCursor(['invoice_id', 'invoice_number', 'issue_date'], list(rows))
        with patch.object(executor_module, 'get_connection', return_value=FakeConnection(cursor)):
            result = executor_module.execute_read_only_sql(sql=sql, domain=domain, max_rows=max_rows)
        cursors.append(cursor)
        return result
    executor = Mock(side_effect=execute)
    patches = [
        patch.object(tts_module, 'build_sql_context', return_value='esquema autorizado'),
        patch.object(tts_module, 'get_domain_schema', return_value=copy.deepcopy(INVOICES)),
        patch.object(sql_service_module, 'get_domain_schema', return_value=copy.deepcopy(INVOICES)),
        patch.object(sql_service_module, 'validate_sql_operation', side_effect=list(operation_errors)),
        patch.object(sql_service_module, 'validate_sql_semantics', return_value=None),
        patch.object(sql_service_module, 'execute_read_only_sql', executor),
    ]
    return service, generator, formats, executor, cursors, patches


def ask(service, patches, question=None):
    output = io.StringIO()
    with contextlib.ExitStack() as stack, contextlib.redirect_stdout(output):
        for item in patches:
            stack.enter_context(item)
        try:
            return service.ask(question or bound(), 'atlas'), output.getvalue()
        except Exception as exc:
            return exc, output.getvalue()


class DescendingRepresentationTests(unittest.TestCase):
    # 1. Orden descendente solicitado y representación compatible.
    def test_structured_format_represents_direction_explicitly(self):
        payload = {'analysis_scope': SCOPE}
        plan = tts_module.RequestedOutputPlan.model_validate(LOGGED_PLAN)
        fmt = initial_generation_format(payload, INVOICES, plan)
        parsed = fmt.model_validate(DESC_REPAIR)
        self.assertEqual(parsed.structured_query.order_by[0].model_dump(),
                         {'column': 'issue_date', 'direction': 'desc'})
        sql = compile_structured_query(parsed.structured_query, SCOPE, INVOICES)['sql']
        self.assertTrue(sql.endswith('ORDER BY "issue_date" DESC\nLIMIT 3;'))

    def test_unsupported_ordering_selects_full_sql(self):
        payload = {'analysis_scope': SCOPE}
        plan = tts_module.RequestedOutputPlan.model_validate(
            {**LOGGED_PLAN, 'unsupported_features': ['explicit_null_order']})
        fmt = initial_generation_format(payload, INVOICES, plan)
        self.assertIs(fmt.model_fields['structured_query'].annotation, type(None))
        fmt.model_validate(SQL_REPAIR)
        with self.assertRaises(ValidationError):
            fmt.model_validate(DESC_REPAIR)

    def test_prompts_describe_direction_without_case_specifics(self):
        from backend.app.services.text_to_sql_service import SYSTEM_PROMPT, OUTPUT_PLAN_PROMPT
        self.assertIn('order_by contiene elementos {column, direction}', SYSTEM_PROMPT)
        self.assertIn('Nunca escribas la dirección ni otro SQL dentro de column', SYSTEM_PROMPT)
        self.assertIn('ORDER BY DESC por columnas físicas también', OUTPUT_PLAN_PROMPT)
        for specific in ('Atlas', 'factura', 'issue_date'):
            self.assertNotIn(specific, SYSTEM_PROMPT.split('order_by contiene elementos', 1)[1][:400])

    # 3. Orden ascendente con el comportamiento anterior.
    def test_ascending_order_keeps_previous_sql(self):
        for order_by in (['issue_date'], [{'column': 'issue_date', 'direction': 'asc'}]):
            with self.subTest(order_by=order_by):
                query = SQLStructuredQuery.model_validate(structured(order_by)['structured_query'])
                sql = compile_structured_query(query, SCOPE, INVOICES)['sql']
                self.assertTrue(sql.endswith('ORDER BY "issue_date"\nLIMIT 3;'))
        # Asignación directa heredada (sin validación): sigue siendo asc.
        query = SQLStructuredQuery.model_validate(structured([])['structured_query'])
        query.order_by = ['issue_date']
        self.assertIn('ORDER BY "issue_date"\n', compile_structured_query(query, SCOPE, INVOICES)['sql'])

    # 5. Rechazo de SQL incrustado en nombres de columna.
    def test_sql_inside_column_names_is_rejected(self):
        payload = {'analysis_scope': SCOPE}
        fmt = initial_generation_format(payload, INVOICES, tts_module.RequestedOutputPlan.model_validate(LOGGED_PLAN))
        with self.assertRaises(ValidationError):
            fmt.model_validate(LOGGED_REPAIR)
        for injected in ('issue_date DESC', 'issue_date; DROP TABLE public.invoices', '"issue_date" DESC'):
            with self.subTest(injected=injected):
                query = SQLStructuredQuery.model_validate(structured([injected])['structured_query'])
                with self.assertRaisesRegex(ValueError, 'Columna no autorizada'):
                    compile_structured_query(query, SCOPE, INVOICES)
                query = SQLStructuredQuery.model_validate(structured([], columns=[injected])['structured_query'])
                with self.assertRaisesRegex(ValueError, 'Columna no autorizada'):
                    compile_structured_query(query, SCOPE, INVOICES)
        with self.assertRaises(ValidationError):
            SQLOrderItem(column='issue_date', direction='descending')


class RepairRepresentationTests(unittest.TestCase):
    # 2. Plan de salida sin unsupported_features: rechazo y reparación válida.
    def test_logged_run_is_repaired_with_explicit_direction(self):
        service, generator, formats, executor, cursors, patches = pipeline(
            LOGGED_FIRST, DESC_REPAIR, operation_errors=(ValueError(REVIEW_ERROR), None))
        result, log = ask(service, patches)
        self.assertNotIsInstance(result, Exception, log)
        self.assertTrue(result['sql_repaired'])
        self.assertTrue(result['generated_sql'].endswith('ORDER BY "issue_date" DESC\nLIMIT 3;'))
        executor.assert_called_once()
        self.assertEqual([row['invoice_id'] for row in result['rows']], [30, 29, 28])
        # La reparación usa el contrato restringido, no un formato libre.
        self.assertEqual(formats[-1].__name__, 'EntitySQLGenerationResult')
        repair_input = json.loads(generator.client.responses.parse.call_args.kwargs['input'][-1]['content'])
        self.assertIn('puede cambiar de representación', repair_input['repair_instruction'])

    def test_logged_repair_with_direction_inside_column_cannot_be_produced(self):
        # Con salida estructurada estricta el modelo no puede devolver ese
        # valor; aquí la validación del formato real lo rechaza.
        service, _, formats, executor, _, patches = pipeline(
            LOGGED_FIRST, LOGGED_REPAIR, operation_errors=(ValueError(REVIEW_ERROR), None))
        result, _ = ask(service, patches)
        self.assertIsInstance(result, ValidationError)
        executor.assert_not_called()

    def test_repair_can_switch_to_full_sql(self):
        service, _, _, executor, _, patches = pipeline(
            LOGGED_FIRST, SQL_REPAIR, operation_errors=(ValueError(REVIEW_ERROR), None))
        result, log = ask(service, patches)
        self.assertNotIsInstance(result, Exception, log)
        self.assertIn('ORDER BY i.issue_date DESC', result['generated_sql'])
        executor.assert_called_once()

    # 4. Conservación de filtros, campos, orden y límite al cambiar de representación.
    def test_switch_must_keep_limit_fields_and_order(self):
        broken = {
            'límite': 'SELECT invoice_id, invoice_number, issue_date FROM public.invoices ORDER BY issue_date DESC;',
            'límite distinto': ('SELECT invoice_id, invoice_number, issue_date FROM public.invoices '
                                'ORDER BY issue_date DESC LIMIT 5;'),
            'campo invoice_number': 'SELECT invoice_id, issue_date FROM public.invoices ORDER BY issue_date DESC LIMIT 3;',
            'orden por issue_date': 'SELECT invoice_id, invoice_number, issue_date FROM public.invoices LIMIT 3;',
        }
        for expected, sql in broken.items():
            with self.subTest(expected=expected):
                service, _, _, executor, _, patches = pipeline(
                    LOGGED_FIRST, free_sql(sql), operation_errors=(ValueError(REVIEW_ERROR), None))
                result, log = ask(service, patches)
                self.assertIsInstance(result, SQLCompilationError)
                self.assertIn(expected.split(' distinto')[0], str(result))
                self.assertIn('[SQL REPAIR REJECTED]', log)
                executor.assert_not_called()

    def test_switch_keeps_real_filters(self):
        criteria = [{'key': 'population', 'conditions': []},
                    {'key': 'status', 'conditions': [{'kind': 'column', 'column': 'status', 'duration': None,
                                                      'operator': 'eq', 'values': ['REJECTED'],
                                                      'value_quote': 'rechazadas'}]}]
        question = bound(FILTERED_SCOPE, 'Muéstrame las 3 facturas rechazadas de Atlas con la fecha de emisión más reciente.')
        first = structured(['issue_date'], criteria=criteria)
        dropped = free_sql('SELECT invoice_id, invoice_number, issue_date FROM public.invoices '
                           'ORDER BY issue_date DESC LIMIT 3;')
        kept = free_sql("SELECT invoice_id, invoice_number, issue_date FROM public.invoices "
                        "WHERE status = 'REJECTED' ORDER BY issue_date DESC LIMIT 3;")
        service, _, _, executor, _, patches = pipeline(first, dropped, operation_errors=(ValueError(REVIEW_ERROR), None))
        result, _ = ask(service, patches, question)
        self.assertIsInstance(result, SQLCompilationError)
        self.assertIn('filtro sobre status', str(result))
        executor.assert_not_called()
        service, _, _, executor, _, patches = pipeline(first, kept, operation_errors=(ValueError(REVIEW_ERROR), None))
        result, log = ask(service, patches, question)
        self.assertNotIsInstance(result, Exception, log)
        executor.assert_called_once()
        # Estructurado a estructurado: el filtro y el límite también se conservan.
        no_limit = structured([{'column': 'issue_date', 'direction': 'desc'}], limit=None, criteria=criteria)
        service, _, _, executor, _, patches = pipeline(first, no_limit, operation_errors=(ValueError(REVIEW_ERROR), None))
        result, _ = ask(service, patches, question)
        self.assertIsInstance(result, SQLCompilationError)
        self.assertIn('límite', str(result))

    def test_direction_change_alone_is_a_valid_repair(self):
        failed = structured(['issue_date'])['structured_query']
        assert_repair_preserves_output(failed, repaired_query=DESC_REPAIR['structured_query'])
        assert_repair_preserves_output(failed, repaired_sql=SQL_REPAIR['sql'])


class LoggedRunReplayTests(unittest.TestCase):
    """Recorrido completo hasta la síntesis con la respuesta que ahora exige el contrato."""

    def test_replay_reaches_synthesis_with_supported_values(self):
        service, _, _, executor, cursors, patches = pipeline(
            LOGGED_FIRST, DESC_REPAIR, operation_errors=(ValueError(REVIEW_ERROR), None))
        answer = ('Las 3 facturas de Atlas con la fecha de emisión más reciente son:\n'
                  '- INV-1030 — 2026-09-30\n- INV-1029 — 2026-09-29\n- INV-1028 — 2026-09-28')
        claims = [asked('3')] + [ev(number, 'step_1_sql', 'invoice_number') for number in
                                 ('INV-1030', 'INV-1029', 'INV-1028')] + [
            ev(date, 'step_1_sql', 'issue_date') for date in ('2026-09-30', '2026-09-29', '2026-09-28')]
        orchestrator = OrchestratorService.__new__(OrchestratorService)
        orchestrator.sql_service = service
        orchestrator.synthesis_service = synth(gen(answer, ['step_1_sql'], [op(QUESTION, ['step_1_sql'], True)],
                                                   claims=claims))
        plan = QueryPlan(reasoning='prueba', status='ready', steps=[
            PlanStep(step_id='step_1', tool='sql_query', domain='atlas', query=bound())])
        output = io.StringIO()
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(output):
            for item in patches:
                stack.enter_context(item)
            result = orchestrator._execute_validated_plan(
                question=QUESTION, plan=plan, catalog={'atlas': {'sql': {'configured': True}}},
                validation={'valid': True}, monday_contexts={}, start_time=time.perf_counter())
        log = output.getvalue()
        self.assertEqual(result['status'], 'success', log)
        self.assertTrue(result['evidence_sufficient'])
        self.assertTrue(result['context_reliable'])
        self.assertTrue(result['answer'].startswith(answer))
        self.assertNotIn('Resultados limitados', result['answer'])
        size = next(json.loads(line.split(' ', 2)[2]) for line in log.splitlines()
                    if line.startswith('[RESULT SIZE]'))
        self.assertEqual((size['result_summary']['returned_count'], size['result_summary']['total_count'],
                          size['result_summary']['truncated']), (3, 3, False))
        executed = [s for s in cursors[0].statements if s.lstrip().upper().startswith('SELECT')]
        self.assertEqual(len(executed), 1)
        self.assertIn('ORDER BY "issue_date" DESC', executed[0])

    def test_replay_answer_with_bare_day_numbers_needs_their_origin(self):
        # Riesgo real del contrato de valores: 'Factura 30' con el id sin declarar.
        service, _, _, _, _, patches = pipeline(
            LOGGED_FIRST, DESC_REPAIR, operation_errors=(ValueError(REVIEW_ERROR), None))
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()):
            for item in patches:
                stack.enter_context(item)
            sql_result = service.ask(bound(), 'atlas')
        steps = {'step_1': step('step_1', 'sql_query', sql_result, domain='atlas')}
        undeclared = issues(QUESTION, steps, gen('Factura 30 — 2026-09-30.', ['step_1_sql'],
                                                 claims=[ev('2026-09-30', 'step_1_sql', 'issue_date')]))
        self.assertEqual(undeclared, ['30: valor de answer sin procedencia declarada'])
        declared = issues(QUESTION, steps, gen('Factura 30 — 2026-09-30.', ['step_1_sql'], claims=[
            ev('30', 'step_1_sql', 'invoice_id'), ev('2026-09-30', 'step_1_sql', 'issue_date')]))
        self.assertEqual(declared, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
