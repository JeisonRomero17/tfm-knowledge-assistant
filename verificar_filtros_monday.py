"""Regresión acumulada: preparación de filtros Monday (E3, E4 y R5).

- E3: el payload de confirmación comparaba el nombre de columna exacto y el
  resolutor lo normalizaba; terminaba en HTTP 500.
- E4: un filtro sobre una columna que no es de opciones terminaba en HTTP 500.
- R5: columnas que coinciden tras normalizar; no se elige la primera.

Unitarias y recorridos integrados plan → orquestador → /api/query con el
TestClient de FastAPI. Simulado: catálogo, planner, Monday, historial y LLM.
"""
from verificar_salida_parcial import *
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend.app.api.query import router
from backend.app.connectors.monday import MondayExternalError
from backend.app.models.planner_models import MondayFilter
from backend.app.services import orchestrator_service as orch_module
from backend.app.services.monday_hybrid_resolver import resolve_hybrid_concept
from backend.app.services.monday_pending_payload_service import build_monday_pending_payload
from backend.app.services.monday_plan_filter_service import resolve_monday_plan_filters

STATUS = {'id': 'estado', 'name': 'Estado', 'type': 'status', 'labels': [
    {'id': '1', 'name': 'Hecho'}, {'id': '2', 'name': 'En curso'}, {'id': '3', 'name': 'Bloqueado'}]}
DROPDOWN = {'id': 'prioridad', 'name': 'Prioridad', 'type': 'dropdown', 'labels': [
    {'id': '10', 'name': 'Alta'}, {'id': '11', 'name': 'Baja'}]}
PEOPLE = {'id': 'responsable', 'name': 'Responsable', 'type': 'people', 'labels': []}
DATE = {'id': 'vence', 'name': 'Fecha límite', 'type': 'date'}
DUPLICATE = {'id': 'estado_2', 'name': ' ESTADO ', 'type': 'status', 'labels': [{'id': '7', 'name': 'Hecho'}]}


def context(columns=(STATUS, DROPDOWN, PEOPLE, DATE), rules=None):
    metadata = {'board_id': '10', 'project': 'demo', 'columns': [copy.deepcopy(c) for c in columns]}
    return {'project': 'demo', 'board_id': '10', 'technical_metadata': metadata,
            'semantic_status': 'valid' if rules else 'not_configured',
            'business_rules': {'concepts': rules} if rules else None, 'validation_errors': []}


def flt(column, term):
    return MondayFilter(column_name=column, requested_term=term)


def plan_with(*steps):
    return QueryPlan(reasoning='prueba', status='ready', steps=list(steps))


def monday_step(step_id, *filters, query='tareas'):
    return PlanStep(step_id=step_id, tool='monday_search', domain='demo', query=query, filters=list(filters))


def board_result(label='Hecho'):
    return {'board_id': '10', 'project': 'demo', 'count': 1, 'returned_count': 1, 'truncated': False,
            'items': [{'id': '100', 'name': 'Tarea A', 'status': label}],
            'applied_criteria': [{'column': 'Estado', 'operator': 'in', 'values': [label]}]}


def api(plan, ctx, monday_service=None, generations=(), context_error=None):
    """Recorrido real de OrchestratorService.ask hasta /api/query."""
    obj = OrchestratorService.__new__(OrchestratorService)
    obj.project_catalog_service = SimpleNamespace(get_catalog=lambda: {'demo': {
        'monday': {'detected': True, 'board_id': '10'}, 'sql': {'configured': False},
        'confluence': {'detected': False}}})
    obj.planner = SimpleNamespace(plan_with_metadata=lambda *a, **k: (plan, {'demo': ctx['technical_metadata']}))
    obj.plan_validator = SimpleNamespace(validate=lambda *a, **k: {'valid': True})
    obj._remember_turn = Mock()
    obj.monday_service = monday_service or Mock(search_by_column_filters=Mock(return_value=board_result()))
    obj.synthesis_service = synth(*generations)
    semantic = Mock()
    semantic.return_value.get_project_context = (
        Mock(side_effect=context_error) if context_error else Mock(return_value=ctx))
    pending = Mock(return_value='solicitud-1')
    app = FastAPI()
    app.include_router(router)
    app.state.orchestrator = obj
    with patch.object(orch_module, 'load_conversation_context', return_value={'status': 'available', 'turns': []}), \
         patch.object(orch_module, 'MondaySemanticContextService', semantic), \
         patch.object(orch_module, 'create_pending_query', pending), \
         contextlib.redirect_stdout(io.StringIO()), \
         TestClient(app, raise_server_exceptions=False) as client:
        response = client.post('/api/query', json={'question': 'Tareas del tablero', 'conversation_id': 'conv-1'})
    return response, pending, obj


