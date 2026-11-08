"""Pruebas SIN red, LLM ni base de validar_e3b_r7.py. Usa la respuesta real grabada de E3b y un servidor simulado.

Uso, desde prototype/:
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
_spec = importlib.util.spec_from_file_location('validar_e3b_r7', HERE / 'validar_e3b_r7.py')
ve = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ve)
vh = ve.vh
RECORDED = json.loads((HERE.parent / 'ejecucion/salida/E3b/respuesta.json').read_text(encoding='utf-8'))
CALLS = [json.loads(l) for l in (HERE.parent / 'ejecucion/salida/E3b/llamadas.jsonl').read_text(encoding='utf-8').splitlines()]


def http_ok(response):
    return {**{k: response.get(k) for k in ('status', 'answer')}, 'error': None}


class FakeServer:
    instances = []

    def __init__(self, out):
        self.log, self.files, self.stopped = '', {}, False
        FakeServer.instances.append(self)

    def wait_ready(self):
        return {'pid': 1}

    def log_text(self):
        return self.log

    def lines(self, name):
        return list(self.files.get(name, []))

    def stop(self):
        self.stopped = True


def state(conversation_id=None):
    return {'tables': True, 'rules': copy.deepcopy(vh.EXPECTED_RULES), 'conversation_turns': 0, 'conversation_turns_total': 0}


def atlas():
    frozen = json.loads(vh.FROZEN_V1V2B.read_text(encoding='utf-8'))['references']
    return {cid: copy.deepcopy(frozen[cid]) for cid in ('C5a_seguimiento_listado', 'C5b_seguimiento_total')}


class E3bR7Tests(unittest.TestCase):

    def evaluate(self, response, calls=None, status=200, body=None):
        records = calls if calls is not None else [{'format': c['format']} for c in CALLS]
        result = {'response': response, 'error': None, 'http_status': status, 'http_body': body if body is not None else http_ok(response)}
        return ve.evaluate(vh.TURNS[0], result, {}, SimpleNamespace(records=records), {}, {}, Path(tempfile.mkdtemp()))

    def test_exact_plan(self):
        self.assertEqual(vh.TURNS, [{'id': 'E3b', 'kind': 'e3b', 'question': vh.e3.QUESTION_PLAIN}])
        self.assertEqual(vh.LIMITS, {'budget_usd': 2.00, 'max_attempts': 15})
        self.assertEqual(ve.FROZEN_REFERENCE, [['CLOSED', 2], ['IN_PROGRESS', 4], ['OPEN', 4]])
        self.assertEqual(vh.codigo.REFERENCE.parent.name, 'referencia_r11')

    def test_recorded_reply_passes_all_seven_criteria(self):
        checks = self.evaluate(RECORDED)
        self.assertEqual(sorted(checks), ['estado_success', 'respuesta_empareja_estado_total', 'respuesta_http_publicada',
                                          'resultado_igual_referencia', 'sin_error', 'sin_llamadas_documentales', 'sin_paso_fallido'])
        self.assertTrue(all(checks.values()), checks)

    def test_each_defect_fails_its_criterion(self):
        wrong_rows = copy.deepcopy(RECORDED)
        step = next(s for s in wrong_rows['steps'].values() if s.get('tool') == 'sql_query')
        step['result']['rows'][0]['case_count'] += 1
        self.assertFalse(self.evaluate(wrong_rows)['resultado_igual_referencia'])
        failed_step = copy.deepcopy(RECORDED)
        next(iter(failed_step['steps'].values()))['status'] = 'failed'
        self.assertFalse(self.evaluate(failed_step)['sin_paso_fallido'])
        self.assertFalse(self.evaluate(RECORDED, calls=[{'format': 'DocumentaryRuleReview'}])['sin_llamadas_documentales'])
        no_row = {**RECORDED, 'answer': 'Sin cifras.'}
        self.assertFalse(self.evaluate(no_row)['respuesta_empareja_estado_total'])
        self.assertFalse(self.evaluate(RECORDED, body={**http_ok(RECORDED), 'answer': 'otra'})['respuesta_http_publicada'])
        self.assertFalse(self.evaluate(RECORDED, status=500, body={'detail': 'x'})['respuesta_http_publicada'])

    def test_swapped_totals_are_rejected(self):
        for answer in ('- CLOSED: 4\n- IN_PROGRESS: 2\n- OPEN: 4',
                       '- CLOSED: 4\n- IN_PROGRESS: 4\n- OPEN: 2',
                       'Hay 4 casos CLOSED, 2 IN_PROGRESS y 4 OPEN.',
                       '4 CLOSED, 2 IN_PROGRESS, 4 OPEN, 4 en total',
                       '| Estado | Total |\n|---|---|\n| CLOSED | 4 |\n| IN_PROGRESS | 2 |\n| OPEN | 4 |'):
            with self.subTest(answer=answer):
                # La presencia no los distingue: cada estado y cada total aparecen.
                self.assertTrue(all(s in answer and str(n) in answer for s, n in ve.FROZEN_REFERENCE))
                self.assertFalse(self.evaluate({**RECORDED, 'answer': answer}, body={**http_ok(RECORDED), 'answer': answer})
                                 ['respuesta_empareja_estado_total'])

    def test_pairs_accept_any_format(self):
        for answer in (RECORDED['answer'],
                       'Hay **10** casos de prioridad HIGH en total en Cobalto, distribuidos así por estado:\n- CLOSED: 2\n- IN_PROGRESS: 4\n- OPEN: 4',
                       'Hay 10 casos: CLOSED 2, IN_PROGRESS 4, OPEN 4.',
                       'Hay 2 casos CLOSED, 4 IN_PROGRESS y 4 OPEN.',
                       '| Estado | Total |\n|---|---|\n| OPEN | 4 |\n| CLOSED | 2 |\n| IN_PROGRESS | 4 |',
                       '| Total | Estado |\n|---|---|\n| 2 | CLOSED |\n| 4 | IN_PROGRESS |\n| 4 | OPEN |',
                       'En CLOSED hay dos casos; en IN_PROGRESS hay cuatro; en OPEN hay cuatro.',
                       '- CLOSED (20 %): 2\n- IN_PROGRESS (40 %): 4\n- OPEN (40 %): 4'):
            with self.subTest(answer=answer):
                self.assertTrue(ve.state_total_pairs_match(answer, ve.FROZEN_REFERENCE))

    def test_unprovable_pairs_are_not_accepted(self):
        for answer in ('CLOSED 2 IN_PROGRESS 4 OPEN 4',  # varios estados en una cláusula
                       'CLOSED e IN_PROGRESS tienen 2 y 4, y OPEN 4',
                       'En CLOSED hay dos; en IN_PROGRESS, cuatro; en OPEN, cuatro.',  # la coma separa estado y total
                       '2 CLOSED 4\nIN_PROGRESS: 4\nOPEN: 4',  # empate
                       'CLOSED: 2\nIN_PROGRESS: 4',  # falta un estado
                       'CLOSED: 2\nIN_PROGRESS: 4\nOPEN: 4\nDe ellos, OPEN: 3',  # contradicción
                       '', None):
            with self.subTest(answer=answer):
                self.assertFalse(ve.state_total_pairs_match(answer, ve.FROZEN_REFERENCE))

    def run_h(self, reference=None):
        FakeServer.instances = []
        payloads = []

        def post(payload):
            server = FakeServer.instances[-1]
            payloads.append(payload)
            server.files.setdefault('llamadas.jsonl', []).extend(
                [{'attempt': i + 1, 'sent': True, 'model': c['model'], 'format': c['format'], 'cost_usd': c['cost_usd'],
                  'cumulative_cost_usd': c['cumulative_cost_usd']} for i, c in enumerate(CALLS)])
            result = copy.deepcopy(RECORDED)
            server.files.setdefault('resultados.jsonl', []).append({'conversation_id': 'c1', 'result': result})
            return 200, {**http_ok(result), 'conversation_id': 'c1'}
        with patch('builtins.print'):
            summary = ve.ejecutar(Path(tempfile.mkdtemp()) / 's', reference=reference or (lambda: copy.deepcopy(ve.FROZEN_REFERENCE)),
                                  state=state, references=atlas, start=FakeServer, post=post, free=lambda: True,
                                  code_problems=lambda models: [])
        return summary, payloads

    def test_single_request_without_conversation_id(self):
        summary, payloads = self.run_h()
        self.assertEqual(payloads, [{'question': ve.QUESTION}])
        self.assertTrue(summary['passes'], summary['turns'])
        self.assertTrue(FakeServer.instances[0].stopped)

    def test_changed_reference_stops_before_starting(self):
        FakeServer.instances = []
        with self.assertRaises(SystemExit):
            self.run_h(reference=lambda: [['CLOSED', 3]])
        self.assertEqual(FakeServer.instances, [])

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'validar_e3b_r7.py'), *args],
                                  capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
