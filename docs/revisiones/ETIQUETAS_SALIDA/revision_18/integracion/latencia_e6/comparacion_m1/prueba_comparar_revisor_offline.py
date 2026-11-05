"""Pruebas SIN red, LLM ni base de comparar_revisor.py (usa la preparación guardada y un proveedor simulado).

- La petición «antes» reconstruida con las reglas guardadas es la grabada y coincide con la huella de la preparación;
  «después» solo cambia verified_facts.filter_contexts (null_propagation verificada).
- Orden intercalado de brazos, 12 llamadas, tope efectivo de la guarda y decisión de producción por respuesta.
- El arnés se niega si el código cambió desde la preparación o sin autorización.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import hashlib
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
PREP = HERE / 'preparacion_v2'  # la preparación v1 (sin control) queda como registro
spec = importlib.util.spec_from_file_location('comparar_revisor', HERE / 'comparar_revisor.py')
cr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cr)


def saved_rules(name):
    return json.loads((PREP / f'{name}_reglas.json').read_text(encoding='utf-8'))


def provider(client_self, **kwargs):
    usage = SimpleNamespace(input_tokens=10000, output_tokens=5000, input_tokens_details=SimpleNamespace(cached_tokens=0),
                            output_tokens_details=SimpleNamespace(reasoning_tokens=100))
    rules = {'R1': {'status': 'implemented', 'sql_lines': [], 'reason': ''}}
    if MODE['ctrl_detected'] and 'RESOLVED' in kwargs['input'][-1]['content']:
        rules['R24'] = {'status': 'not_implemented', 'sql_lines': [], 'reason': 'RESOLVED contado como cerrado'}
    review = {'rules': rules}
    return SimpleNamespace(output_parsed=SimpleNamespace(model_dump=lambda mode=None: review), usage=usage,
                           model=kwargs['model'], status='completed', incomplete_details=None)


MODE = {'ctrl_detected': True}


def fake_decide(review, items, assertions, sql, keys, fragments):
    # «después» concluyente y «antes» no, para comprobar la agregación por brazo; el control se rechaza por R24
    # si MODE['ctrl_detected'] (si no, «después» lo acepta: aceptación falsa).
    if MODE['ctrl_detected'] and 'RESOLVED' in sql:
        return ['R24 no implementada'], []
    after = 'residual_excluded' in sql_of_last['facts']
    return [], ([] if after else ['indeterminada'])


sql_of_last = {'facts': ''}


class ComparacionRevisorTests(unittest.TestCase):

    def test_control_is_h1_with_one_changed_when_and_r6_facts_before(self):
        built, recorded, payload, _ = cr.arms('CTRL', saved_rules('CTRL'))
        h1 = json.loads(recorded['base']['input'][-1]['content'])
        before = json.loads(built['antes'][2]['input'][-1]['content'])
        self.assertEqual(sorted(k for k in h1 if h1[k] != before[k]),
                         ['sql', 'sql_candidate_id', 'sql_lines', 'verified_facts'])
        changed = [(a, b) for a, b in zip(h1['sql'].splitlines(), before['sql'].splitlines()) if a != b]
        self.assertEqual(changed, [("      WHEN c.status = 'CLOSED'", "      WHEN c.status IN ('CLOSED', 'RESOLVED')")])
        self.assertEqual(before['verified_facts'], cr.facts_r6(before['sql'], before['schema']))
        self.assertEqual(before['verified_facts']['filter_contexts'][0]['null_propagation']['status'], 'unknown')
        after = json.loads(built['despues'][2]['input'][-1]['content'])['verified_facts']
        self.assertEqual(after['filter_contexts'][0]['null_propagation']['status'], 'verified')
        self.assertEqual(cr.EXPECTED['CTRL'], {'exacto': False, 'esperado': 'rechazo', 'regla': 'R24'})

    def test_classification_against_the_fixed_expectation(self):
        e = lambda s, r, rule=None: {'sql_errors': s, 'review_errors': r, 'estado_regla_esperada': rule}
        self.assertEqual(cr.classify('H1', e(0, 0)), 'aceptacion')
        self.assertEqual(cr.classify('H1', e(1, 0)), 'rechazo_falso')
        self.assertEqual(cr.classify('V2', e(0, 7)), 'incertidumbre')
        self.assertEqual(cr.classify('CTRL', e(1, 0, 'not_implemented')), 'deteccion_correcta')
        self.assertEqual(cr.classify('CTRL', e(1, 0, 'implemented')), 'rechazo_otro_motivo')
        self.assertEqual(cr.classify('CTRL', e(0, 3, 'undetermined')), 'incertidumbre')
        self.assertEqual(cr.classify('CTRL', e(0, 0, 'implemented')), 'aceptacion_falsa')

    def test_before_is_the_recorded_request_and_after_only_changes_filter_contexts(self):
        index = json.loads((PREP / 'indice.json').read_text(encoding='utf-8'))
        for name in ('H1', 'V2'):
            with self.subTest(name):
                built, recorded, payload, _ = cr.arms(name, saved_rules(name))
                self.assertEqual(built['antes'][2]['input'], recorded['input'])
                for arm in built:
                    digest = hashlib.sha256(json.dumps(built[arm][2]['input'], ensure_ascii=False).encode()).hexdigest()
                    self.assertEqual(digest, index['candidates'][name]['sha256'][arm])
                before = json.loads(built['antes'][2]['input'][-1]['content'])['verified_facts']['filter_contexts']
                after = json.loads(built['despues'][2]['input'][-1]['content'])['verified_facts']['filter_contexts']
                self.assertEqual(before[0]['null_propagation']['status'], 'unknown')
                self.assertEqual(after[0]['null_propagation']['status'], 'verified')
                self.assertEqual({k: v for k, v in before[0].items() if k != 'null_propagation'},
                                 {k: v for k, v in after[0].items() if k != 'null_propagation'})
                self.assertEqual(len(built['antes'][0]), 35)

    def test_plan_limits_and_interleaved_order(self):
        self.assertEqual(cr.LIMITS, {'budget_usd': 3.50, 'max_calls': 18})
        self.assertEqual(cr.MODEL_ENV, {'DOCUMENTARY_CHECK_MODEL': 'gpt-6.1-sol', 'DOCUMENTARY_CHECK_EFFORT': 'medium'})

    def run_fake(self, budget=None, ctrl_detected=True):
        MODE['ctrl_detected'] = ctrl_detected
        out = Path(tempfile.mkdtemp()) / 's'
        rules = {name: saved_rules(name) for name in ('H1', 'V2', 'CTRL')}
        real_arms = cr.arms

        def arms(name, rule_sets=None):
            return real_arms(name, rules[name])

        def decide(review, items, assertions, sql, keys, fragments):
            return fake_decide(review, items, assertions, sql, keys, fragments)
        import backend.app.services.documentary_rule_check_service as dcs
        from openai.resources.responses import Responses
        original_parse = provider

        def tracking_provider(client_self, **kwargs):
            sql_of_last['facts'] = kwargs['input'][-1]['content']
            return original_parse(client_self, **kwargs)
        limits = dict(cr.LIMITS, **({'budget_usd': budget} if budget is not None else {}))
        with patch.object(cr, 'arms', arms), patch.object(dcs, 'decide', decide), \
                patch.object(Responses, 'parse', tracking_provider), patch.object(cr, 'LIMITS', limits), \
                patch('builtins.print'):
            from openai import OpenAI
            return cr.ejecutar(out, PREP, client_factory=lambda: OpenAI(api_key='sk-prueba', max_retries=0))

    def test_runs_eighteen_interleaved_calls_and_aggregates_by_arm(self):
        summary = self.run_fake()
        self.assertEqual(summary['calls'], 18)
        order = [(r['candidate'], r['arm']) for r in summary['results']][:6]
        self.assertEqual(order, [('H1', 'antes'), ('H1', 'despues'), ('V2', 'antes'), ('V2', 'despues'),
                                 ('CTRL', 'antes'), ('CTRL', 'despues')])
        self.assertEqual(summary['by_arm']['H1/antes']['clases'], {'incertidumbre': 3})
        self.assertEqual(summary['by_arm']['H1/despues']['clases'], {'aceptacion': 3})
        self.assertEqual(summary['by_arm']['CTRL/despues']['clases'], {'deteccion_correcta': 3})
        self.assertEqual(summary['by_arm']['CTRL/antes']['esperado'], 'rechazo')
        self.assertTrue(summary['completa'])
        self.assertIsNone(summary['stopped'])
        self.assertEqual(summary['by_arm']['H1/antes']['concluyente'], 0)
        self.assertEqual(summary['by_arm']['H1/despues']['concluyente'], 3)
        self.assertEqual(summary['by_arm']['V2/despues']['n'], 3)

    def test_a_false_acceptance_of_the_control_stops_the_comparison(self):
        summary = self.run_fake(ctrl_detected=False)
        self.assertEqual(summary['calls'], 6)  # se detiene en la 1.ª respuesta CTRL/después aceptada
        self.assertEqual(summary['results'][-1]['candidate'], 'CTRL')
        self.assertEqual(summary['results'][-1]['clase'], 'aceptacion_falsa')
        self.assertIn('aceptación falsa del control', summary['stopped'])
        self.assertFalse(summary['completa'])

    def test_effective_budget_stops_before_exceeding(self):
        summary = self.run_fake(budget=0.20)
        self.assertIsNotNone(summary['stopped'])
        self.assertFalse(summary['completa'])  # presupuesto insuficiente: resultado incompleto
        self.assertLessEqual(summary['cost_usd'], 0.20)
        self.assertLess(summary['calls'], 12)

    def test_refuses_if_code_changed_since_preparation(self):
        prep = Path(tempfile.mkdtemp()) / 'prep'
        shutil.copytree(PREP, prep)
        index = json.loads((prep / 'indice.json').read_text(encoding='utf-8'))
        index['code'][cr.CODE[0]] = '0' * 64
        (prep / 'indice.json').write_text(json.dumps(index), encoding='utf-8')
        with self.assertRaises(SystemExit):
            cr.ejecutar(Path(tempfile.mkdtemp()) / 's', prep, client_factory=lambda: None)

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x', 'y'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'comparar_revisor.py'), *args],
                                  capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
