"""Regresión acumulada: disponibilidad por fuente del catálogo y de Monday (E1).

Un fallo de Monday o Confluence no debe bloquear consultas que no los
necesitan. Se distingue fuente no disponible, configuración inválida y
proyecto inexistente; un catálogo parcial no acredita que un proyecto no
exista. Las consultas que necesitan la fuente fallida se bloquean de forma
controlada y sus dependientes no se ejecutan. Los errores de programación no
se ocultan.

Simulado: conectores de Monday y Confluence (descubrimiento y metadata),
LLM del planner y de la síntesis, PostgreSQL (SQLService), RAG, historial y
repositorio de confirmaciones. Real: ProjectCatalogService, PlanValidatorService,
PlannerService.plan_with_metadata (con cliente simulado), orquestador,
/api/query, /api/monday/pending y /execute.
"""
from verificar_listado_monday import *
import threading
from backend.app.api import monday_pending_confirmation as pending_api
from backend.app.connectors.confluence import ConfluenceExternalError
from backend.app.services import project_catalog_service as catalog_module
from backend.app.services.plan_validator_service import PlanValidatorService
from backend.app.services.planner_service import PlannerService
from backend.app.services.project_catalog_service import ProjectCatalogService

QUESTION_SQL = '¿Cuántas facturas hay en atlas?'
SPACE = {'id': 's1', 'key': 'DOC'}
PAGES = [{'id': '1', 'title': 'Proyecto Atlas', 'labels': ['project-atlas']}]
BOARDS = [{'id': '10', 'name': 'Tablero Atlas', 'description': 'project-domain: atlas', 'state': 'active'},
          {'id': '20', 'name': 'Tablero Zeta', 'description': 'project-domain: zeta', 'state': 'active'}]
MONDAY_DOWN = MondayExternalError('Monday no responde', retryable=True, status_code=503)
CONFLUENCE_DOWN = ConfluenceExternalError('Confluence no responde', retryable=True, status_code=503)
SQL_RESULT = {'generated_sql': 'SELECT COUNT(*) AS total FROM public.invoices', 'columns': ['total'],
              'rows': [{'total': 7}], 'row_count': 1, 'returned_row_count': 1, 'total_row_count': 1,
              'truncated': False}


def sources(boards=BOARDS, pages=PAGES):
    """Conectores del catálogo: lista o excepción por fuente."""
    def stub(value):
        return Mock(side_effect=value) if isinstance(value, BaseException) or callable(value) else Mock(return_value=value)
    return contextlib.ExitStack(), [
        patch.object(catalog_module, 'get_boards', stub(boards)),
        patch.object(catalog_module, 'search_project_pages', stub(pages)),
        patch.object(catalog_module, 'get_space', Mock(return_value=SPACE)),
    ]


def sql_step(step_id='step_1', depends=()):
    return PlanStep(step_id=step_id, tool='sql_query', domain='atlas', query='Cuántas facturas hay',
                    user_fragment='Cuántas facturas hay', depends_on=list(depends))


def rag_step(step_id='step_1', domain='atlas'):
    return PlanStep(step_id=step_id, tool='rag_search', domain=domain, query='regla de facturación')


def board_step(step_id='step_2', domain='atlas', filters=(), query='tareas'):
    return PlanStep(step_id=step_id, tool='monday_search', domain=domain, query=query, filters=list(filters))


def sql_generation(quote='Cuántas facturas hay', evidence_id='step_1_sql'):
    return gen('Hay 7 facturas.', [evidence_id], [op(quote, [evidence_id], False)],
               claims=[ev('7', evidence_id, 'total')])


