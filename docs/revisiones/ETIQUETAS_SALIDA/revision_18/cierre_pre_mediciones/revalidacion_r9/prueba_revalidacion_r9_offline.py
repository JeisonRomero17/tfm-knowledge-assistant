"""Pruebas SIN red, LLM ni base de revalidacion_r9.py. Reutiliza el servidor simulado y las respuestas grabadas de las pruebas del arnés r8."""
import copy
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


r9 = load('revalidacion_r9', HERE / 'revalidacion_r9.py')
base = load('prueba_r8', HERE.parent / 'revalidacion_r8' / 'prueba_revalidacion_r8_offline.py')
base.rv, base.vh, base.e3 = r9.rv, r9.rv.vh, r9.rv.e3
rv = r9.rv


class PlanR9Tests(unittest.TestCase):
    def test_only_the_pending_phases(self):
        self.assertEqual([(p['id'], p['budget_usd'], p['max_attempts']) for p in rv.PHASES], [('F3_temporal', 2.5, 30), ('F4_e6', 3.5, 60)])
        self.assertEqual([t['id'] for p in rv.PHASES for t in p['turns']], ['T1', 'T2', 'E6_r1', 'E6_r2', 'E6_r3'])

    def test_exact_global_limits(self):
        self.assertEqual(rv.GLOBAL_LIMITS, {'budget_usd': 5.00, 'max_attempts': 90, 'max_requests': 5})
        self.assertEqual(sum(p['max_attempts'] for p in rv.PHASES), rv.GLOBAL_LIMITS['max_attempts'])

    def test_freeze_is_its_own_and_covers_the_new_check(self):
        self.assertEqual(rv.FROZEN.parent.parent.name, 'revalidacion_r9')
        names = [p.name for p in rv.harness_files()]
        for expected in ('revalidacion_r9.py', 'revalidacion_r8.py', 'comprobar_antes_de_hoy.py', 'comprobar_dia_utc.py', 'registrador.py'):
            self.assertIn(expected, names)
        self.assertEqual(len(names), len(set(names)))

    def test_r8_results_are_not_part_of_this_run(self):
        self.assertNotIn('r8/salida', str(rv.FROZEN).replace('\\', '/'))
        self.assertTrue((HERE.parent / 'revalidacion_r8' / 'RESULTADO.md').exists())

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'revalidacion_r9.py'), *args], capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


class EjecucionR9Tests(unittest.TestCase):
    def test_runs_only_t1_t2_and_e6_with_their_limits(self):
        summary, script = base.run(base.happy())
        self.assertTrue(summary['passes'], summary['turns'])
        self.assertEqual(summary['ledger']['requests'], 5)
        self.assertEqual([s.limits['budget_usd'] for s in base.FakeServer.instances], [2.5, 3.5])
        self.assertEqual({p['question'] for p in script.payloads}, {rv.T1['question'], rv.T2['question'], rv.e3.QUESTION_E6})
        self.assertNotIn(rv.ve.QUESTION, [p['question'] for p in script.payloads])

    def test_budget_shrinks_across_the_two_phases(self):
        t1, t2 = base.t_pair()
        t1 = (*t1[:2], 1.5, *t1[3:])
        summary, _ = base.run(base.happy(t=(t1, t2)))
        self.assertAlmostEqual(base.FakeServer.instances[1].limits['budget_usd'], round(5.0 - summary['ledger']['phases'][0]['cost_usd'], 6))

    def test_e6_is_not_started_if_t1_fails(self):
        t1, t2 = base.t_pair()
        body, internal, *rest = t1
        internal = copy.deepcopy(internal)
        internal['steps']['step_1']['result']['temporal_reference'].update(day_verified=False)
        summary, script = base.run(base.happy(t=((body, internal, *rest), t2)))
        self.assertFalse(summary['passes'])
        self.assertEqual(len(base.FakeServer.instances), 1)
        self.assertEqual([p['question'] for p in script.payloads], [rv.T1['question']])

    def test_temporal_precheck_runs_both_scripts_and_any_failure_stops(self):
        calls = []

        def fake(args, **kwargs):
            calls.append(Path(args[3]).name)
            return subprocess.CompletedProcess(args, 1 if 'antes_de_hoy' in args[3] else 0, stdout='x', stderr='')
        with tempfile.TemporaryDirectory() as folder, patch.object(r9.subprocess, 'run', fake):
            self.assertFalse(r9.temporal_checks(Path(folder)))
        self.assertEqual(calls, ['comprobar_dia_utc.py', 'comprobar_antes_de_hoy.py'])


if __name__ == '__main__':
    unittest.main(verbosity=1)
