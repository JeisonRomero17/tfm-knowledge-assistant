"""Pruebas SIN red, LLM ni base de validacion_periodos_r14.py."""
import importlib.util
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('validacion_periodos_r14', HERE / 'validacion_periodos_r14.py')
r14 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r14)
from backend.app.core.schema_registry import SCHEMA_REGISTRY  # noqa: E402

SQL = "SELECT COUNT(*) AS count\nFROM support.cases\nWHERE ({});"


def matches(where):
    return r14.vp.shape_matches(r14.P8, r14.vp.sql_shape(SQL.format(where)))


class PlanR14Tests(unittest.TestCase):
    def test_only_p8_runs_with_a_minimal_budget(self):
        self.assertEqual([turn['id'] for phase in r14.rv.PHASES for turn in phase['turns']], ['P8'])
        self.assertEqual(r14.rv.GLOBAL_LIMITS, {'budget_usd': 2.00, 'max_attempts': 20, 'max_requests': 1})
        self.assertNotIn('requires_passed', r14.P8)

    def test_budget_covers_the_reservation_of_one_attempt(self):
        self.assertGreaterEqual(r14.rv.PHASES[0]['budget_usd'], r14.rv.MIN_PHASE_BUDGET)

    def test_other_criteria_are_those_of_the_original_harness(self):
        self.assertEqual(r14.rv.CRITERIA['control'], r14.vp.CONTROL_CRITERIA)
        self.assertIn('sin_filtro_temporal', r14.rv.CRITERIA['control'])
        self.assertIsNone(r14.P8['period'])

    def test_its_own_freeze_and_files(self):
        self.assertEqual(r14.rv.FROZEN.parent.parent.name, 'validacion_periodos_r14')
        names = [p.name for p in r14.rv.harness_files()]
        for name in ('validacion_periodos_r14.py', 'comprobar_referencia_p8.py', 'validacion_periodos.py'):
            self.assertIn(name, names)
        self.assertEqual(len(names), len(set(names)))

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'validacion_periodos_r14.py'), *args], capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


class ReferenciaP8Tests(unittest.TestCase):
    def test_reference_follows_the_registered_definition(self):
        text = json.dumps(SCHEMA_REGISTRY['cobalto']['tables']['support.cases'], ensure_ascii=False)
        found = re.search(r"'Casos abiertos' incluye ([A-Z_]+) e ([A-Z_]+)\.", text)
        self.assertEqual(set(found.groups()), set(r14.OPEN_STATES))
        self.assertIn("IN ('OPEN', 'IN_PROGRESS')", r14.P8['reference_sql'])

    def test_the_shape_is_still_strict(self):
        self.assertTrue(matches('"status" IN (\'OPEN\', \'IN_PROGRESS\')'))
        self.assertTrue(matches('"status" IN (\'IN_PROGRESS\', \'OPEN\')'))
        for where in ('"status" = \'OPEN\'', '"status" IN (\'OPEN\')', '"status" IN (\'OPEN\', \'IN_PROGRESS\', \'CLOSED\')',
                      '"status" IN (\'OPEN\', \'IN_PROGRESS\'))\n  AND ("status" IN (\'OPEN\', \'IN_PROGRESS\')',
                      '"status" IN (\'OPEN\', \'IN_PROGRESS\'))\n  AND ("created_at" >= CURRENT_DATE AND "created_at" < CURRENT_DATE + 1'):
            with self.subTest(where=where):
                self.assertFalse(matches(where))


class EvidenciaConservadaTests(unittest.TestCase):
    def test_original_harness_and_results_are_kept(self):
        base = (HERE.parent / 'validacion_periodos' / 'validacion_periodos.py').read_text(encoding='utf-8')
        self.assertIn("c.status = 'OPEN'", base)
        for name in ('validacion_periodos', 'validacion_periodos_r12', 'validacion_periodos_r13'):
            self.assertTrue((HERE.parent / name / 'RESULTADO.md').exists())
            self.assertTrue((HERE.parent / name / 'salida' / 'resumen.json').exists())

    def test_r13_recorded_p8_keeps_its_original_verdict(self):
        summary = json.loads((HERE.parent / 'validacion_periodos_r13' / 'salida' / 'resumen.json').read_text(encoding='utf-8'))
        self.assertFalse(summary['turns']['P8']['passes'])
        self.assertTrue(all(summary['turns'][name]['passes'] for name in ('P1', 'P2', 'P3', 'P3b', 'P4', 'P5', 'P6', 'P7')))


if __name__ == '__main__':
    unittest.main(verbosity=1)
