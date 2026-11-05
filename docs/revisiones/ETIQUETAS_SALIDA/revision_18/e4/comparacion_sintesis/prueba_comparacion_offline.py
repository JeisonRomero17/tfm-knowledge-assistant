"""Pruebas de la comparación de síntesis SIN red ni LLM: peticiones reconstruidas idénticas a las grabadas, brazos que
solo difieren en modelo y razonamiento, evaluador sobre las dos respuestas grabadas y sobre una correcta, plan y
presupuesto, ejecución con un proveedor simulado detrás de la guarda real, y autorización.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import copy
import importlib.util
import json
import os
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
spec = importlib.util.spec_from_file_location('comparar_sintesis', HERE / 'comparar_sintesis.py')
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)
INS, OUTS, STEPS = cs.recorded()
FIRST, SECOND = OUTS[0]['output_parsed'], OUTS[1]['output_parsed']


def good_correction():
    """La corrección grabada más la declaración válida de «5» que perdió: lo que exige la conservación."""
    data = copy.deepcopy(SECOND)
    five = next(c for c in FIRST['value_claims'] if c['text'] == '5')
    data['value_claims'] = [five] + data['value_claims']
    return data


class ComparisonRequestTests(unittest.TestCase):

    def test_requests_are_the_recorded_ones_and_arms_differ_only_in_model(self):
        built = cs.requests()  # falla si no son idénticas a las grabadas
        self.assertEqual(set(built), {'inicial', 'correccion'})
        for name, kwargs in built.items():
            mini, sol = cs.arm_kwargs(kwargs, 'mini'), cs.arm_kwargs(kwargs, 'sol')
            self.assertEqual({k for k in set(mini) | set(sol) if mini.get(k) != sol.get(k)}, {'model', 'reasoning'})
            self.assertEqual((mini['model'], mini.get('reasoning')), ('gpt-5.4-mini', None))
            self.assertEqual((sol['model'], sol['reasoning']), ('gpt-6.1-sol', {'effort': 'medium'}))
            self.assertEqual(mini['instructions'], kwargs['instructions'])
            self.assertEqual(mini['text_format'].__name__, 'SynthesisGeneration')
        self.assertIn('CORRECCIÓN DE REFERENCIAS', built['correccion']['input'])
        self.assertIn('available_columns', built['correccion']['input'])

    def test_freeze_plan_is_alternating_and_bounded(self):
        out = Path(tempfile.mkdtemp()) / 'congelado'
        index = cs.congelar(out)
        self.assertEqual(len(index['plan']), 12)
        self.assertEqual([p['arm'] for p in index['plan'][:4]], ['mini', 'sol', 'mini', 'sol'])
        self.assertEqual({(p['arm'], p['request']) for p in index['plan']},
                         {(a, r) for a in cs.ARMS for r in cs.REQUESTS})
        self.assertLessEqual(max(p['worst_case_usd'] for p in index['plan']), cs.BUDGET_USD)


class ComparisonEvaluationTests(unittest.TestCase):

    def test_recorded_initial_attempt_is_rejected_for_its_references(self):
        result = cs.evaluate(FIRST, 'inicial', STEPS)
        self.assertFalse(result['aceptada_por_produccion'])
        self.assertFalse(result['referencias_validas'])
        self.assertTrue(result['respuesta_correcta'])  # el cuerpo era correcto
        self.assertEqual(result['cobertura_filas'], '5/5')
        self.assertEqual(result['category'], 'incorrecta')

    def test_recorded_correction_loses_the_valid_claim(self):
        result = cs.evaluate(SECOND, 'correccion', STEPS, FIRST)
        self.assertFalse(result['aceptada_por_produccion'])
        self.assertEqual(result['conservacion']['validas_previas_presentes'], ['5'])
        self.assertEqual(result['conservacion']['conservadas'], [])
        self.assertFalse(result['conservacion']['ok'])
        self.assertEqual(result['category'], 'incorrecta')

    def test_a_correct_correction_passes_every_criterion(self):
        result = cs.evaluate(good_correction(), 'correccion', STEPS, FIRST)
        self.assertTrue(result['aceptada_por_produccion'], result['defectos'])
        self.assertTrue(result['respuesta_correcta'])
        self.assertTrue(result['referencias_validas'])
        self.assertTrue(result['conservacion']['ok'])
        self.assertEqual(result['conservacion']['identicas'], ['5'])
        self.assertEqual(result['category'], 'correcta')

    def test_wrong_bodies_are_detected(self):
        missing_row = copy.deepcopy(good_correction())
        missing_row['answer'] = missing_row['answer'].replace('- INV-1007 — PROCESSED', '')
        self.assertFalse(cs.evaluate(missing_row, 'correccion', STEPS, FIRST)['respuesta_correcta'])
        foreign = copy.deepcopy(good_correction())
        foreign['answer'] += '\n- INV-9999 — PROCESSED'
        result = cs.evaluate(foreign, 'correccion', STEPS, FIRST)
        self.assertEqual(result['identificadores_ajenos'], ['INV-9999'])
        self.assertEqual(result['category'], 'incorrecta')


class ComparisonRunTests(unittest.TestCase):

    def test_run_through_the_real_guard_with_a_simulated_provider(self):
        from openai import OpenAI
        from openai.resources.responses import Responses
        frozen = Path(tempfile.mkdtemp()) / 'congelado'
        cs.congelar(frozen)
        sent = []

        def fake(client_self, **kwargs):
            sent.append(kwargs)
            data = FIRST if 'CORRECCIÓN DE REFERENCIAS' not in kwargs['input'] else good_correction()
            usage = SimpleNamespace(input_tokens=6000, output_tokens=600,
                                    input_tokens_details=SimpleNamespace(cached_tokens=0),
                                    output_tokens_details=SimpleNamespace(reasoning_tokens=0))
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data), usage=usage,
                                   model=kwargs['model'], status='completed', incomplete_details=None)
        out = Path(tempfile.mkdtemp()) / 's'
        with patch.object(Responses, 'parse', fake):
            summary = cs.ejecutar(out, frozen, client=OpenAI(api_key='sk-prueba', max_retries=0))
        self.assertEqual(summary['calls'], 12)
        self.assertTrue(summary['complete'])
        self.assertEqual({k['model'] for k in sent}, {'gpt-5.4-mini', 'gpt-6.1-sol'})
        self.assertTrue(all(k.get('max_output_tokens') == 32_000 for k in sent if k['model'] == 'gpt-6.1-sol'))
        self.assertTrue(all('max_output_tokens' not in k for k in sent if k['model'] == 'gpt-5.4-mini'))
        self.assertEqual(summary['by_arm_and_request']['sol']['correccion'], {'correcta': 3})
        self.assertEqual(summary['by_arm_and_request']['mini']['inicial'], {'incorrecta': 3})
        with self.assertRaisesRegex(SystemExit, 'una sola ejecución'):
            cs.ejecutar(out, frozen)

    def test_refuses_without_authorization_or_with_changed_inputs(self):
        for args in (['ejecutar', 'x', 'y'], ['ejecutar', '--autorizado', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'comparar_sintesis.py'), *args],
                                  capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)
        frozen = Path(tempfile.mkdtemp()) / 'congelado'
        cs.congelar(frozen)
        original = cs.code_version
        try:
            cs.code_version = lambda: dict(original(), **{'backend/app/x.py': '0'})
            with self.assertRaisesRegex(SystemExit, 'cambiaron'):
                cs.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen)
        finally:
            cs.code_version = original


if __name__ == '__main__':
    unittest.main(verbosity=2)