def build(plan=None, generations=(), planner=None, monday_service=None):
    obj = OrchestratorService.__new__(OrchestratorService)
    obj.project_catalog_service = ProjectCatalogService()
    obj.planner = planner or SimpleNamespace(plan_with_metadata=lambda *a, **k: (copy.deepcopy(plan), {}))
    obj.plan_validator = PlanValidatorService.__new__(PlanValidatorService)
    obj._prepare_sql_steps = Mock(return_value={})  # estado de análisis SQL: fuera de E1
    obj.sql_service = Mock(ask=Mock(return_value=copy.deepcopy(SQL_RESULT)))
    obj.rag_service = Mock(search=Mock(return_value={'items': [{'chunk_id': 'c1', 'text': 'Regla.'}]}))
    obj.monday_service = monday_service or Mock(search=Mock(return_value={
        'board_id': '10', 'project': 'atlas', 'count': 0, 'returned_count': 0, 'truncated': False, 'items': []}))
    obj.synthesis_service = synth(*generations)
    obj._remember_turn = Mock()
    return obj


def post(obj, question=QUESTION_SQL, boards=BOARDS, pages=PAGES, conversation_id='conv-1'):
    app = FastAPI()
    app.include_router(router)
    app.state.orchestrator = obj
    stack, patches = sources(boards, pages)
    with stack:
        for item in patches:
            stack.enter_context(item)
        stack.enter_context(patch.object(orch_module, 'load_conversation_context',
                                         return_value={'status': 'available', 'turns': []}))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        client = stack.enter_context(TestClient(app, raise_server_exceptions=False))
        return client.post('/api/query', json={'question': question, 'conversation_id': conversation_id})


def details(body):
    return {d.get('type'): d for d in (body.get('error') or {}).get('details') or []}


class CatalogAvailabilityTests(unittest.TestCase):
    """El catálogo conserva las fuentes disponibles y tipa las fallidas."""

    def catalog(self, boards=BOARDS, pages=PAGES):
        stack, patches = sources(boards, pages)
        with stack:
            for item in patches:
                stack.enter_context(item)
            stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            return ProjectCatalogService().get_catalog()

    def test_monday_outage_keeps_confluence_and_sql(self):
        catalog = self.catalog(boards=MONDAY_DOWN)
        self.assertEqual(catalog.sources['monday']['status'], 'unavailable')
        self.assertTrue(catalog.sources['monday']['retryable'])
        self.assertEqual(catalog.sources['confluence']['status'], 'available')
        self.assertTrue(catalog['atlas']['confluence']['detected'])
        self.assertTrue(catalog['atlas']['sql']['configured'])
        self.assertEqual(catalog['atlas']['monday']['status'], 'unavailable')
        self.assertFalse(catalog['atlas']['monday']['detected'])
        self.assertTrue(catalog.partial)

    def test_confluence_outage_keeps_monday(self):
        catalog = self.catalog(pages=CONFLUENCE_DOWN)
        self.assertEqual(catalog.sources['confluence']['status'], 'unavailable')
        self.assertEqual(catalog['atlas']['monday']['board_id'], '10')
        self.assertEqual(catalog['atlas']['confluence']['status'], 'unavailable')

    def test_invalid_configuration_is_not_an_outage(self):
        from backend.app.connectors.monday import MondayConfigurationError
        catalog = self.catalog(boards=MondayConfigurationError('Falta la credencial de Monday.'))
        self.assertEqual(catalog.sources['monday']['status'], 'invalid_configuration')
        self.assertFalse(catalog.sources['monday']['retryable'])
        duplicated = BOARDS + [{'id': '30', 'name': 'Otro', 'description': 'project-domain: atlas'}]
        catalog = self.catalog(boards=duplicated)
        self.assertEqual(catalog.sources['monday']['status'], 'invalid_configuration')

    def test_empty_source_is_available_not_failed(self):
        catalog = self.catalog(boards=[], pages=[])
        self.assertEqual({s['status'] for s in catalog.sources.values()}, {'available'})
        self.assertFalse(catalog.partial)
        self.assertEqual(catalog['atlas']['monday']['status'], 'not_detected')

    def test_programming_errors_are_not_hidden(self):
        with self.assertRaises(KeyError):
            self.catalog(boards=[{'name': 'sin id', 'description': 'project-domain: atlas'}])
        with self.assertRaises(TypeError):
            self.catalog(pages=TypeError('fallo de programación'))

    def test_planner_prompt_does_not_claim_absence_for_a_failed_source(self):
        from backend.app.services.planner_service import build_project_catalog_prompt
        prompt = build_project_catalog_prompt(self.catalog(boards=MONDAY_DOWN))
        self.assertIn('no se pudo consultar', prompt)
        self.assertNotIn('Monday: no detectado', prompt)


