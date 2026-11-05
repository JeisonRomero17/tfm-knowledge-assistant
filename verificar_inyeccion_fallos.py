"""Regresión acumulada: E1 con inyección de fallos en el transporte HTTP.

A diferencia de verificar_disponibilidad_fuentes.py, que sustituye los
conectores, aquí se ejecuta el código real de los conectores y el fallo se
inyecta solo en este proceso, en la capa HTTP.

REAL (código del repositorio, sin sustituir):
- connectors/monday.py y connectors/confluence.py: construcción de la
  petición, timeout, reintentos con espera exponencial y clasificación de
  errores;
- ProjectCatalogService, PlannerService.plan_with_metadata (prompt del
  catálogo y recuperación de metadata), PlanValidatorService,
  OrchestratorService, SynthesisService y las rutas FastAPI.

SIMULADO (solo en este proceso):
- transporte HTTP: requests.post (Monday) y requests.Session.request
  (Confluence) responden o fallan según el caso;
- credenciales: constantes de módulo con valores ficticios. No se lee ni se
  modifica .env;
- time.sleep del conector Monday: se registra la espera, sin dormir;
- LLM del planner y de la síntesis, SQLService (texto a SQL y PostgreSQL),
  RAG (pgvector), estado de análisis SQL e historial.

Ejecutado con run_offline.py, cualquier llamada que escapara de la
simulación a la red real se bloquea.
"""
from verificar_disponibilidad_fuentes import *
import requests
from backend.app.connectors import confluence as confluence_module
from backend.app.connectors import monday as monday_module
from backend.app.services.monday_service import MondayService

MONDAY_OK = 'ok'


class FakeTransport:
    """Transporte HTTP en proceso. Cada fuente: 'ok', 'timeout',
    'connection' o un código HTTP de error."""

    def __init__(self, monday=MONDAY_OK, confluence=MONDAY_OK, boards=None, metadata_boards=None):
        self.monday, self.confluence = monday, confluence
        self.boards = BOARDS if boards is None else boards
        self.metadata_boards = metadata_boards
        self.calls, self.sleeps = [], []
        self.lock = threading.Lock()

    @staticmethod
    def response(status, payload):
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(payload).encode('utf-8')
        response.url = 'https://fuente.invalid/simulada'
        response.reason = 'simulada'
        response.headers['Content-Type'] = 'application/json'
        return response

    def fail(self, mode):
        if mode == 'timeout':
            raise requests.Timeout('timeout simulado')
        if mode == 'connection':
            raise requests.ConnectionError('conexión simulada')
        return self.response(mode, {})

    def monday_post(self, url, headers=None, json=None, timeout=None):
        with self.lock:
            self.calls.append(('monday', timeout))
        assert url.startswith('https://monday.invalid'), url
        if self.monday != MONDAY_OK:
            return self.fail(self.monday)
        query = json['query']
        if 'GetBoards' in query:
            return self.response(200, {'data': {'boards': self.boards}})
        if 'GetBoardMetadata' in query:
            boards = self.metadata_boards if self.metadata_boards is not None else [
                {'id': json['variables']['boardIds'][0], 'name': 'Tablero',
                 'columns': [{'id': 'estado', 'title': 'Estado', 'type': 'status',
                              'settings_str': '{"labels": {"1": "Hecho", "2": "En curso"}}'}]}]
            return self.response(200, {'data': {'boards': boards}})
        raise AssertionError('consulta Monday no prevista en la prueba')

    def confluence_request(self, session, method=None, url=None, **kwargs):
        with self.lock:
            self.calls.append(('confluence', kwargs.get('timeout')))
        assert url.startswith('https://confluence.invalid'), url
        if self.confluence != MONDAY_OK:
            return self.fail(self.confluence)
        if url.endswith('/wiki/api/v2/spaces'):
            return self.response(200, {'results': [SPACE]})
        if url.endswith('/wiki/rest/api/search'):
            return self.response(200, {'results': [{'content': {
                'id': '1', 'title': 'Proyecto Atlas',
                'metadata': {'labels': {'results': [{'name': 'project-atlas'}]}}}}]})
        raise AssertionError('consulta Confluence no prevista en la prueba')

    def sleep(self, seconds):
        with self.lock:
            self.sleeps.append(seconds)

    def attempts(self, source):
        return [timeout for name, timeout in self.calls if name == source]

    def patches(self):
        transport = self
        return [
            patch.object(monday_module, 'MONDAY_API_TOKEN', 'token-ficticio-de-prueba'),
            patch.object(monday_module, 'MONDAY_API_URL', 'https://monday.invalid/v2'),
            patch.object(monday_module.requests, 'post', self.monday_post),
            patch.object(monday_module.time, 'sleep', self.sleep),
            patch.object(confluence_module, 'CONFLUENCE_BASE_URL', 'https://confluence.invalid'),
            patch.object(confluence_module, 'CONFLUENCE_EMAIL', 'prueba@ejemplo.invalid'),
            patch.object(confluence_module, 'CONFLUENCE_API_TOKEN', 'token-ficticio-de-prueba'),
            patch.object(confluence_module, 'CONFLUENCE_SPACE_KEY', 'DOC'),
            patch.object(requests.Session, 'request',
                         lambda session, method=None, url=None, **kw: transport.confluence_request(
                             session, method=method, url=url, **kw)),
        ]


