"""Pruebas SIN red, LLM ni base del registrador y de validar_http.py.

Registrador, con el SDK real de OpenAI sobre un transporte HTTP en memoria (httpx.MockTransport):
  - las solicitudes son idénticas byte a byte con y sin registrador (método, URL, cabeceras y cuerpo);
  - no añade reintentos: con fallos 500 el número de intentos y sus cabeceras de reintento son los mismos que sin él,
    y max_retries no cambia;
  - no inyecta max_output_tokens; el peor caso usa la salida máxima del modelo;
  - el límite (presupuesto o intentos) se aplica antes de enviar, no se reintenta y no envía nada;
  - un punto de la API no previsto no se envía; el coste sale del `usage`;
  - ask y create_pending_query devuelven exactamente lo mismo; uninstall restaura los originales.
validar_http.py, con servidor y HTTP simulados: paradas previas sin arrancar nada, orden y dependencia de los turnos,
conversación de H3 = la de H2, parada tras un límite, y autorización.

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

import httpx
from pydantic import BaseModel

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')
HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reg = load('registrador', HERE / 'registrador.py')
vh = load('validar_http', HERE / 'validar_http.py')


class Answer(BaseModel):
    value: str


def response_json(model, text='{"value": "ok"}', usage=(1000, 200)):
    return {'id': 'resp_1', 'object': 'response', 'created_at': 0, 'model': model, 'status': 'completed',
            'output': [{'type': 'message', 'id': 'msg_1', 'role': 'assistant', 'status': 'completed',
                        'content': [{'type': 'output_text', 'text': text, 'annotations': []}]}],
            'usage': {'input_tokens': usage[0], 'output_tokens': usage[1], 'total_tokens': sum(usage),
                      'input_tokens_details': {'cached_tokens': 0}, 'output_tokens_details': {'reasoning_tokens': 0}},
            'parallel_tool_calls': True, 'tool_choice': 'auto', 'tools': []}


class Transport:
    """Transporte en memoria: guarda cada petición y responde con la lista de estados dada (el último se repite)."""

    def __init__(self, statuses=(200,), model='gpt-5.4-mini'):
        self.statuses, self.model, self.requests = list(statuses), model, []

    def __call__(self, request):
        self.requests.append({'method': request.method, 'url': str(request.url),
                              'headers': dict(request.headers), 'content': bytes(request.content)})
        status = self.statuses[min(len(self.requests) - 1, len(self.statuses) - 1)]
        if status == 200:
            return httpx.Response(200, json=response_json(self.model))
        return httpx.Response(status, json={'error': {'message': 'fallo simulado', 'type': 'server_error'}})


def client(transport):
    from openai import OpenAI
    return OpenAI(api_key='sk-prueba-offline-sin-red', base_url='https://api.openai.com/v1',
                  http_client=httpx.Client(transport=httpx.MockTransport(transport)))


def call(transport, model='gpt-5.4-mini', **extra):
    kwargs = {'model': model, 'input': [{'role': 'user', 'content': 'hola'}], 'text_format': Answer, **extra}
    if model == 'gpt-6.1-sol':
        kwargs['reasoning'] = {'effort': 'medium'}
    instance = client(transport)
    return instance, instance.responses.parse(**kwargs)


def no_sleep():
    import openai._base_client as base
    return patch.object(base.time, 'sleep', lambda seconds: None)


class Recorded:
    def __init__(self, budget=10.0, attempts=50):
        self.dir = Path(tempfile.mkdtemp()) / 'registro'
        self.recorder = reg.Registrador(self.dir, budget, attempts)

    def __enter__(self):
        return self.recorder.install()

    def __exit__(self, *exc):
        self.recorder.uninstall()

    def lines(self, name):
        path = self.dir / name
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []


def comparable(requests):
    # Las cabeceras se comparan todas, salvo las que el SDK varía entre dos llamadas idénticas sin registrador
    # (las detecta la propia prueba: ver test_requests_are_byte_identical_with_and_without_recorder).
    return [{**r, 'headers': {k: v for k, v in r['headers'].items() if k not in VOLATILE}} for r in requests]


def volatile_headers():
    first, second = Transport(), Transport()
    call(first)
    call(second)
    return {k for k in first.requests[0]['headers'] if first.requests[0]['headers'][k] != second.requests[0]['headers'].get(k)}


VOLATILE = volatile_headers()


class RegistradorTests(unittest.TestCase):

    def test_requests_are_byte_identical_with_and_without_recorder(self):
        self.assertTrue(VOLATILE <= {'x-stainless-read-timeout', 'idempotency-key'}, VOLATILE)
        for model in ('gpt-5.4-mini', 'gpt-6.1-sol'):
            with self.subTest(model):
                plain, recorded = Transport(model=model), Transport(model=model)
                call(plain, model)
                with Recorded():
                    call(recorded, model)
                self.assertEqual(len(plain.requests), 1)
                self.assertEqual(comparable(plain.requests), comparable(recorded.requests))
                body = json.loads(recorded.requests[0]['content'])
                self.assertNotIn('max_output_tokens', body)  # no se inyecta ningún tope

    def test_no_added_retries_and_max_retries_unchanged(self):
        with no_sleep():
            plain = Transport(statuses=(500, 500, 200))
            instance, _ = call(plain)
            with Recorded() as recorder:
                recorded = Transport(statuses=(500, 500, 200))
                instance_r, _ = call(recorded)
        self.assertEqual(len(plain.requests), 3)  # 1 + 2 reintentos del SDK por defecto
        self.assertEqual(comparable(plain.requests), comparable(recorded.requests))
        self.assertEqual([r['headers'].get('x-stainless-retry-count') for r in recorded.requests], ['0', '1', '2'])
        self.assertEqual(instance.max_retries, instance_r.max_retries)
        self.assertEqual(instance_r.max_retries, 2)
        self.assertEqual(recorder.attempts, 3)

    def test_failures_are_not_retried_more_than_without_recorder(self):
        with no_sleep():
            plain = Transport(statuses=(500,))
            with self.assertRaises(Exception):
                call(plain)
            recorded = Transport(statuses=(500,))
            with Recorded():
                with self.assertRaises(Exception):
                    call(recorded)
        self.assertEqual(len(plain.requests), len(recorded.requests))

    def test_budget_refusal_sends_nothing_and_is_not_retried(self):
        from openai import OpenAIError
        transport = Transport()
        context = Recorded(budget=0.01)
        with context, no_sleep():
            with self.assertRaises(reg.LimiteRegistrador) as raised:
                call(transport, 'gpt-6.1-sol')
        self.assertIsInstance(raised.exception, OpenAIError)
        self.assertEqual(transport.requests, [])
        refused = context.lines('llamadas.jsonl')
        self.assertEqual(len(refused), 1)
        self.assertFalse(refused[0]['sent'])
        self.assertIn('presupuesto', refused[0]['refused'])
        self.assertEqual(context.lines('entradas.jsonl'), [])

    def test_attempt_cap_stops_a_retry_before_sending_it(self):
        transport = Transport(statuses=(500,))
        context = Recorded(attempts=1)
        with context, no_sleep():
            with self.assertRaises(reg.LimiteRegistrador):
                call(transport)
        self.assertEqual(len(transport.requests), 1)  # el 2.º intento (reintento del SDK) no sale
        records = context.lines('llamadas.jsonl')
        self.assertEqual([r['sent'] for r in records], [True, False])
        self.assertEqual(records[0]['cost_basis'], 'peor caso')  # un 500 se imputa a su peor caso

    def test_worst_case_uses_model_max_output_and_cost_uses_usage(self):
        transport = Transport(model='gpt-6.1-sol')
        context = Recorded()
        with context:
            call(transport, 'gpt-6.1-sol')
        record = context.lines('llamadas.jsonl')[0]
        body_bytes = len(transport.requests[0]['content'])
        self.assertEqual(record['body_bytes'], body_bytes)
        self.assertAlmostEqual(record['worst_case_usd'], ((body_bytes + 2000) * 5.00 + 128_000 * 10.00) / 1e6, 6)
        self.assertEqual(record['cost_basis'], 'usage')
        self.assertAlmostEqual(record['cost_usd'], (1000 * 5.00 + 200 * 10.00) / 1e6, 6)
        self.assertEqual(record['format'], 'Answer')
        self.assertEqual(record['reasoning'], {'effort': 'medium'})

    def test_unexpected_endpoint_is_not_sent(self):
        transport = Transport()
        with Recorded():
            with self.assertRaises(reg.LimiteRegistrador):
                client(transport).models.list()
        self.assertEqual(transport.requests, [])

    def test_ask_and_pending_return_exactly_the_same_and_uninstall_restores(self):
        import openai._base_client as base
        import backend.app.services.orchestrator_service as om
        originals = (base.SyncAPIClient._send_request, om.OrchestratorService.ask, om.create_pending_query)
        result = {'status': 'success', 'answer': 'x', 'executions': [{'rows': [1]}]}
        with patch.object(om.OrchestratorService, 'ask', lambda self, question, **kw: result), \
                patch.object(om, 'create_pending_query', lambda **kw: 'pq-1'):
            context = Recorded()
            with context:
                instance = om.OrchestratorService.__new__(om.OrchestratorService)
                self.assertIs(instance.ask('¿?', conversation_id='c-1'), result)
                self.assertEqual(om.create_pending_query(plan={}, conversation_id='c-1'), 'pq-1')
            self.assertEqual(context.lines('resultados.jsonl'), [{'conversation_id': 'c-1', 'result': result}])
            self.assertEqual(context.lines('pendientes.jsonl'), [{'keys': ['conversation_id', 'plan']}])
        self.assertEqual((base.SyncAPIClient._send_request, om.OrchestratorService.ask, om.create_pending_query),
                         originals)

    def test_no_secret_or_header_is_logged(self):
        context = Recorded()
        with context:
            call(Transport())
        text = ''.join((context.dir / name).read_text(encoding='utf-8') for name in
                       ('llamadas.jsonl', 'entradas.jsonl', 'respuestas.jsonl'))
        self.assertNotIn('sk-prueba-offline-sin-red', text)
        self.assertNotIn('authorization', text.lower())


# ---------------------------------------------------------------- validar_http.py con servidor y HTTP simulados

MODELS = vh.servidor.MODELS


class FakeServer:
    instances = []

    def __init__(self, out):
        self.out, self.log, self.files, self.stopped = out, '', {}, False
        FakeServer.instances.append(self)

    def wait_ready(self):
        return {'pid': 1, 'models_env': MODELS}

    def log_text(self):
        return self.log

    def lines(self, name):
        return list(self.files.get(name, []))

    def stop(self):
        self.stopped = True


class FakeState:
    def __init__(self, rules=None):
        self.rules, self.turns = copy.deepcopy(rules or vh.EXPECTED_RULES), {}

    def __call__(self, conversation_id=None):
        return {'tables': True, 'rules': copy.deepcopy(self.rules),
                'conversation_turns': self.turns.get(conversation_id, 0),
                'conversation_turns_total': sum(self.turns.values())}


def atlas():
    frozen = json.loads(vh.FROZEN_V1V2B.read_text(encoding='utf-8'))['references']
    return {cid: copy.deepcopy(frozen[cid]) for cid in ('C5a_seguimiento_listado', 'C5b_seguimiento_total')}


class FakePost:
    """Simula el servidor: registra la llamada, el resultado interno y el turno persistido."""

    def __init__(self, state, fail=(), refuse_at=None):
        self.state, self.fail, self.refuse_at, self.payloads = state, set(fail), refuse_at, []

    def __call__(self, payload):
        server = FakeServer.instances[-1]
        self.payloads.append(payload)
        index = len(self.payloads)
        conversation = payload.get('conversation_id') or f'conv-{index}'
        records = server.files.setdefault('llamadas.jsonl', [])
        if self.refuse_at == index:
            records.append({'attempt': len(records) + 1, 'sent': False, 'refused': 'presupuesto'})
            server.log += '[REGISTRADOR LIMITE] presupuesto\n'
        else:
            records.append({'attempt': len(records) + 1, 'sent': True, 'model': 'gpt-5.4-mini',
                            'format': 'QueryPlan', 'cost_usd': 0.01, 'cumulative_cost_usd': 0.01 * index})
        status = 'failed' if index in self.fail else 'success'
        result = {'status': status, 'answer': f'respuesta {index}', 'conversation_id': conversation}
        server.files.setdefault('resultados.jsonl', []).append({'conversation_id': conversation, 'result': result})
        self.state.turns[conversation] = self.state.turns.get(conversation, 0) + 1
        return 200, {**result, 'error': None}


def fake_evaluate(turn, result, references, calls, before, after, out):
    return {'estado_success': (result['response'] or {}).get('status') == 'success',
            'respuesta_http_publicada': vh.published(result['http_status'], result['http_body'], result['response'])}


class ValidarHttpTests(unittest.TestCase):

    def run_v(self, state=None, post=None, **overrides):
        FakeServer.instances = []
        state = state or FakeState()
        post = post or FakePost(state)
        kwargs = {'state': state, 'references': atlas, 'start': FakeServer, 'post': post, 'free': lambda: True,
                  'code_problems': lambda models: [], **overrides}
        out = Path(tempfile.mkdtemp()) / 's'
        with patch.object(vh, 'evaluate', fake_evaluate), patch('builtins.print'):
            return vh.ejecutar(out, **kwargs), post

    def test_three_turns_new_conversations_and_follow_up_in_the_listing_conversation(self):
        summary, post = self.run_v()
        self.assertTrue(summary['passes'], summary)
        self.assertEqual([p.get('conversation_id') for p in post.payloads], [None, None, 'conv-2'])
        self.assertEqual([p['question'] for p in post.payloads],
                         [vh.e3.QUESTION_E6, vh.CASES['C5a_seguimiento_listado']['question'],
                          vh.CASES['C5b_seguimiento_total']['question']])
        self.assertTrue(FakeServer.instances[-1].stopped)

    def test_follow_up_only_if_the_listing_passes(self):
        state = FakeState()
        summary, post = self.run_v(state=state, post=FakePost(state, fail={2}))
        self.assertIn('no pasa', summary['turns']['H3_c5b']['skipped'])
        self.assertEqual(len(post.payloads), 2)

    def test_a_recorder_limit_stops_the_following_turns(self):
        state = FakeState()
        summary, post = self.run_v(state=state, post=FakePost(state, refuse_at=1))
        self.assertEqual(len(post.payloads), 1)
        self.assertIn('límite del registrador', summary['turns']['H2_c5a']['skipped'])

    def test_prechecks_stop_before_starting_the_server(self):
        cases = {
            'código': {'code_problems': lambda models: ['backend distinto de referencia_r5']},
            'puerto': {'free': lambda: False},
            'reglas': {'state': FakeState(rules=vh.EXPECTED_RULES[:3])},
            'atlas': {'references': lambda: {**atlas(), 'C5b_seguimiento_total': {'count': 17}}},
        }
        for name, override in cases.items():
            with self.subTest(name):
                with self.assertRaises(SystemExit):
                    self.run_v(**override)
                self.assertEqual(FakeServer.instances, [])

    def test_published_requires_the_same_answer_over_http(self):
        internal = {'status': 'success', 'answer': 'A'}
        self.assertTrue(vh.published(200, {'status': 'success', 'error': None, 'answer': 'A'}, internal))
        self.assertFalse(vh.published(200, {'status': 'success', 'error': None, 'answer': 'B'}, internal))
        self.assertFalse(vh.published(200, {'status': 'success', 'error': {'type': 'x'}, 'answer': 'A'}, internal))
        self.assertFalse(vh.published(500, {'detail': 'x'}, internal))

    def test_code_and_models_are_the_validated_ones(self):
        with patch.dict(os.environ, MODELS):
            self.assertEqual(vh.codigo.problems(MODELS), [])
        with patch.dict(os.environ, {**MODELS, 'SYNTHESIS_MODEL': 'gpt-5.4-mini'}):
            self.assertTrue(vh.codigo.problems(MODELS))

    def test_refuses_without_authorization(self):
        for script, args in (('validar_http.py', ['ejecutar', 'x']), ('validar_http.py', []),
                             ('servidor_registrado.py', ['x', '1', '1'])):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / script), *args],
                                  capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


cont = load('continuar_h2h3', HERE / 'continuar_h2h3.py')


class ContinuacionH2H3Tests(unittest.TestCase):
    """continuar_h2h3.py: solo H2 y H3, límites autorizados, mismo arnés (registrador, contabilidad y criterios)."""

    def test_only_h2_and_h3_with_the_authorized_limits(self):
        self.assertEqual([t['id'] for t in cont.vh.TURNS], ['H2_c5a', 'H3_c5b'])
        self.assertEqual(cont.vh.LIMITS, {'budget_usd': 3.00, 'max_attempts': 30})
        self.assertEqual(cont.vh.TURNS[1].get('after'), 'H2_c5a')
        same = load('validar_http_original', HERE / 'validar_http.py')
        self.assertEqual(cont.vh.TURNS, [t for t in same.TURNS if t['id'] in ('H2_c5a', 'H3_c5b')])  # solicitudes congeladas
        self.assertEqual(same.LIMITS, {'budget_usd': 3.00, 'max_attempts': 45})  # el arnés original no cambia

    def test_server_receives_the_authorized_limits(self):
        captured = {}

        class Popen:
            def __init__(self, args, **kwargs):
                captured['args'] = args

            def poll(self):
                return None
        out = Path(tempfile.mkdtemp())
        with patch.object(cont.vh.subprocess, 'Popen', Popen):
            server = cont.vh.Server(out)
        server.log.close()
        self.assertEqual(captured['args'][-2:], ['3.0', '30'])
        self.assertIn('servidor_registrado.py', captured['args'][3])

    def test_h2_starts_a_new_conversation_and_h3_follows_it(self):
        FakeServer.instances = []
        state = FakeState()
        post = FakePost(state)
        with patch.object(cont.vh, 'evaluate', fake_evaluate), patch('builtins.print'):
            summary = cont.vh.ejecutar(Path(tempfile.mkdtemp()) / 's', state=state, references=atlas, start=FakeServer,
                                       post=post, free=lambda: True, code_problems=lambda models: [])
        self.assertEqual([p.get('conversation_id') for p in post.payloads], [None, 'conv-1'])
        self.assertEqual(list(summary['turns']), ['H2_c5a', 'H3_c5b'])
        self.assertTrue(summary['passes'])

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'continuar_h2h3.py'), *args],
                                  capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)

seg = load('seguimiento_r6', HERE / 'seguimiento_r6.py')


class SeguimientoR6Tests(unittest.TestCase):
    """seguimiento_r6.py: H2 y H3, límites 3,00 USD / 30 intentos. Su ejecución (salida_seguimiento_r6/) exigió
    referencia_r6 (commit c86ead4); el código exigido es ahora la referencia vigente de codigo.py (r7, M1)."""

    def test_turns_limits_and_reference(self):
        self.assertEqual([t['id'] for t in seg.vh.TURNS], ['H2_c5a', 'H3_c5b'])
        self.assertEqual(seg.vh.LIMITS, {'budget_usd': 3.00, 'max_attempts': 30})
        self.assertEqual(seg.vh.codigo.REFERENCE.parent.name, 'referencia_r17')  # ajuste: M1 creó r7
        same = load('validar_http_r6', HERE / 'validar_http.py')
        self.assertEqual(seg.vh.TURNS, [t for t in same.TURNS if t['id'] in ('H2_c5a', 'H3_c5b')])

    def test_current_backend_is_r6_and_r6_differs_from_r5_only_in_the_planner_and_orchestrator(self):
        with patch.dict(os.environ, MODELS):
            self.assertEqual(seg.vh.codigo.problems(MODELS), [])
        r6 = json.loads((seg.vh.codigo.REFERENCE.parents[1] / 'referencia_r6' / 'indice.json').read_text(encoding='utf-8'))
        self.assertEqual(r6['backend_changed_since_r5'], ['backend/app/services/orchestrator_service.py',
                                                          'backend/app/services/planner_service.py'])
        # Ajuste: la referencia vigente es r8; este hecho pertenece a r7.
        r7 = json.loads((seg.vh.codigo.REFERENCE.parents[1] / 'referencia_r7' / 'indice.json').read_text(encoding='utf-8'))
        self.assertEqual(r7['backend_changed_since_r6'], ['backend/app/services/sql_operation_facts_service.py'])

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'seguimiento_r6.py'), *args],
                                  capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)

if __name__ == '__main__':
    unittest.main(verbosity=2)
