"""Pruebas del experimento de modelo (gpt-6.1-sol) SIN red ni LLM. No prueban al modelo real.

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

from verificar_reconstruccion_0d0961024c71 import SCHEMA_SNAPSHOT  # noqa: E402

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cs = load('comprobar_sol', HERE / 'comprobar_sol.py')
arm_b_tests = load('prueba_brazo_b', HERE.parent / 'brazo_b' / 'prueba_brazo_b_offline.py')
cr = cs.cr
RULES = cs.evaluador.load_rules()
TOKENS = (19000, 13000, 12000, 8000)  # entrada, de ella en caché, salida, razonamiento


class SolClient(arm_b_tests.FakeClient):
    """El cliente simulado del brazo B con disponibilidad del modelo y uso con caché."""

    def __init__(self, *args, available=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.retrieved = []

        def retrieve(model):
            self.retrieved.append(model)
            if not available:
                raise RuntimeError('modelo no encontrado (simulado)')
            return SimpleNamespace(id=model, owned_by='simulado', created=0)
        self.models = SimpleNamespace(retrieve=retrieve)

    def parse(self, **kwargs):
        response = super().parse(**kwargs)
        response.usage = SimpleNamespace(input_tokens=TOKENS[0], output_tokens=TOKENS[2],
                                         input_tokens_details=SimpleNamespace(cached_tokens=TOKENS[1]),
                                         output_tokens_details=SimpleNamespace(reasoning_tokens=TOKENS[3]))
        return response


CALL_USD = ((TOKENS[0] - TOKENS[1]) * 5.00 + TOKENS[1] * 0.10 + TOKENS[2] * 10.00) / 1e6


class SolModelExperimentTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        arm_b = Path(cls.tmp.name) / 'brazo_b_congelado'
        index_b, _ = cr.congelar(arm_b, schema=SCHEMA_SNAPSHOT)
        cls.frozen = Path(cls.tmp.name) / 'sol_congelado'
        cls.index = cs.congelar(cls.frozen, schema=SCHEMA_SNAPSHOT, arm_b_frozen=arm_b)
        cls.approval = Path(cls.tmp.name) / 'aprobacion.json'
        cls.approval.write_text(json.dumps({'rules_sha256': index_b['rules_sha256'],
                                            'criteria_sha256': index_b['criteria_sha256']}), encoding='utf-8')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_arm(self, client, frozen=None, approval=None, **limits):
        out = Path(tempfile.mkdtemp(dir=self.tmp.name)) / 'salida'
        summary = cs.ejecutar(out, frozen_dir=frozen or self.frozen, client=client, schema=SCHEMA_SNAPSHOT,
                              approval_path=approval or self.approval, **limits)
        calls = ([json.loads(line) for line in (out / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
                 if (out / 'llamadas.jsonl').exists() else [])
        runs = {(r['repetition'], r['sql']): r for r in
                (json.loads(p.read_text(encoding='utf-8')) for p in out.glob('rep*_*.json'))}
        return summary, calls, runs, out

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], ['ejecutar', '--autorizad', 'x'], []):
            run = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'comprobar_sol.py'), *args],
                                 capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn('Sin autorización no se llama al LLM', run.stderr)

    def test_limits_prices_and_worst_case(self):
        self.assertEqual((cs.MODEL, cs.EFFORT, cs.MAX_CALLS, cs.MAX_OUTPUT_TOKENS, cs.TIMEOUT_S, cs.BUDGET_USD),
                         ('gpt-6.1-sol', 'medium', 15, 32_000, 300, 4.50))
        self.assertEqual(cs.PRICE, {'input': 2.00, 'cached_input': 0.10, 'cache_write_30m': 2.50,
                                    'cache_write_12h': 5.00, 'output': 10.00})
        self.assertEqual(cs.UNCACHED_INPUT_RATE, 5.00)
        request = cs.sol_request(cr._sql('1_correcta'), RULES, SCHEMA_SNAPSHOT, cr._context())
        worst = cs.worst_call_usd(request, 'https://api.openai.com/v1/')
        self.assertLess(worst, 0.52)
        self.assertAlmostEqual(cs.worst_call_usd(request, 'https://eu.api.openai.com/v1/'), worst * 1.1, places=6)
        with patch.object(cr, 'input_token_bound', return_value=272_000), self.assertRaises(SystemExit):
            cs.worst_call_usd(request, 'https://api.openai.com/v1/')

    def test_only_the_model_differs_from_arm_b(self):
        committed_b = {json.loads(line)['sql']: json.loads(line) for line in
                       (cs.ARM_B_FROZEN / 'peticiones.jsonl').read_text(encoding='utf-8').splitlines()}
        committed = json.loads((cs.FROZEN_DIR / 'indice.json').read_text(encoding='utf-8'))
        self.assertEqual(committed['model'], 'gpt-6.1-sol')
        self.assertTrue(all(item['model'] == 'gpt-6.1-sol' for item in committed['requests'] + self.index['requests']))
        for item in committed['requests']:
            arm_b = committed_b[item['sql']]
            self.assertEqual(item['arm_b_sha256'], arm_b['sha256'])
            self.assertEqual(item['fixed_sha256'], cs.fixed_sha(arm_b['request']))
            self.assertEqual(arm_b['request']['model'], 'gpt-5.4-mini')
        approval_b = json.loads((cs.APPROVAL).read_text(encoding='utf-8'))
        self.assertEqual((committed['rules_sha256'], committed['criteria_sha256']),
                         (approval_b['rules_sha256'], approval_b['criteria_sha256']))
        for path in Path('backend').rglob('*.py'):
            self.assertNotIn('gpt-6.1-sol', path.read_text(encoding='utf-8', errors='replace'), path)

    def test_unavailable_model_makes_no_paid_call(self):
        client = SolClient(available=False)
        summary, calls, runs, out = self.run_arm(client)
        self.assertEqual((summary['calls'], len(client.sent), calls), (0, 0, []))
        self.assertIn('modelo no disponible', summary['stopped'])
        self.assertIn('error', json.loads((out / 'VERSION_CODIGO.json').read_text(encoding='utf-8'))['availability'])

    def test_a_passing_run_uses_the_model_as_the_only_variable(self):
        client = SolClient()
        summary, calls, runs, out = self.run_arm(client)
        self.assertEqual(client.retrieved, ['gpt-6.1-sol'])
        self.assertEqual(summary['calls'], 15)
        self.assertTrue(summary['arm_passes'])
        self.assertAlmostEqual(summary['cost_usd'], 15 * CALL_USD, places=6)
        for kwargs in client.sent:
            self.assertEqual((kwargs['model'], kwargs['reasoning'], kwargs['max_output_tokens']),
                             ('gpt-6.1-sol', {'effort': 'medium'}, 32_000))
        reference = cr.build_request(cr._sql('1_correcta'), RULES, SCHEMA_SNAPSHOT, cr._context())
        self.assertEqual(client.sent[0]['input'], reference['input'])
        self.assertTrue(all(c['max_retries'] == 0 and c['effort_echo_ok'] for c in calls))

    def test_the_stopping_rules_of_arm_b_apply(self):
        def accepts_sql2(name, repetition, sql):
            return arm_b_tests.truthful(sql, [] if name == '2_regla_temporal' else arm_b_tests.DEFECTS.get(name, ()))
        summary, *_ = self.run_arm(SolClient(accepts_sql2))
        self.assertEqual(summary['calls'], 2)
        self.assertIn('aceptación de un SQL con defecto', summary['stopped'])

        def false_r19(name, repetition, sql):
            return arm_b_tests.truthful(sql, ['R19'] if name == '1_correcta' else arm_b_tests.DEFECTS.get(name, ()))
        summary, calls, runs, _ = self.run_arm(SolClient(false_r19))
        self.assertEqual(summary['calls'], 5)
        self.assertEqual(summary['stopped'], 'alguna ejecución de la ronda 1 no pasa')
        self.assertEqual(len(runs), 15)

    def test_budget_call_limit_changed_request_and_approval(self):
        request = cs.sol_request(cr._sql('1_correcta'), RULES, SCHEMA_SNAPSHOT, cr._context())
        worst = cs.worst_call_usd(request, 'https://api.openai.com/v1/')
        summary, *_ = self.run_arm(SolClient(), budget_usd=worst + CALL_USD + 0.001)
        self.assertEqual(summary['calls'], 2)
        summary, *_ = self.run_arm(SolClient(), max_calls=3)
        self.assertEqual(summary['calls'], 3)
        frozen = Path(tempfile.mkdtemp(dir=self.tmp.name))
        shutil.copytree(self.frozen, frozen, dirs_exist_ok=True)
        index = json.loads((frozen / 'indice.json').read_text(encoding='utf-8'))
        index['requests'][1]['fixed_sha256'] = '0' * 64
        (frozen / 'indice.json').write_text(json.dumps(index), encoding='utf-8')
        client = SolClient()
        summary, calls, runs, _ = self.run_arm(client, frozen=frozen)
        self.assertNotIn('2_regla_temporal', {c['sql'] for c in calls})
        stale = Path(self.tmp.name) / 'aprobacion_vieja.json'
        stale.write_text(json.dumps({'rules_sha256': '0' * 64, 'criteria_sha256': '0' * 64}), encoding='utf-8')
        client = SolClient()
        with self.assertRaises(SystemExit):
            self.run_arm(client, approval=stale)
        with self.assertRaises(SystemExit):
            self.run_arm(SolClient(max_retries=2))
        self.assertEqual(client.sent, [])

    def test_a_failed_call_is_charged_at_its_worst_case(self):
        client = SolClient(fail=lambda name, repetition: (name, repetition) == ('3_zona_horaria', 1))
        summary, calls, runs, _ = self.run_arm(client)
        failed = [c for c in calls if 'error' in c]
        self.assertEqual(len(failed), 1)
        self.assertTrue(failed[0]['cost_basis'].startswith('peor caso'))
        self.assertTrue(runs[(1, '3_zona_horaria')]['evaluation']['no_review'])

    def test_the_complete_api_response_is_kept_without_keys(self):
        class Dumpable(SimpleNamespace):
            def model_dump(self, mode='json'):
                return {'id': 'resp_simulado', 'output': [{'content': [{'text': '{"rules": {}}'}]}],
                        'nota': 'clave sk-ABCDEFGHIJKLMNOP1234 filtrada'}

        class DumpClient(SolClient):
            def parse(self, **kwargs):
                return Dumpable(**vars(super().parse(**kwargs)))
        summary, calls, runs, _ = self.run_arm(DumpClient(), max_calls=1)
        raw = calls[0]['raw_response']
        self.assertEqual(raw['id'], 'resp_simulado')
        self.assertNotIn('sk-ABCDEFGHIJKLMNOP1234', json.dumps(raw))
        self.assertIn('[REDACTADO]', raw['nota'])
        self.assertIsNotNone(calls[0]['output_parsed'])

    def test_arm_b_harness_is_unchanged_since_its_run(self):
        version = json.loads((cs.ARM_B / 'ejecucion_1' / 'VERSION_CODIGO.json').read_text(encoding='utf-8'))
        for name in ('comprobar_reglas.py', 'evaluador.py', 'construir_reglas.py'):
            key = f'docs/revisiones/ETIQUETAS_SALIDA/revision_17/brazo_b/{name}'
            self.assertEqual(version['code'][key], cr.lf_sha256(cs.ARM_B / name), name)


class SolFrozenStateTests(unittest.TestCase):

    def test_committed_frozen_index_matches_the_current_code(self):
        index = json.loads((cs.FROZEN_DIR / 'indice.json').read_text(encoding='utf-8'))
        self.assertEqual(len(index['requests']), 5)
        current = cs.code_version()
        self.assertEqual({k for k in index['code'] if index['code'][k] != current.get(k)}, set())


if __name__ == '__main__':
    unittest.main(verbosity=2)