def real_planner(*plans):
    """PlannerService real con cliente LLM simulado; registra los prompts."""
    service = PlannerService.__new__(PlannerService)
    service.model = 'simulado'
    pending = list(plans)

    def parse(**kwargs):
        plan = pending.pop(0) if len(pending) > 1 else pending[0]
        return SimpleNamespace(output_parsed=copy.deepcopy(plan))

    service.client = Mock(responses=Mock(parse=Mock(side_effect=parse)))
    service.monday_service = MondayService()
    return service


def system_prompts(planner):
    return [call.kwargs['input'][0]['content'] for call in planner.client.responses.parse.call_args_list]


def injected(obj, transport, question, path='/api/query', body=None):
    """Una petición con el transporte simulado; devuelve la respuesta."""
    app = FastAPI()
    app.include_router(router)
    app.include_router(pending_api.router)
    app.state.orchestrator = obj
    with contextlib.ExitStack() as stack:
        for item in transport.patches():
            stack.enter_context(item)
        stack.enter_context(patch.object(orch_module, 'load_conversation_context',
                                         return_value={'status': 'available', 'turns': []}))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
        client = stack.enter_context(TestClient(app, raise_server_exceptions=False))
        return client.post(path, json=body or {'question': question, 'conversation_id': 'conv-1'})


def injected_build(plan, generations=()):
    planner = real_planner(plan)
    obj = build(generations=generations, planner=planner, monday_service=MondayService())
    return obj, planner


class TransportControlTests(unittest.TestCase):
    """Control: sin fallos inyectados, el transporte simulado es coherente."""

    def test_all_sources_available(self):
        transport = FakeTransport()
        with contextlib.ExitStack() as stack:
            for item in transport.patches():
                stack.enter_context(item)
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            catalog = ProjectCatalogService().get_catalog()
        self.assertFalse(catalog.partial)
        self.assertEqual(catalog['atlas']['monday']['board_id'], '10')
        self.assertTrue(catalog['atlas']['confluence']['detected'])
        self.assertEqual((len(transport.attempts('monday')), len(transport.attempts('confluence'))), (1, 2))


class InjectedFailureTests(unittest.TestCase):
    """Los cuatro comportamientos pedidos, con el fallo en el transporte."""

    def test_independent_sql_continues_when_monday_times_out(self):
        obj, planner = injected_build(plan_with(sql_step()), [sql_generation()])
        transport = FakeTransport(monday='timeout')
        response = injected(obj, transport, QUESTION_SQL)
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'success'), response.text)
        obj.sql_service.ask.assert_called_once()
        # Propagación al Planner: el prompt real declara la fuente no consultable.
        self.assertIn('FUENTES NO CONSULTABLES EN ESTA SOLICITUD: Monday', system_prompts(planner)[0])

    def test_failed_documentary_dependency_blocks_dependent_sql(self):
        plan = plan_with(rag_step('step_1'), sql_step('step_2', depends=['step_1']))
        obj, _ = injected_build(plan)
        response = injected(obj, FakeTransport(confluence=503), QUESTION_SQL)
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'failed'), response.text)
        found = details(body)
        self.assertEqual((found['source_unavailable']['service'], found['source_unavailable']['retryable']),
                         ('confluence', True))
        self.assertEqual(body['error']['details'][1]['type'], 'dependency_failed')
        obj.rag_service.search.assert_not_called()
        obj.sql_service.ask.assert_not_called()

    def test_failed_source_is_not_reported_as_missing_project(self):
        obj, _ = injected_build(plan_with(board_step('step_1', domain='zeta')))
        response = injected(obj, FakeTransport(monday='connection'), 'Tareas de zeta')
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'failed'), response.text)
        self.assertEqual(details(body)['project_unverified']['service'], 'monday')
        self.assertNotIn('No se encontró el proyecto', response.text)
        self.assertNotEqual(body['status'], 'missing_capability')

    def test_mixed_request_keeps_independent_steps(self):
        plan = plan_with(sql_step('step_1'), board_step('step_2'))
        obj, _ = injected_build(plan, [sql_generation()])
        response = injected(obj, FakeTransport(monday=502), QUESTION_SQL + ' ¿Y qué tareas tiene?')
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'success'), response.text)
        self.assertEqual(body['error']['type'], 'partial_tool_failure')
        self.assertIn('Hay 7 facturas.', body['answer'])
        self.assertIn('Monday no pudo consultarse', body['answer'])
        self.assertFalse(body['evidence_sufficient'])