def found_generation(question='Tareas del tablero'):
    return gen('Tarea A.', ['step_1_monday_1'], [op(question, ['step_1_monday_1'], False)])


class ColumnResolutionTests(unittest.TestCase):
    """Comparación de nombres consistente y coincidencia única."""

    def test_e3_payload_uses_the_same_normalization_as_the_resolver(self):
        ctx = context()
        resolution = resolve_monday_plan_filters(ctx, [flt('  estado ', 'pendientes')])
        self.assertEqual(resolution['status'], 'clarification_required')
        payload = build_monday_pending_payload({'steps': []}, resolution, ctx)['query_plan']
        self.assertEqual([(f['column_id'], f['column_name']) for f in payload['unresolved_filters']],
                         [('estado', 'Estado')])

    def test_literal_label_with_normalized_names_still_resolves(self):
        resolution = resolve_hybrid_concept(context(), 'en  CURSO', 'ESTADO')
        self.assertEqual((resolution['status'], resolution['column_id'], resolution['label_ids']),
                         ('resolved', 'estado', ['2']))

    def test_r5_duplicate_columns_after_normalization_are_ambiguous(self):
        ctx = context(columns=(STATUS, DUPLICATE))
        for term in ('Hecho', 'pendientes'):
            with self.subTest(term=term):
                resolution = resolve_hybrid_concept(ctx, term, 'estado')
                self.assertEqual(resolution['status'], 'ambiguous_column')
                self.assertEqual(sorted(resolution['candidate_columns']), [' ESTADO ', 'Estado'])

    def test_r5_business_rule_is_not_matched_against_the_first_duplicate(self):
        # La regla apunta a la segunda columna duplicada: antes se comparaba
        # solo con la primera coincidencia.
        ctx = context(columns=(STATUS, DUPLICATE), rules={'pendientes': {'column_id': 'estado_2', 'label_ids': ['7']}})
        self.assertEqual(resolve_hybrid_concept(ctx, 'pendientes', 'estado')['status'], 'ambiguous_column')

    def test_column_helper_classifies_every_case(self):
        from backend.app.services.monday_concept_resolver import resolve_requested_column
        metadata = context(columns=(STATUS, PEOPLE, DUPLICATE))['technical_metadata']
        self.assertEqual(resolve_requested_column(metadata, ' estado')['status'], 'ambiguous_column')
        self.assertEqual(resolve_requested_column(metadata, 'responsable')['status'], 'unsupported_column_type')
        self.assertEqual(resolve_requested_column(metadata, 'Inexistente')['status'], 'column_not_found')
        metadata = context(columns=(STATUS,))['technical_metadata']
        result = resolve_requested_column(metadata, 'ESTADO')
        self.assertEqual((result['status'], result['column']['id']), ('option_column', 'estado'))


