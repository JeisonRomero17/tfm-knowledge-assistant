"""Guarda de dependencias válidas en la corrección del planificador (sin red ni LLM).

La corrección solo se intenta ante autodependencias, el único error de identidad cuya recuperación está acreditada, y solo
se acepta si conserva exactamente las dependencias válidas, comprobadas por el paso al que apuntan aunque cambien los
identificadores. Las referencias a pasos inexistentes o posteriores y los identificadores vacíos o repetidos siguen
bloqueando sin llamada. Las guardas posteriores (evidencia documental, conservación de criterios) no cambian: un plan de un
único paso no acredita por sí solo que tenga toda la información necesaria.
"""
from verificar_revalidacion2_fallos import *

import contextlib
import io
import json
import unittest
from types import SimpleNamespace

from backend.app.models.planner_models import QueryPlan as DpQueryPlan
from backend.app.services import analysis_state_service as dp_asm
from backend.app.services import orchestrator_service as dp_om
from backend.app.services import planner_service as dp_psm

RAG = {'step_id': 'step_1', 'tool': 'rag_search', 'domain': 'cobalto', 'query': 'SLA documentado de Cobalto', 'depends_on': []}
SQL = {'step_id': 'step_2', 'tool': 'sql_query', 'domain': 'cobalto', 'query': 'Casos que incumplen el SLA',
       'user_fragment': '¿cuántos casos incumplen el SLA?', 'depends_on': ['step_1']}
MONDAY = {'step_id': 'step_3', 'tool': 'monday_search', 'domain': 'cobalto', 'query': 'Tareas del SLA', 'depends_on': []}


def dp_plan(*steps):
    return DpQueryPlan.model_validate({'reasoning': 'prueba', 'status': 'ready', 'message': None, 'steps': [dict(s) for s in steps]})