class IndependentQueryTests(unittest.TestCase):
    """SQL responde aunque falle el descubrimiento de otra fuente."""

    def test_sql_answers_when_monday_discovery_fails(self):
        obj = build(plan_with(sql_step()), [sql_generation()])
        response = post(obj, boards=MONDAY_DOWN)
        self.assertEqual((response.status_code, response.json()['status']), (200, 'success'), response.text)
        obj.sql_service.ask.assert_called_once()

    def test_sql_answers_when_confluence_discovery_fails(self):
        obj = build(plan_with(sql_step()), [sql_generation()])
        response = post(obj, pages=CONFLUENCE_DOWN)
        self.assertEqual((response.status_code, response.json()['status']), (200, 'success'), response.text)


class BlockedSourceTests(unittest.TestCase):
    """Una consulta que necesita la fuente fallida informa la causa."""

    def test_documentary_rule_dependency_is_not_invented(self):
        plan = plan_with(rag_step('step_1'), sql_step('step_2', depends=['step_1']))
        obj = build(plan)
        response = post(obj, pages=CONFLUENCE_DOWN)
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'failed'), response.text)
        found = details(body)
        self.assertEqual((found['source_unavailable']['service'], found['source_unavailable']['retryable']),
                         ('confluence', True))
        self.assertIn('dependency_failed', found)
        obj.rag_service.search.assert_not_called()
        obj.sql_service.ask.assert_not_called()

    def test_project_only_in_failed_source_is_unverified_not_missing(self):
        obj = build(plan_with(board_step('step_1', domain='zeta')))
        response = post(obj, question='Tareas de zeta', boards=MONDAY_DOWN)
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'failed'), response.text)
        detail = details(body)['project_unverified']
        self.assertEqual(detail['service'], 'monday')
        self.assertNotIn('No se encontró el proyecto', response.text)

    def test_unknown_project_with_complete_catalog_is_still_missing(self):
        obj = build(plan_with(board_step('step_1', domain='omega')))
        response = post(obj, question='Tareas de omega')
        self.assertEqual(response.json()['status'], 'missing_capability')
        self.assertIn("No se encontró el proyecto 'omega'", response.json()['answer'])

    def test_invalid_monday_configuration_is_reported_as_such(self):
        from backend.app.connectors.monday import MondayConfigurationError
        obj = build(plan_with(board_step('step_1')))
        response = post(obj, question='Tareas de atlas', boards=MondayConfigurationError('Falta la credencial.'))
        detail = details(response.json())['source_configuration_error']
        self.assertEqual((detail['service'], detail['retryable']), ('monday', False))


class MixedRequestTests(unittest.TestCase):

    def test_valid_parts_are_kept_and_pending_parts_reported(self):
        plan = plan_with(sql_step('step_1'), board_step('step_2'))
        obj = build(plan, [sql_generation()])
        response = post(obj, question=QUESTION_SQL + ' ¿Y qué tareas tiene?', boards=MONDAY_DOWN)
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'success'), response.text)
        self.assertEqual(body['error']['type'], 'partial_tool_failure')
        self.assertIn('source_unavailable', details(body))
        self.assertIn('Hay 7 facturas.', body['answer'])
        self.assertIn('Información pendiente', body['answer'])
        self.assertIn('Monday no pudo consultarse', body['answer'])
        self.assertFalse(body['evidence_sufficient'])
        obj.monday_service.search.assert_not_called()


