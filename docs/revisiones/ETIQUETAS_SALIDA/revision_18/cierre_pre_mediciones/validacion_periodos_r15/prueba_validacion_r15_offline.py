"""Pruebas SIN red, LLM ni base de validacion_periodos_r15.py."""
import importlib.util
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('validacion_periodos_r15', HERE / 'validacion_periodos_r15.py')
r15 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r15)
from backend.app.core.schema_registry import SCHEMA_REGISTRY  # noqa: E402

SQL = "SELECT COUNT(*) AS count\nFROM support.cases\nWHERE ({});"


def matches(where):
    return r15.vp.shape_matches(r15.P8, r15.vp.sql_shape(SQL.format(where)))


class PlanR15Tests(unittest.TestCase):
    def test_only_p8_runs_with_a_minimal_budget(self):
        self.assertEqual([turn['id'] for phase in r15.rv.PHASES for turn in phase['turns']], ['P8'])
        self.assertEqual(r15.rv.GLOBAL_LIMITS, {'budget_usd': 2.00, 'max_attempts': 25, 'max_requests': 2})
        self.assertNotIn('requires_passed', r15.P8)

    def test_budget_covers_the_reservation_of_one_attempt(self):
        self.assertGreaterEqual(r15.rv.PHASES[0]['budget_usd'], r15.rv.MIN_PHASE_BUDGET)

    def test_other_criteria_are_those_of_the_original_harness(self):
        self.assertEqual(r15.rv.CRITERIA['control'], r15.vp.CONTROL_CRITERIA)
        self.assertIn('sin_filtro_temporal', r15.rv.CRITERIA['control'])
        self.assertIsNone(r15.P8['period'])

    def test_its_own_freeze_and_files(self):
        self.assertEqual(r15.rv.FROZEN.parent.parent.name, 'validacion_periodos_r15')
        names = [p.name for p in r15.rv.harness_files()]
        for name in ('validacion_periodos_r15.py', 'comprobar_referencia_p8.py', 'validacion_periodos.py'):
            self.assertIn(name, names)
        self.assertEqual(len(names), len(set(names)))

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'validacion_periodos_r15.py'), *args], capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


class ReferenciaP8Tests(unittest.TestCase):
    def test_reference_follows_the_registered_definition(self):
        text = json.dumps(SCHEMA_REGISTRY['cobalto']['tables']['support.cases'], ensure_ascii=False)
        found = re.search(r"'Casos abiertos' incluye ([A-Z_]+) e ([A-Z_]+)\.", text)
        self.assertEqual(set(found.groups()), set(r15.OPEN_STATES))
        self.assertIn("IN ('OPEN', 'IN_PROGRESS')", r15.P8['reference_sql'])

    def test_the_shape_is_still_strict(self):
        self.assertTrue(matches('"status" IN (\'OPEN\', \'IN_PROGRESS\')'))
        self.assertTrue(matches('"status" IN (\'IN_PROGRESS\', \'OPEN\')'))
        for where in ('"status" = \'OPEN\'', '"status" IN (\'OPEN\')', '"status" IN (\'OPEN\', \'IN_PROGRESS\', \'CLOSED\')',
                      '"status" IN (\'OPEN\', \'IN_PROGRESS\'))\n  AND ("status" IN (\'OPEN\', \'IN_PROGRESS\')',
                      '"status" IN (\'OPEN\', \'IN_PROGRESS\'))\n  AND ("created_at" >= CURRENT_DATE AND "created_at" < CURRENT_DATE + 1'):
            with self.subTest(where=where):
                self.assertFalse(matches(where))


class Phase:
    def __init__(self, bodies):
        self.bodies, self.sent, self.server = list(bodies), [], SimpleNamespace(log_text=lambda: '')

    def exchange(self, payload, out):
        self.sent.append((payload, out.name))
        return {'body': self.bodies.pop(0), 'conversation': 'c1', 'internal': {}}


