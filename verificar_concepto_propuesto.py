"""Regresión acumulada: retirada de proposed_concept (E7).

resolve_hybrid_concept aceptaba proposed_concept y, con él, devolvía
status=confirmation_required, source=llm_proposal. Ningún consumidor lo pasa:
- el único llamador de producción, resolve_monday_plan_filters, usa context,
  requested_term y column_name;
- MondayFilter, el modelo del Planner, no tiene ese campo.
Esa rama, su auxiliar _get_labels y la agregación
`confirmation_required` del paso eran inalcanzables.

El flujo real de confirmación no depende de ellos: clarification_required →
payload pendiente → respuesta confirmation_required → /confirm → /execute.

Real: análisis estático del código, resolutor, agregación de filtros,
payload pendiente y orquestador hasta /api/query. Simulado: catálogo,
planner, contexto semántico, repositorio de pendientes y LLM.
"""
from verificar_presentacion_reparacion import *
import ast
import inspect
from backend.app.models.planner_models import MondayFilter
from backend.app.services import monday_hybrid_resolver as hybrid_module
from backend.app.services import monday_plan_filter_service as filter_module

PRODUCTION = [path for path in Path('backend/app').rglob('*.py')
              if ' OLD' not in path.name and 'OLD.' not in path.name and 'backup' not in path.name]


class NoConsumersTests(unittest.TestCase):
    """Evidencia de que no hay consumidores reales."""

    def test_no_production_code_passes_or_reads_a_proposal(self):
        for path in PRODUCTION:
            source = path.read_text(encoding='utf-8')
            with self.subTest(path=str(path)):
                self.assertNotIn('proposed_concept', source)
                self.assertNotIn('llm_proposal', source)

    def test_every_resolver_call_uses_only_term_and_column(self):
        calls = []
        for path in PRODUCTION + [Path(p) for p in Path('.').glob('verificar_*.py')]:
            tree = ast.parse(path.read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, 'id', getattr(node.func, 'attr', None)) == 'resolve_hybrid_concept':
                    calls.append((str(path), len(node.args), sorted(k.arg for k in node.keywords)))
        self.assertTrue(calls)
        for path, positional, keywords in calls:
            with self.subTest(path=path):
                self.assertLessEqual(positional, 3)
                self.assertTrue(set(keywords) <= {'context', 'requested_term', 'column_name'}, keywords)

    def test_planner_filter_model_has_no_proposal_field(self):
        self.assertEqual(set(MondayFilter.model_fields), {'column_name', 'requested_term'})


class DeadCodeRemovedTests(unittest.TestCase):

    def test_resolver_signature(self):
        self.assertEqual(list(inspect.signature(hybrid_module.resolve_hybrid_concept).parameters),
                         ['context', 'requested_term', 'column_name'])
        self.assertFalse(hasattr(hybrid_module, '_get_labels'))

    def test_no_unreachable_filter_status(self):
        for module in (hybrid_module, filter_module):
            with self.subTest(module=module.__name__):
                self.assertNotIn('confirmation_required', inspect.getsource(module))


class ConfirmationFlowPreservedTests(unittest.TestCase):
    """El flujo real de confirmación sigue intacto."""

    def test_unresolved_term_still_reaches_confirmation(self):
        response, pending, obj = api(plan_with(monday_step('step_1', flt('Estado', 'pendientes de cierre'))), context())
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'confirmation_required'), response.text)
        pending.assert_called_once()
        obj.monday_service.search_by_column_filters.assert_not_called()
        scope = pending.call_args.kwargs['proposed_selection']['query_plan']['confirmation_steps'][0]
        self.assertEqual(scope['unresolved_filters'][0]['column_id'], 'estado')

    def test_resolver_outcomes_are_unchanged(self):
        rules = {'cerradas': {'column_id': 'estado', 'label_ids': ['1']}}
        cases = [
            (context(), 'Hecho', 'Estado', 'resolved'),
            (context(), 'pendientes de cierre', 'Estado', 'clarification_required'),
            (context(rules=rules), 'cerradas', 'Estado', 'resolved'),
            (context(), 'Ana', 'Responsable', 'unsupported_filter'),
            (context(columns=(STATUS, DUPLICATE)), 'Hecho', 'estado', 'ambiguous_column'),
        ]
        for ctx, term, column, expected in cases:
            with self.subTest(term=term, column=column):
                self.assertEqual(resolve_hybrid_concept(ctx, term, column)['status'], expected)


if __name__ == '__main__':
    unittest.main(verbosity=2)
