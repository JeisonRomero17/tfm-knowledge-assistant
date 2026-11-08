"""Pruebas SIN red, LLM ni base de medir_e6_r7.py y analizar_medicion.py.

- 3 ejecuciones de E6 en conversaciones nuevas, cada una solo si la anterior pasa; límites; referencia r7; un límite
  del registrador detiene el resto.
- El analizador reproduce sobre la grabación real de H1 las cifras ya medidas (186,4 s; 2.º intento +73,6 s y +0,1646 USD).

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
from unittest.mock import patch

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')
HERE = Path(__file__).resolve().parent
INTEGRACION = HERE.parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


me = load('medir_e6_r7', HERE / 'medir_e6_r7.py')
an = load('analizar_medicion', HERE / 'analizar_medicion.py')
vh = me.vh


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


class FakeState:
    def __init__(self):
        self.turns = {}

    def __call__(self, conversation_id=None):
        return {'tables': True, 'rules': copy.deepcopy(vh.EXPECTED_RULES), 'conversation_turns': self.turns.get(conversation_id, 0),
                'conversation_turns_total': sum(self.turns.values())}


def atlas():
    frozen = json.loads(vh.FROZEN_V1V2B.read_text(encoding='utf-8'))['references']
    return {cid: copy.deepcopy(frozen[cid]) for cid in ('C5a_seguimiento_listado', 'C5b_seguimiento_total')}


class FakePost:
    def __init__(self, state, fail=(), refuse_at=None):
        self.state, self.fail, self.refuse_at, self.payloads = state, set(fail), refuse_at, []

    def __call__(self, payload):
        server = FakeServer.instances[-1]
        self.payloads.append(payload)
        index = len(self.payloads)
        conversation = f'conv-{index}'
        records = server.files.setdefault('llamadas.jsonl', [])
        if self.refuse_at == index:
            records.append({'attempt': len(records) + 1, 'sent': False, 'refused': 'presupuesto'})
            server.log += '[REGISTRADOR LIMITE] presupuesto\n'
        else:
            records.append({'attempt': len(records) + 1, 'sent': True, 'model': 'gpt-5.4-mini', 'format': 'QueryPlan',
                            'cost_usd': 0.01, 'cumulative_cost_usd': 0.01 * index})
        result = {'status': 'failed' if index in self.fail else 'success', 'answer': f'r{index}', 'conversation_id': conversation}
        server.files.setdefault('resultados.jsonl', []).append({'conversation_id': conversation, 'result': result})
        self.state.turns[conversation] = 1
        return 200, {**result, 'error': None}


def fake_evaluate(turn, result, references, calls, before, after, out):
    return {'estado_success': (result['response'] or {}).get('status') == 'success'}


class MedicionE6R7Tests(unittest.TestCase):

    def run_m(self, **post_args):
        FakeServer.instances = []
        state = FakeState()
        post = FakePost(state, **post_args)
        with patch.object(vh, 'evaluate', fake_evaluate), patch('builtins.print'):
            summary = vh.ejecutar(Path(tempfile.mkdtemp()) / 's', state=state, references=atlas, start=FakeServer, post=post,
                                  free=lambda: True, code_problems=lambda models: [])
        return summary, post

    def test_plan_limits_and_reference(self):
        self.assertEqual([t['id'] for t in vh.TURNS], ['E6_r1', 'E6_r2', 'E6_r3'])
        self.assertTrue(all(t['kind'] == 'e6' and t['question'] == vh.e3.QUESTION_E6 for t in vh.TURNS))
        self.assertEqual(vh.LIMITS, {'budget_usd': 3.50, 'max_attempts': 60})
        self.assertEqual(vh.codigo.REFERENCE.parent.name, 'referencia_r11')
        with patch.dict(os.environ, vh.servidor.MODELS):
            self.assertEqual(vh.codigo.problems(vh.servidor.MODELS), [])

    def test_three_new_conversations_on_one_server(self):
        summary, post = self.run_m()
        self.assertEqual([p.get('conversation_id') for p in post.payloads], [None, None, None])
        self.assertTrue(summary['passes'])
        self.assertEqual(len(FakeServer.instances), 1)
        self.assertTrue(FakeServer.instances[0].stopped)

    def test_a_failed_run_stops_the_following_ones(self):
        summary, post = self.run_m(fail={1})
        self.assertEqual(len(post.payloads), 1)
        self.assertIn('E6_r1 no pasa', summary['turns']['E6_r2']['skipped'])
        self.assertIn('E6_r2 no pasa', summary['turns']['E6_r3']['skipped'])

    def test_a_recorder_limit_stops_the_following_ones(self):
        summary, post = self.run_m(refuse_at=2)
        self.assertEqual(len(post.payloads), 2)
        self.assertIn('skipped', summary['turns']['E6_r3'])

    def test_analyzer_reproduces_recorded_h1(self):
        h1 = an.analyze_turn(INTEGRACION / 'validacion_http' / 'salida', 'H1_e6')
        self.assertEqual(h1['total_s'], 186.4)
        self.assertEqual(h1['llm_s'], 177.3)
        self.assertEqual(h1['intentos_http'], 14)
        self.assertTrue(h1['segundo_intento'])
        self.assertEqual(h1['segundo_intento_s'], 73.6)
        self.assertAlmostEqual(h1['segundo_intento_usd'], 0.1646, 3)
        self.assertEqual(h1['usd_reserva'], 0)
        self.assertEqual(h1['extraccion_reglas'], 0)
        self.assertTrue(h1['m1_evaluable'])
        self.assertEqual(h1['comprobaciones'][0]['forma'], 'CASE … > INTERVAL')
        self.assertEqual(h1['comprobaciones'][0]['null_propagation'], ['unknown'])
        self.assertEqual((h1['comprobaciones'][0]['review_errors'], h1['comprobaciones'][1]['review_errors']), (7, 0))

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'medir_e6_r7.py'), *args],
                                  capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