class MondayMetadataTests(unittest.TestCase):
    """Fallo de la metadata Monday en el planner y en la confirmación."""

    def planner(self, plan, metadata_error):
        service = PlannerService.__new__(PlannerService)
        service.model = 'simulado'
        service.client = Mock(responses=Mock(parse=Mock(
            side_effect=lambda **k: SimpleNamespace(output_parsed=copy.deepcopy(plan)))))
        service.monday_service = Mock(get_board_metadata=Mock(side_effect=metadata_error))
        return service

    def test_metadata_outage_blocks_only_the_monday_step(self):
        plan = plan_with(sql_step('step_1'), board_step('step_2', filters=[flt('Estado', 'Hecho')], query=None))
        obj = build(generations=[sql_generation()], planner=self.planner(plan, MONDAY_DOWN))
        response = post(obj, question=QUESTION_SQL + ' ¿Y sus tareas hechas?')
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'success'), response.text)
        detail = details(body)['source_unavailable']
        self.assertEqual(detail['service'], 'monday')
        obj.sql_service.ask.assert_called_once()

    def test_metadata_programming_error_is_not_hidden(self):
        plan = plan_with(board_step('step_1', filters=[flt('Estado', 'Hecho')], query=None))
        obj = build(planner=self.planner(plan, KeyError('board_id')))
        response = post(obj, question='Tareas hechas de atlas')
        self.assertEqual(response.status_code, 500)

    def confirmation(self):
        plan = plan_with(sql_step('step_1'), board_step('step_2', filters=[flt('Estado', 'no terminadas')], query=None))
        scope = {'step_id': 'step_2', 'project': 'atlas', 'board_id': '10', 'resolved_filters': [],
                 'unresolved_filters': [{'column_id': 'estado', 'column_name': 'Estado', 'term': 'no terminadas'}]}
        selection = {'step_id': 'step_2', 'project': 'atlas', 'board_id': '10', 'column_id': 'estado',
                     'column_name': 'Estado', 'label_ids': ['2'], 'label_names': ['En curso'],
                     'requested_term': 'no terminadas'}
        return {'status': 'confirmed', 'request_id': 'r1', 'project_domain': 'atlas', 'board_id': '10',
                'original_question': QUESTION_SQL, 'expires_at': None,
                'proposed_selection': {
                    'query_plan': {'original_plan': plan.model_dump(), 'analysis_state': {},
                                   'user_question': QUESTION_SQL, 'confirmation_steps': [scope]},
                    'confirmed_selection': {'status': 'confirmed', 'selections': [selection]}}}

    def pending_client(self, obj, stack):
        app = FastAPI()
        app.include_router(pending_api.router)
        app.state.orchestrator = obj
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        return stack.enter_context(TestClient(app, raise_server_exceptions=False))

    def test_execute_with_monday_outage_keeps_other_steps(self):
        obj = build(generations=[sql_generation()])
        stack, patches = sources(boards=MONDAY_DOWN)
        with stack:
            for item in patches:
                stack.enter_context(item)
            stack.enter_context(patch.object(pending_api, 'get_confirmed_query', Mock(return_value=self.confirmation())))
            executed = stack.enter_context(patch.object(orch_module, 'execute_confirmed_monday_query', Mock()))
            client = self.pending_client(obj, stack)
            response = client.post('/api/monday/pending/r1/execute', json={'conversation_id': 'conv-1'})
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'success'), response.text)
        self.assertEqual(details(body)['source_unavailable']['service'], 'monday')
        executed.assert_not_called()
        obj.sql_service.ask.assert_called_once()

    def test_execute_board_change_is_still_a_conflict(self):
        obj = build(generations=[sql_generation()])
        moved = [dict(BOARDS[0], id='99')] + BOARDS[1:]
        stack, patches = sources(boards=moved)
        with stack:
            for item in patches:
                stack.enter_context(item)
            stack.enter_context(patch.object(pending_api, 'get_confirmed_query', Mock(return_value=self.confirmation())))
            client = self.pending_client(obj, stack)
            response = client.post('/api/monday/pending/r1/execute', json={'conversation_id': 'conv-1'})
        self.assertEqual(response.status_code, 409)

    def test_pending_metadata_outage_is_a_controlled_503(self):
        stored = self.confirmation()
        pending = dict(stored, status='pending')
        semantic = Mock()
        semantic.return_value.get_project_context = Mock(side_effect=MONDAY_DOWN)
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(pending_api, 'get_pending_query', Mock(return_value=pending)))
            stack.enter_context(patch.object(pending_api, 'MondaySemanticContextService', semantic))
            client = self.pending_client(build(), stack)
            response = client.get('/api/monday/pending/r1', params={'conversation_id': 'conv-1'})
        self.assertEqual(response.status_code, 503, response.text)
        detail = response.json()['detail']
        self.assertEqual((detail['type'], detail['service'], detail['retryable']),
                         ('source_unavailable', 'monday', True))