class RutaAclaracionP8Tests(unittest.TestCase):
    CLARIFICATION = {'status': 'clarification_required', 'clarification': {'id': 'x1', 'message': '¿Quieres el estado actual o los creados hoy?', 'options': []}}
    FINAL = {'status': 'success'}

    def run_flow(self, bodies):
        phase, turns = Phase(bodies), {}
        with patch.object(r15.rv, 'common_checks', return_value={'comun': True}), patch.object(r15.vp, 'evaluate_case', return_value={'evaluado': True}) as evaluate, \
                patch.object(r15.vp.e3, 'sql_result', return_value=({}, {})), patch.object(r15.rv, 'summarize', side_effect=lambda exchange, checks, route=None, **extra: {'passes': all(checks.values()), 'route': route, 'checks': checks}):
            r15.run_turn(phase, r15.P8, {}, {'P8': 32}, turns, Path('salida'), None)
        return phase, turns, evaluate

    def test_direct_answer_uses_one_request(self):
        phase, turns, evaluate = self.run_flow([self.FINAL])
        self.assertEqual(len(phase.sent), 1)
        self.assertEqual(turns['P8']['route'], 'directa')
        self.assertEqual(evaluate.call_count, 1)

    def test_pertinent_clarification_is_answered_and_is_not_a_failure(self):
        phase, turns, evaluate = self.run_flow([self.CLARIFICATION, self.FINAL])
        self.assertEqual(len(phase.sent), 2)
        self.assertEqual(phase.sent[1][0], {'question': r15.FIXED_REPLY, 'conversation_id': 'c1', 'clarification_id': 'x1'})
        self.assertEqual(phase.sent[1][1], 'P8_respuesta_fijada')
        self.assertTrue(turns['P8_aclaracion']['passes'])
        self.assertEqual(turns['P8']['route'], 'aclaracion')
        self.assertTrue(turns['P8']['passes'])
        self.assertEqual(evaluate.call_count, 1)

    def test_impertinent_clarification_stops_without_a_second_request(self):
        body = {'status': 'clarification_required', 'clarification': {'id': 'x1', 'message': '¿De qué proyecto?', 'options': [{'id': '1', 'label': 'Atlas'}]}}
        phase, turns, evaluate = self.run_flow([body])
        self.assertEqual(len(phase.sent), 1)
        self.assertFalse(turns['P8_aclaracion']['passes'])
        evaluate.assert_not_called()

    def test_a_second_clarification_is_evaluated_and_there_is_no_third_request(self):
        phase, turns, evaluate = self.run_flow([self.CLARIFICATION, self.CLARIFICATION])
        self.assertEqual(len(phase.sent), 2)
        self.assertEqual(evaluate.call_count, 1)

    def test_clarification_without_identifier_is_not_answered(self):
        body = {'status': 'clarification_required', 'clarification': {'message': '¿El estado actual?', 'options': []}}
        phase, turns, _ = self.run_flow([body])
        self.assertEqual(len(phase.sent), 1)
        self.assertFalse(turns['P8_aclaracion']['passes'])

    def test_fixed_reply_reads_as_the_registered_state_and_asks_for_no_period(self):
        from backend.app.services.structured_sql_service import temporal_reading
        self.assertIsNone(temporal_reading(r15.FIXED_REPLY))
        self.assertIn('abiertos', r15.FIXED_REPLY)


class EvidenciaConservadaTests(unittest.TestCase):
    def test_r14_recorded_p8_keeps_its_original_verdict(self):
        summary = json.loads((HERE.parent / 'validacion_periodos_r14' / 'salida' / 'resumen.json').read_text(encoding='utf-8'))
        self.assertFalse(summary['turns']['P8']['passes'])

    def test_original_harness_and_results_are_kept(self):
        base = (HERE.parent / 'validacion_periodos' / 'validacion_periodos.py').read_text(encoding='utf-8')
        self.assertIn("c.status = 'OPEN'", base)
        for name in ('validacion_periodos', 'validacion_periodos_r12', 'validacion_periodos_r13', 'validacion_periodos_r14'):
            self.assertTrue((HERE.parent / name / 'RESULTADO.md').exists())
            self.assertTrue((HERE.parent / name / 'salida' / 'resumen.json').exists())

    def test_r13_recorded_p8_keeps_its_original_verdict(self):
        summary = json.loads((HERE.parent / 'validacion_periodos_r13' / 'salida' / 'resumen.json').read_text(encoding='utf-8'))
        self.assertFalse(summary['turns']['P8']['passes'])
        self.assertTrue(all(summary['turns'][name]['passes'] for name in ('P1', 'P2', 'P3', 'P3b', 'P4', 'P5', 'P6', 'P7')))


if __name__ == '__main__':
    unittest.main(verbosity=1)
