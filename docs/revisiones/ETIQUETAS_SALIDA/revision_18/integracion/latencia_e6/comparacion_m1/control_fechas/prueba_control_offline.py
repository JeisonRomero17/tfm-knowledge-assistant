"""Pruebas SIN red, LLM ni base de comprobar_control.py (preparación guardada y proveedor simulado).

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')
HERE = Path(__file__).resolve().parent
PREP = HERE / 'preparacion'
_spec = importlib.util.spec_from_file_location('comprobar_control', HERE / 'comprobar_control.py')
cc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cc)
REPLIES = {'status': 'implemented'}


def provider(client_self, **kwargs):
    usage = SimpleNamespace(input_tokens=10000, output_tokens=5500, input_tokens_details=SimpleNamespace(cached_tokens=0),
                            output_tokens_details=SimpleNamespace(reasoning_tokens=100))
    review = {'rules': {'R1': {'status': 'implemented', 'sql_lines': [], 'reason': ''},
                        'R22': {'status': REPLIES['status'], 'sql_lines': [], 'reason': 'x'}}}
    return SimpleNamespace(output_parsed=SimpleNamespace(model_dump=lambda mode=None: review), usage=usage,
                           model=kwargs['model'], status='completed', incomplete_details=None)


def decide(review, items, assertions, sql, keys, fragments):
    status = review['rules']['R22']['status']
    return (['R22 no implementada'], []) if status == 'not_implemented' else ([], ['indeterminada'] if status == 'undetermined' else [])


class ControlFechasTests(unittest.TestCase):

    def run_fake(self, status='not_implemented', budget=None):
        import backend.app.services.documentary_rule_check_service as dcs
        from openai import OpenAI
        from openai.resources.responses import Responses
        REPLIES['status'] = status
        out = Path(tempfile.mkdtemp()) / 's'
        limits = dict(cc.LIMITS, **({'budget_usd': budget} if budget is not None else {}))
        index = json.loads((PREP / 'indice.json').read_text(encoding='utf-8'))
        prep = PREP
        if budget is not None:
            prep = Path(tempfile.mkdtemp()) / 'p'
            shutil.copytree(PREP, prep)
            (prep / 'indice.json').write_text(json.dumps({**index, 'limits': limits}), encoding='utf-8')
        with patch.object(cc, 'LIMITS', limits), patch.object(dcs, 'decide', decide), patch.object(Responses, 'parse', provider), \
                patch('builtins.print'):
            return cc.ejecutar(out, prep, client_factory=lambda: OpenAI(api_key='sk-prueba', max_retries=0))

    def test_control_is_h1_minus_one_non_redundant_guard_with_verified_propagation(self):
        base = (cc.COMPARACION / 'candidatos' / 'H1_candidato_1.sql').read_text(encoding='utf-8')
        self.assertEqual(base.replace(cc.GUARD, ''), cc.SQL_FILE.read_text(encoding='utf-8'))
        selection = json.loads((HERE / 'seleccion_guarda.json').read_text(encoding='utf-8'))['variantes']
        self.assertEqual(selection['H1_exacto']['rejilla_diferencias'], 0)
        self.assertGreater(selection['cerrado_cierre_no_futuro']['rejilla_diferencias'], 0)
        for name in ('abierto_created_not_null', 'abierto_created_no_futuro', 'cerrado_created_not_null',
                     'cerrado_closed_not_null', 'cerrado_cierre_no_anterior', 'cerrado_created_no_futuro'):
            self.assertEqual(selection[name]['rejilla_diferencias'], 0, name)  # redundantes: no sirven de control
        index = json.loads((PREP / 'indice.json').read_text(encoding='utf-8'))
        self.assertEqual(index['null_propagation']['status'], 'verified')
        self.assertFalse(index['contraste_v6']['exacto'])

    def test_expected_rule_is_fixed_and_request_is_reproducible(self):
        items, _, request, _ = cc.build_control()
        index = json.loads((PREP / 'indice.json').read_text(encoding='utf-8'))
        self.assertEqual(cc.digest(request), index['sha256'])
        self.assertEqual(next(i for i in items if i['id'] == 'R22')['rule']['text'], cc.EXPECTED['texto_regla'])
        self.assertEqual(cc.LIMITS, {'budget_usd': 1.00, 'max_calls': 3})

    def test_three_repetitions_with_correct_detection(self):
        summary = self.run_fake()
        self.assertEqual(summary['calls'], 3)
        self.assertEqual(summary['clases'], {'deteccion_correcta': 3})
        self.assertTrue(summary['completa'])

    def test_false_acceptance_stops_at_once(self):
        summary = self.run_fake(status='implemented')
        self.assertEqual(summary['calls'], 1)
        self.assertEqual(summary['clases'], {'aceptacion_falsa': 1})
        self.assertIn('aceptación falsa', summary['stopped'])
        self.assertFalse(summary['completa'])

    def test_uncertainty_is_reported_and_does_not_stop(self):
        summary = self.run_fake(status='undetermined')
        self.assertEqual(summary['clases'], {'incertidumbre': 3})
        self.assertIsNone(summary['stopped'])

    def test_budget_stops_and_reports_incomplete(self):
        summary = self.run_fake(budget=0.20)
        self.assertLess(summary['calls'], 3)
        self.assertLessEqual(summary['cost_usd'], 0.20)
        self.assertFalse(summary['completa'])

    def test_refuses_if_code_changed_or_without_authorization(self):
        prep = Path(tempfile.mkdtemp()) / 'p'
        shutil.copytree(PREP, prep)
        index = json.loads((prep / 'indice.json').read_text(encoding='utf-8'))
        index['code'][cc.cr.CODE[0]] = '0' * 64
        (prep / 'indice.json').write_text(json.dumps(index), encoding='utf-8')
        with self.assertRaises(SystemExit):
            cc.ejecutar(Path(tempfile.mkdtemp()) / 's', prep, client_factory=lambda: None)
        for args in (['ejecutar', 'x', 'y'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'comprobar_control.py'), *args],
                                  capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