class EmptyVersusFailedTests(unittest.TestCase):

    def test_board_without_matches_is_success_not_failure(self):
        obj = build(plan_with(board_step('step_1')),
                    [gen('No hay tareas.', ['step_1_monday_empty'], [op('Tareas', ['step_1_monday_empty'], False)])])
        response = post(obj, question='Tareas de atlas')
        body = response.json()
        self.assertEqual(body['status'], 'success', response.text)
        self.assertIsNone(body['error'])

    def test_source_without_projects_is_missing_capability_not_outage(self):
        obj = build(plan_with(board_step('step_1')))
        response = post(obj, question='Tareas de atlas', boards=[])
        body = response.json()
        self.assertEqual(body['status'], 'missing_capability', response.text)
        self.assertNotIn('source_unavailable', response.text)


class ConcurrencyTests(unittest.TestCase):
    """Dos peticiones simultáneas no comparten disponibilidad ni errores."""

    def test_concurrent_requests_keep_their_own_availability(self):
        barrier = threading.Barrier(2, timeout=10)
        calls, lock = [], threading.Lock()

        def boards():
            with lock:
                index = len(calls)
                calls.append(index)
            barrier.wait()  # ambas peticiones descubren el catálogo a la vez
            if index == 0:
                raise MONDAY_DOWN
            return BOARDS

        seen = {}

        def plan_with_metadata(question, catalog=None, **kwargs):
            seen[question] = catalog.sources['monday']['status']
            return plan_with(board_step('step_1')), {}

        obj = build(planner=SimpleNamespace(plan_with_metadata=plan_with_metadata),
                    generations=[gen('No hay tareas.', ['step_1_monday_empty'],
                                     [op('Tareas', ['step_1_monday_empty'], False)])])
        app = FastAPI()
        app.include_router(router)
        app.state.orchestrator = obj
        results = {}
        stack, patches = sources(boards=boards)
        with stack:
            for item in patches:
                stack.enter_context(item)
            stack.enter_context(patch.object(orch_module, 'load_conversation_context',
                                             return_value={'status': 'available', 'turns': []}))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            client = stack.enter_context(TestClient(app, raise_server_exceptions=False))

            def send(question):
                results[question] = client.post('/api/query', json={'question': question, 'conversation_id': question})

            threads = [threading.Thread(target=send, args=(q,)) for q in ('Tareas A', 'Tareas B')]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(20)
        self.assertEqual(sorted(seen.values()), ['available', 'unavailable'])
        for question, status in seen.items():
            body = results[question].json()
            with self.subTest(question=question):
                if status == 'unavailable':
                    self.assertEqual(body['status'], 'failed', body)
                    self.assertIn('source_unavailable', details(body))
                else:
                    self.assertEqual(body['status'], 'success', body)
                    self.assertIsNone(body['error'])
        self.assertFalse(hasattr(obj.project_catalog_service, 'sources'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