def dp_correct(plan, reply):
    calls = []

    def parse(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(output_parsed=reply)
    client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = dp_psm.correct_plan_identity(client, 'mock', plan, 'q', 'SISTEMA', 'USUARIO', type(plan))
    return result, calls, out.getvalue()


def dp_valid(plan):
    try:
        dp_om.OrchestratorService._normalize_plan_identity(plan)
        return True
    except ValueError:
        return False


class DependenciasValidasConservadasTests(unittest.TestCase):
    def test_removing_only_the_self_dependency_keeps_the_documentary_dependency(self):
        plan = dp_plan(RAG, {**SQL, 'depends_on': ['step_1', 'step_2']})
        self.assertFalse(dp_valid(plan))
        result, calls, log = dp_correct(plan, dp_plan(RAG, SQL))
        self.assertEqual(len(calls), 1)
        self.assertIn('"outcome": "corrected"', log)
        self.assertEqual(result.steps[1].depends_on, ['step_1'])
        self.assertTrue(dp_valid(result))

    def test_losing_the_documentary_step_dependency_is_rejected(self):
        plan = dp_plan(RAG, {**SQL, 'depends_on': ['step_1', 'step_2']})
        result, calls, log = dp_correct(plan, dp_plan(RAG, {**SQL, 'depends_on': []}))
        self.assertEqual(len(calls), 1)
        self.assertIn('"outcome": "rejected_dependencies"', log)
        self.assertIs(result, plan)
        self.assertFalse(dp_valid(result))  # el orquestador lo detiene

    def test_adding_or_redirecting_a_dependency_is_rejected(self):
        plan = dp_plan(RAG, MONDAY | {'step_id': 'step_2'}, {**SQL, 'step_id': 'step_3', 'depends_on': ['step_1', 'step_3']})
        added = dp_plan(RAG, MONDAY | {'step_id': 'step_2'}, {**SQL, 'step_id': 'step_3', 'depends_on': ['step_1', 'step_2']})
        redirected = dp_plan(RAG, MONDAY | {'step_id': 'step_2'}, {**SQL, 'step_id': 'step_3', 'depends_on': ['step_2']})
        for name, reply in (('añadida', added), ('redirigida', redirected)):
            with self.subTest(dependencia=name):
                result, _, log = dp_correct(plan, reply)
                self.assertIn('"outcome": "rejected_dependencies"', log)
                self.assertIs(result, plan)

    def test_the_recorded_single_step_self_dependency_is_correctable(self):
        plan = R2PendingPlan.model_validate_json(r2_output('R1', 71))
        fixed = plan.model_copy(deep=True)
        fixed.steps[0].depends_on = []
        result, calls, log = dp_correct(plan, fixed)
        self.assertEqual((len(calls), result.steps[0].depends_on), (1, []))
        self.assertIn('"outcome": "corrected"', log)


class DependenciasRenombradoTests(unittest.TestCase):
    def test_renaming_keeps_the_dependency_by_the_step_it_points_to(self):
        plan = dp_plan(RAG, {**SQL, 'depends_on': ['step_1', 'step_2']})
        renamed = dp_plan(RAG | {'step_id': 'doc'}, {**SQL, 'step_id': 'sql', 'depends_on': ['doc']})
        result, _, log = dp_correct(plan, renamed)
        self.assertIn('"outcome": "corrected"', log)
        self.assertEqual([(s.step_id, s.depends_on) for s in result.steps], [('doc', []), ('sql', ['doc'])])

    def test_swapping_names_without_changing_the_targets_is_accepted(self):
        plan = dp_plan(RAG, {**SQL, 'depends_on': ['step_1', 'step_2']})
        swapped = dp_plan(RAG | {'step_id': 'step_2'}, {**SQL, 'step_id': 'step_1', 'depends_on': ['step_2']})
        result, _, log = dp_correct(plan, swapped)
        self.assertIn('"outcome": "corrected"', log)
        self.assertEqual(result.steps[1].depends_on, ['step_2'])  # apunta al mismo paso (el RAG), con otro nombre

    def test_a_rename_that_points_to_another_step_is_rejected(self):
        plan = dp_plan(RAG, MONDAY | {'step_id': 'step_2'}, {**SQL, 'step_id': 'step_3', 'depends_on': ['step_1', 'step_3']})
        moved = dp_plan(RAG | {'step_id': 'a'}, MONDAY | {'step_id': 'b'}, {**SQL, 'step_id': 'c', 'depends_on': ['b']})
        result, _, log = dp_correct(plan, moved)
        self.assertIn('"outcome": "rejected_dependencies"', log)
        self.assertIs(result, plan)


class DependenciasAmbiguasTests(unittest.TestCase):
    def test_duplicate_ids_in_the_correction_are_rejected(self):
        plan = dp_plan(RAG, {**SQL, 'depends_on': ['step_1', 'step_2']})
        duplicated = dp_plan(RAG, {**SQL, 'step_id': 'step_1', 'depends_on': ['step_1']})
        result, _, log = dp_correct(plan, duplicated)
        self.assertIn('"outcome": "rejected_dependencies"', log)
        self.assertIs(result, plan)

    def test_an_invalid_reference_left_by_the_correction_is_rejected_by_the_guard(self):
        plan = dp_plan(RAG, {**SQL, 'depends_on': ['step_1', 'step_2']})
        for name, depends_on in (('inexistente', ['step_1', 'step_9']), ('posterior', ['step_1', 'step_3'])):
            reply = dp_plan(RAG, {**SQL, 'depends_on': depends_on}, MONDAY) if name == 'posterior' else dp_plan(RAG, {**SQL, 'depends_on': depends_on})
            with self.subTest(referencia=name):
                result, _, log = dp_correct(plan if name != 'posterior' else dp_plan(RAG, {**SQL, 'depends_on': ['step_1', 'step_2']}, MONDAY), reply)
                self.assertIn('"outcome": "rejected_dependencies"', log)

    def test_empty_ids_in_the_correction_are_rejected(self):
        plan = dp_plan(RAG, {**SQL, 'depends_on': ['step_1', 'step_2']})
        empty = dp_plan(RAG | {'step_id': ' '}, {**SQL, 'depends_on': [' ']})
        result, _, log = dp_correct(plan, empty)
        self.assertIn('"outcome": "rejected_dependencies"', log)

    def test_duplicate_or_empty_ids_in_the_original_make_no_call(self):
        for name, plan in (('repetido', dp_plan(RAG, {**SQL, 'step_id': 'step_1', 'query': 'otra', 'depends_on': ['step_1']})),
                           ('vacío', dp_plan(RAG | {'step_id': ''}, {**SQL, 'depends_on': ['step_2']}))):
            with self.subTest(identificador=name):
                result, calls, log = dp_correct(plan, None)
                self.assertEqual(calls, [])
                self.assertIn('"outcome": "not_correctable"', log)
                self.assertIs(result, plan)


class DependenciasNoAcreditadasTests(unittest.TestCase):
    def test_missing_and_later_references_keep_blocking_without_a_call(self):
        missing = dp_plan(RAG, {**SQL, 'depends_on': ['step_9']})
        later = dp_plan({**SQL, 'step_id': 'step_1', 'depends_on': ['step_2']}, RAG | {'step_id': 'step_2'})
        mixed = dp_plan(RAG, {**SQL, 'depends_on': ['step_2', 'step_9']})
        for name, plan in (('inexistente', missing), ('posterior', later), ('autodependencia y otra inválida', mixed)):
            with self.subTest(referencia=name):
                result, calls, log = dp_correct(plan, None)
                self.assertEqual(calls, [])
                self.assertIn('"outcome": "not_correctable"', log)
                self.assertFalse(dp_valid(result))

    def test_a_valid_plan_makes_no_call(self):
        result, calls, _ = dp_correct(dp_plan(RAG, SQL), None)
        self.assertEqual(calls, [])


class DependenciasGuardasPosterioresTests(unittest.TestCase):
    """Un plan de un único paso, aunque corregido y válido, no acredita tener la información necesaria."""

    def test_a_corrected_single_sql_step_still_needs_its_documentary_evidence(self):
        corrected = dp_plan({**SQL, 'step_id': 'step_1', 'depends_on': [], 'analysis_scope_id': 'scope'})
        self.assertTrue(dp_valid(corrected))
        state = {'execute_scope_ids': ['scope'], 'scopes': [{'scope_id': 'scope', 'domain': 'cobalto', 'entity': 'support.cases', 'criteria': {
            'population': {'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': 'casos'},
            'sla_rule': {'statement': 'Incumplen el SLA documentado.', 'origin': 'documentation', 'evidence_quote': 'incumplen el SLA'}}}]}
        with self.assertRaisesRegex(ValueError, 'requiere evidencia documental'):
            dp_asm.bind_analysis_criteria(corrected, state)

    def test_with_its_documentary_step_the_same_plan_passes_that_guard(self):
        plan = dp_plan(RAG, {**SQL, 'analysis_scope_id': 'scope'})
        state = {'execute_scope_ids': ['scope'], 'scopes': [{'scope_id': 'scope', 'domain': 'cobalto', 'entity': 'support.cases', 'criteria': {
            'population': {'statement': 'Casos de Cobalto.', 'origin': 'user', 'evidence_quote': 'casos'},
            'sla_rule': {'statement': 'Incumplen el SLA documentado.', 'origin': 'documentation', 'evidence_quote': 'incumplen el SLA'}}}]}
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                dp_asm.bind_analysis_criteria(plan, state)
            except ValueError as exc:
                self.assertNotIn('requiere evidencia documental', str(exc))


class DependenciasConservacionTests(unittest.TestCase):
    def test_every_recorded_plan_keeps_its_outcome(self):
        """Todas las salidas reales del planificador de las tres ejecuciones: los válidos no llaman, y los únicos
        corregibles son las autodependencias registradas (P3b R3 de la batería; P6 R1 y R3 de la segunda revalidación)."""
        correctable, total = [], 0
        sources = [(bat_output, bat_all_turns, bat_turn_attempts, 'bateria')]
        for round_, turn in bat_all_turns():
            for attempt, name in bat_turn_attempts(round_, turn):
                if name in ('QueryPlan', 'PendingClarificationPlan'):
                    model = DpQueryPlan if name == 'QueryPlan' else R2PendingPlan
                    plan = model.model_validate_json(bat_output(round_, attempt))
                    if plan.status == 'ready':
                        total += 1
                        if dp_psm.correctable_identity_error(plan):
                            correctable.append(('bateria', round_, turn))
        for round_ in ('R1', 'R2', 'R3'):
            for line in (REVAL2 / round_ / 'registro' / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines():
                row = json.loads(line)
                if row.get('sent') and row['format'] in ('QueryPlan', 'PendingClarificationPlan'):
                    model = DpQueryPlan if row['format'] == 'QueryPlan' else R2PendingPlan
                    plan = model.model_validate_json(r2_output(round_, row['attempt']))
                    if plan.status == 'ready':
                        total += 1
                        if dp_psm.correctable_identity_error(plan):
                            correctable.append(('revalidacion_2', round_, row['attempt']))
        self.assertGreater(total, 100)
        self.assertEqual(correctable, [('bateria', 'R3', 'P3b_respuesta_fijada'), ('revalidacion_2', 'R1', 71), ('revalidacion_2', 'R3', 70)])
        self.assertIsNotNone(sources)


if __name__ == '__main__':
    unittest.main(verbosity=1)
