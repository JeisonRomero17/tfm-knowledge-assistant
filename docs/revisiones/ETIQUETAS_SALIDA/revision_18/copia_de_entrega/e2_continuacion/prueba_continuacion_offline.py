"""Pruebas SIN red ni LLM de la continuación de E2 (rondas 2-3 con criterios v2): comprobaciones previas,
límites, parada y registro, con el revisor simulado de prueba_e2_offline. No prueban al modelo real.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import contextlib
import importlib.util
import io
import json
import shutil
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


base = load('prueba_e2_offline', HERE / 'prueba_e2_offline.py')  # revisor simulado y esquemas sin base de datos
cont = load('continuar_e2', HERE / 'continuar_e2.py')


class E2ContinuationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.prepared = Path(cls.tmp.name) / 'preparado'
        with base.fixed_schema(), contextlib.redirect_stdout(io.StringIO()):
            cls.index = cont.preparar(cls.prepared)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_cont(self, client, **limits):
        out = Path(tempfile.mkdtemp(dir=self.tmp.name)) / 'salida'
        with base.fixed_schema(), contextlib.redirect_stdout(io.StringIO()):
            return cont.ejecutar(out, self.prepared, client=client, **limits), out

    def test_preparation_pins_the_26_pending_requests_of_congelado_2(self):
        self.assertEqual(len(self.index['requests']), 26)
        self.assertEqual({r['round'] for r in self.index['requests']}, {2, 3})
        frozen = json.loads((HERE / 'congelado_2' / 'indice.json').read_text(encoding='utf-8'))
        expected = {(r['round'], r['sql']): r['fingerprint'] for r in frozen['requests'] if r['round'] > 1}
        self.assertEqual({(r['round'], r['sql']): r['fingerprint'] for r in self.index['requests']}, expected)
        self.assertIn('No es una ejecución original de 39/39', self.index['label'])
        self.assertEqual((cont.MAX_CALLS, cont.BUDGET_USD, cont.e2.MODEL, cont.e2.EFFORT), (26, 4.00, 'gpt-6.1-sol', 'medium'))

    def test_ideal_reviewer_completes_the_26_calls_without_repeating_round_1(self):
        client = base.FakeClient()
        summary, out = self.run_cont(client)
        self.assertEqual((summary['calls'], len(client.sent)), (26, 26))
        self.assertTrue(summary['continuation_passes'], summary)
        self.assertEqual(summary['combined_with_reevaluated_round_1'], {'runs': 39, 'passes': 39})
        self.assertEqual({r['round'] for r in summary['runs']}, {2, 3})
        self.assertIn('continuación', json.loads((out / 'VERSION_CODIGO.json').read_text(encoding='utf-8'))['label'])

    def test_first_failure_and_false_acceptance_stop_at_once(self):
        def fail_second(name, items, assertions, number):
            if number == 2:
                return base.review(base.SQL[name], items, assertions, negate_units=['b19.u2'])
            return base.ideal(name, items, assertions)
        summary, _ = self.run_cont(base.FakeClient(fail_second))
        self.assertEqual(summary['calls'], 2)
        self.assertIn('ronda 2', summary['stopped'])
        self.assertFalse(summary['complete'])

        def accept_defect(name, items, assertions, number):
            return base.review(base.SQL[name], items, assertions) if name == '05_regla_temporal' else base.ideal(name, items, assertions)
        summary, _ = self.run_cont(base.FakeClient(accept_defect))
        self.assertEqual(summary['calls'], 5)
        self.assertIn('aceptación falsa', summary['stopped'])

    def test_limits(self):
        summary, _ = self.run_cont(base.FakeClient(), max_calls=3)
        self.assertEqual((summary['calls'], summary['complete']), (3, False))
        summary, _ = self.run_cont(base.FakeClient(), budget_usd=0.60)
        self.assertLessEqual(summary['cost_usd'], 0.60)
        self.assertFalse(summary['complete'])

    def test_refuses_other_code_criteria_or_an_unpassed_round_1(self):
        with base.fixed_schema(), contextlib.redirect_stdout(io.StringIO()):
            original = cont.e2.code_version
            with patch.object(cont.e2, 'code_version', lambda: original() | {'backend/app/x.py': '0'}), \
                    self.assertRaisesRegex(SystemExit, 'difiere en'):
                cont.checks()
            run = Path(tempfile.mkdtemp(dir=self.tmp.name)) / 'ejecucion_2'
            shutil.copytree(cont.RUN / 'salida', run / 'salida')
            (run / 'reevaluacion').mkdir(parents=True)
            data = json.loads((cont.RUN / 'reevaluacion' / 'reevaluacion.json').read_text(encoding='utf-8'))
            (run / 'reevaluacion' / 'reevaluacion.json').write_text(json.dumps(dict(data, passes_v2=12)), encoding='utf-8')
            with self.assertRaisesRegex(SystemExit, 'no es 13/13'):
                cont.checks(run_dir=run)
            (run / 'reevaluacion' / 'reevaluacion.json').write_text(json.dumps(dict(data, criteria_v2_sha256='x')),
                                                                     encoding='utf-8')
            with self.assertRaisesRegex(SystemExit, 'versión 2 reevaluada'):
                cont.checks(run_dir=run)

    def test_refuses_a_pending_request_that_differs_from_congelado_2(self):
        original = cont.e2.build

        def changed(name, repetition, *args):
            arguments, items, assertions, request = original(name, repetition, *args)
            if (repetition, name) == (3, '13_exclusion_de_mas'):
                request = dict(request, input=request['input'][:-1] + [{'role': 'user', 'content': 'otra petición'}])
            return arguments, items, assertions, request
        with base.fixed_schema(), contextlib.redirect_stdout(io.StringIO()), patch.object(cont.e2, 'build', changed), \
                self.assertRaisesRegex(SystemExit, 'r3 13_exclusion_de_mas: la petición no coincide con congelado_2'):
            cont.checks()

    def test_refuses_without_authorization_or_with_existing_output(self):
        for args in (['preparar', 'x'], ['ejecutar', 'x', 'y'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'continuar_e2.py'), *args],
                                  capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)
        with self.assertRaisesRegex(SystemExit, 'ya tiene contenido'):
            cont.preparar(self.prepared)


if __name__ == '__main__':
    unittest.main(verbosity=2)