class FilterClassificationTests(unittest.TestCase):
    """Soportado, ambiguo o capacidad no implementada."""

    def test_e4_non_option_columns_are_unsupported_not_clarifications(self):
        for column, column_type in (('Responsable', 'people'), ('fecha LÍMITE', 'date')):
            with self.subTest(column=column):
                resolution = resolve_hybrid_concept(context(), 'Ana', column)
                self.assertEqual(resolution['status'], 'unsupported_filter')
                self.assertEqual((resolution['reason'], resolution['column_type']),
                                 ('column_type_not_supported', column_type))

    def test_unknown_column_is_unsupported(self):
        resolution = resolve_hybrid_concept(context(), 'Alta', 'Columna inexistente')
        self.assertEqual((resolution['status'], resolution['reason']), ('unsupported_filter', 'column_not_found'))

    def test_step_keeps_resolved_filters_and_reports_the_blocking_status(self):
        resolution = resolve_monday_plan_filters(context(), [flt('Estado', 'Hecho'), flt('Responsable', 'Ana')])
        self.assertEqual(resolution['status'], 'unsupported_filter')
        self.assertFalse(resolution['can_execute'])
        self.assertEqual([f['resolution']['label_ids'] for f in resolution['resolved_filters']], [['1']])
        self.assertEqual([f['column_name'] for f in resolution['unresolved_filters']], ['Responsable'])

    def test_unsupported_takes_precedence_over_clarification(self):
        # Pedir aclaración no sirve si otro filtro del paso no puede ejecutarse.
        resolution = resolve_monday_plan_filters(context(), [flt('Estado', 'pendientes'), flt('Responsable', 'Ana')])
        self.assertEqual(resolution['status'], 'unsupported_filter')

    def test_supported_filters_still_resolve(self):
        resolution = resolve_monday_plan_filters(context(), [flt('Estado', 'Hecho'), flt('prioridad', 'ALTA')])
        self.assertTrue(resolution['can_execute'])
        self.assertEqual([(f['resolution']['column_id'], f['resolution']['label_ids'])
                          for f in resolution['resolved_filters']], [('estado', ['1']), ('prioridad', ['10'])])

    def test_payload_rejects_non_clarification_with_typed_error(self):
        from backend.app.services.monday_pending_payload_service import MondayFilterPreparationError
        resolution = resolve_monday_plan_filters(context(), [flt('Responsable', 'Ana')])
        with self.assertRaises(MondayFilterPreparationError):
            build_monday_pending_payload({'steps': []}, resolution, context())

    def test_rules_have_no_business_examples(self):
        import inspect
        from backend.app.services import monday_concept_resolver, monday_hybrid_resolver, monday_plan_filter_service
        for module in (monday_concept_resolver, monday_hybrid_resolver, monday_plan_filter_service):
            source = inspect.getsource(module)
            for specific in ('Responsable', 'Prioridad', 'Fecha límite', 'Atlas', 'Boreal', 'Cobalto'):
                self.assertNotIn(specific, source)


