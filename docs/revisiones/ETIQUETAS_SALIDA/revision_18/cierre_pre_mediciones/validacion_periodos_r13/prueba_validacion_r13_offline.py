"""Pruebas SIN red, LLM ni base de validacion_periodos_r13.py. Los criterios se prueban en prueba_validacion_periodos_offline.py."""
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('validacion_periodos_r13', HERE / 'validacion_periodos_r13.py')
r13 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r13)


class PlanR13Tests(unittest.TestCase):
    def test_same_cases_and_limits_as_the_frozen_plan_of_r12(self):
        self.assertEqual([c['id'] for c in r13.vp.CASES], ['P1', 'P2', 'P3', 'P3b', 'P4', 'P5', 'P6', 'P7', 'P8'])
        self.assertEqual(r13.rv.GLOBAL_LIMITS, {'budget_usd': 2.50, 'max_attempts': 110, 'max_requests': 11})

    def test_its_own_freeze_and_files(self):
        self.assertEqual(r13.rv.FROZEN.parent.parent.name, 'validacion_periodos_r13')
        names = [p.name for p in r13.rv.harness_files()]
        self.assertIn('validacion_periodos_r13.py', names)
        self.assertIn('validacion_periodos.py', names)
        self.assertEqual(len(names), len(set(names)))

    def test_earlier_evidence_is_kept(self):
        self.assertTrue((HERE.parent / 'validacion_periodos' / 'RESULTADO.md').exists())
        self.assertTrue((HERE.parent / 'validacion_periodos' / 'salida' / 'resumen.json').exists())
        self.assertTrue((HERE.parent / 'validacion_periodos_r12' / 'RESULTADO.md').exists())
        self.assertTrue((HERE.parent / 'validacion_periodos_r12' / 'salida' / 'resumen.json').exists())

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'validacion_periodos_r13.py'), *args], capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=1)