class ResourceClassificationTests(unittest.TestCase):
    """Recursos eliminados o inaccesibles y estados HTTP de credenciales."""

    def test_deleted_board_in_metadata_blocks_only_its_step(self):
        plan = plan_with(sql_step('step_1'), board_step('step_2', filters=[flt('Estado', 'Hecho')], query=None))
        obj, _ = injected_build(plan, [sql_generation()])
        response = injected(obj, FakeTransport(metadata_boards=[]), QUESTION_SQL + ' ¿Y sus tareas hechas?')
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'success'), response.text)
        detail = details(body)['source_resource_not_found']
        self.assertEqual((detail['service'], detail['retryable']), ('monday', False))

    def test_http_statuses_are_classified_by_cause(self):
        from backend.app.services.project_catalog_service import classify_source_error
        cases = {401: 'invalid_configuration', 403: 'invalid_configuration',
                 404: 'resource_not_found', 429: 'unavailable', 503: 'unavailable'}
        for status, expected in cases.items():
            with self.subTest(status=status):
                transport = FakeTransport(confluence=status)
                with contextlib.ExitStack() as stack:
                    for item in transport.patches():
                        stack.enter_context(item)
                    stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                    catalog = ProjectCatalogService().get_catalog()
                self.assertEqual(catalog.sources['confluence']['status'], expected)

    def test_not_found_errors_are_typed_without_broad_captures(self):
        from backend.app.connectors.monday import MondayProjectNotFoundError, MondayResourceNotFoundError
        from backend.app.services.project_catalog_service import classify_source_error
        self.assertEqual(classify_source_error(MondayResourceNotFoundError('x'))['status'], 'resource_not_found')
        # Conserva el contrato ValueError de quien ya lo capturaba.
        self.assertTrue(issubclass(MondayProjectNotFoundError, ValueError))
        for untyped in (ValueError('x'), RuntimeError('x'), KeyError('x'), Exception('x')):
            self.assertIsNone(classify_source_error(untyped))


class PropagationTests(unittest.TestCase):
    """La disponibilidad llega a Planner, validador y reanudación."""

    def test_catalog_copies_keep_availability(self):
        transport = FakeTransport(monday='timeout')
        with contextlib.ExitStack() as stack:
            for item in transport.patches():
                stack.enter_context(item)
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            catalog = ProjectCatalogService().get_catalog()
        for copied in (copy.copy(catalog), copy.deepcopy(catalog)):
            self.assertEqual(copied.sources['monday']['status'], 'unavailable')
        # Un dict simple pierde el estado: el código no debe transformar el
        # catálogo antes de entregarlo al Planner, validador o reanudación.
        from backend.app.services.project_catalog_service import catalog_sources
        self.assertEqual(catalog_sources(dict(catalog)), {})

    def test_resume_receives_the_partial_catalog(self):
        stored = MondayMetadataTests().confirmation()
        obj = build(generations=[sql_generation()], monday_service=MondayService())
        with patch.object(pending_api, 'get_confirmed_query', Mock(return_value=stored)), \
             patch.object(orch_module, 'execute_confirmed_monday_query', Mock()) as executed:
            response = injected(obj, FakeTransport(monday='timeout'), None,
                                path='/api/monday/pending/r1/execute', body={'conversation_id': 'conv-1'})
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'success'), response.text)
        self.assertEqual(details(body)['source_unavailable']['service'], 'monday')
        executed.assert_not_called()


class LatencyTests(unittest.TestCase):
    """Aislar el error no aísla la latencia: se mide el presupuesto, sin esperar."""

    def test_sql_waits_for_the_monday_retry_budget(self):
        obj, _ = injected_build(plan_with(sql_step()), [sql_generation()])
        transport = FakeTransport(monday='timeout')
        response = injected(obj, transport, QUESTION_SQL)
        self.assertEqual(response.json()['status'], 'success')
        attempts = transport.attempts('monday')
        self.assertEqual(len(attempts), monday_module.MONDAY_MAX_ATTEMPTS)
        self.assertEqual(set(attempts), {monday_module.MONDAY_TIMEOUT_SECONDS})
        self.assertEqual(transport.sleeps, [1.0, 2.0])
        budget = sum(attempts) + sum(transport.sleeps)
        self.assertEqual(budget, 93.0)  # 3 × 30 s de timeout + 1 s + 2 s de espera

    def test_confluence_failure_is_a_single_attempt(self):
        obj, _ = injected_build(plan_with(sql_step()), [sql_generation()])
        transport = FakeTransport(confluence='timeout')
        injected(obj, transport, QUESTION_SQL)
        self.assertEqual(transport.attempts('confluence'), [confluence_module.CONFLUENCE_TIMEOUT_SECONDS])


if __name__ == '__main__':
    unittest.main(verbosity=2)