class MondayApiFlowTests(unittest.TestCase):
    """Recorridos integrados desde el plan hasta la respuesta de /api/query."""

    def test_e3_lowercase_column_reaches_confirmation_instead_of_500(self):
        response, pending, _ = api(plan_with(monday_step('step_1', flt('estado', 'pendientes'))), context())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['status'], 'confirmation_required')
        step = pending.call_args.kwargs['proposed_selection']['query_plan']['confirmation_steps'][0]
        self.assertEqual(step['unresolved_filters'][0]['column_id'], 'estado')

    def test_exact_column_confirmation_flow_is_preserved(self):
        response, pending, _ = api(plan_with(monday_step('step_1', flt('Estado', 'Hecho'), flt('Prioridad', 'urgentes'))),
                                   context())
        self.assertEqual(response.json()['status'], 'confirmation_required')
        step = pending.call_args.kwargs['proposed_selection']['query_plan']['confirmation_steps'][0]
        self.assertEqual([f['resolution']['label_ids'] for f in step['resolved_filters']], [['1']])
        self.assertEqual([f['column_id'] for f in step['unresolved_filters']], ['prioridad'])

    def test_e4_unsupported_filter_is_a_controlled_failure(self):
        for column in ('Responsable', 'Fecha límite', 'Inexistente'):
            with self.subTest(column=column):
                response, pending, obj = api(plan_with(monday_step('step_1', flt(column, 'Ana'))), context())
                self.assertEqual(response.status_code, 200, response.text)
                body = response.json()
                self.assertEqual(body['status'], 'failed')
                detail = body['error']['details'][0]
                self.assertEqual((detail['type'], detail['service']), ('unsupported_filter', 'monday'))
                self.assertIn(column, detail['message'])
                pending.assert_not_called()
                obj.monday_service.search_by_column_filters.assert_not_called()

    def test_r5_ambiguous_column_is_a_controlled_failure(self):
        response, pending, obj = api(plan_with(monday_step('step_1', flt('estado', 'Hecho'))),
                                     context(columns=(STATUS, DUPLICATE)))
        self.assertEqual(response.status_code, 200, response.text)
        detail = response.json()['error']['details'][0]
        self.assertEqual(detail['type'], 'ambiguous_column')
        self.assertIn('Estado', detail['message'])
        pending.assert_not_called()
        obj.monday_service.search_by_column_filters.assert_not_called()

    def test_working_step_is_kept_when_another_step_is_unsupported(self):
        plan = plan_with(monday_step('step_1', flt('Estado', 'Hecho'), query='tareas hechas'),
                         monday_step('step_2', flt('Responsable', 'Ana'), query='tareas asignadas'))
        # Con pasos fallidos, la síntesis recibe un JSON con las consultas
        # disponibles (contrato previo del orquestador): la operación cita la
        # consulta del paso que sí se ejecutó.
        response, _, obj = api(plan, context(), generations=[found_generation('tareas hechas')])
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body['status'], 'success')
        self.assertEqual(body['error']['type'], 'partial_tool_failure')
        self.assertEqual([d['type'] for d in body['error']['details']], ['unsupported_filter'])
        self.assertIn("columna 'Responsable'", body['error']['details'][0]['message'])
        self.assertIn('Información pendiente', body['answer'])
        self.assertIn("columna 'Responsable'", body['answer'])
        self.assertFalse(body['evidence_sufficient'])
        obj.monday_service.search_by_column_filters.assert_called_once_with(
            project='demo', board_id='10', filters=[{'column_id': 'estado', 'label_ids': ['1']}])

    def test_payload_preparation_error_is_a_controlled_step_failure(self):
        from backend.app.services.monday_pending_payload_service import MondayFilterPreparationError
        failing = Mock(side_effect=MondayFilterPreparationError('metadata incompatible'))
        with patch.object(orch_module, 'build_monday_pending_payload', failing):
            response, pending, obj = api(plan_with(monday_step('step_1', flt('Estado', 'pendientes'))), context())
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body['status'], 'failed')
        self.assertIn('metadata incompatible', body['error']['details'][0]['message'])
        pending.assert_not_called()
        obj.monday_service.search_by_column_filters.assert_not_called()

    def test_resolved_filters_execute_normally(self):
        response, _, obj = api(plan_with(monday_step('step_1', flt('ESTADO', 'hecho'))), context(),
                               generations=[found_generation()])
        self.assertEqual(response.json()['status'], 'success', response.text)
        obj.monday_service.search_by_column_filters.assert_called_once_with(
            project='demo', board_id='10', filters=[{'column_id': 'estado', 'label_ids': ['1']}])

    def test_external_errors_are_not_hidden_as_filter_errors(self):
        external = MondayExternalError('Monday no responde', retryable=True, status_code=503)
        service = Mock(search_by_column_filters=Mock(side_effect=external))
        response, _, _ = api(plan_with(monday_step('step_1', flt('Estado', 'Hecho'))), context(), monday_service=service)
        detail = response.json()['error']['details'][0]
        self.assertEqual((detail['type'], detail['service'], detail['retryable']),
                         ('external_service_error', 'monday', True))
        # Un fallo externo al preparar el contexto sigue siendo un fallo externo:
        # no se convierte en error de filtro. Desde E1 (verificar_disponibilidad_
        # fuentes.py) bloquea el paso con su causa en lugar de un HTTP 500.
        response, pending, obj = api(plan_with(monday_step('step_1', flt('Estado', 'Hecho'))), context(),
                                     context_error=external)
        self.assertEqual(response.status_code, 200, response.text)
        detail = response.json()['error']['details'][0]
        self.assertEqual((detail['type'], detail['service'], detail['retryable']),
                         ('source_unavailable', 'monday', True))
        pending.assert_not_called()
        obj.monday_service.search_by_column_filters.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
