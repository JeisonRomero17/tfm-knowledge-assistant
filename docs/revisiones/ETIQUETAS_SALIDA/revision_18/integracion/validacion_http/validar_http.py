"""Validación por la API HTTP real (NO EJECUTADA): POST /api/query contra el servidor con el registrador.

Arranca servidor_registrado.py (código referencia_r5, modelos validados, puerto 8001, registrador con límite efectivo
de gasto) y envía, como lo haría el frontend:
  H1  E6 en una conversación nueva (sin conversation_id: lo crea el servidor);
  H2  C5a: el listado de 5 facturas de Atlas no rechazadas, en otra conversación nueva;
  H3  C5b: «¿Y cuántas son en total?» en la conversación de H2; solo si H2 pasa y su turno quedó persistido.
Una vez cada turno, sin reintentos del arnés.

Criterios (los existentes, sin cambios), sobre el resultado interno que observa el registrador (pasos, SQL y filas, que
la respuesta HTTP no incluye):
  H1  los de E6 (comprobar_e3.evaluate_e3a, sin el de extracción) + reglas previas intactas;
  H2, H3  los de C5a y C5b (comprobar_e4.evaluate) contra referencias leídas al empezar; H3 con historial persistido.
Además, en todos: la respuesta HTTP es 200, `success`, sin error y con la misma respuesta publicada.

Paradas previas (lecturas gratuitas): salida vacía; código = referencia_r5; puerto 8001 libre; tablas presentes y
reglas guardadas iguales a las esperadas; datos de Atlas iguales a los congelados en v1v2_b.

Uso, desde prototype/ (con .env cargado por el lanzador, sin mostrarlo):
    python -X utf8 docs/…/e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import importlib.util
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
R18 = HERE.parents[1]
BASE_URL = 'http://127.0.0.1:8001'
LIMITS = {'budget_usd': 3.00, 'max_attempts': 45}
HTTP_TIMEOUT_S = 900
EXPECTED_RULES = [  # documentary_rules tras v1v2_b (page_id, version, model, md5(rules))
    ['295216', 2, 'gpt-6.1-sol', 'b02ac97a659d3f48459bc77cc9762b40'],
    ['524322', 2, 'gpt-6.1-sol', '70248f1de64910582f79724489875473'],
    ['524330', 6, 'gpt-6.1-sol', '2334fa27658956f457a52a465212da86'],
    ['98518', 3, 'gpt-6.1-sol', '2375820252327d8e1edb37f447e67fee'],
]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


e3 = load('comprobar_e3', R18 / 'e3' / 'comprobar_e3.py')
e4 = load('comprobar_e4', R18 / 'e4' / 'comprobar_e4.py')
codigo = load('codigo', HERE / 'codigo.py')
servidor = load('servidor_registrado', HERE / 'servidor_registrado.py')
CASES = {case['id']: case for case in e4.CASES}
TURNS = [
    {'id': 'H1_e6', 'kind': 'e6', 'question': e3.QUESTION_E6},
    {'id': 'H2_c5a', 'kind': 'e4', 'case': 'C5a_seguimiento_listado',
     'question': CASES['C5a_seguimiento_listado']['question']},
    {'id': 'H3_c5b', 'kind': 'e4', 'case': 'C5b_seguimiento_total', 'after': 'H2_c5a',
     'question': CASES['C5b_seguimiento_total']['question']},
]
FROZEN_V1V2B = R18 / 'integracion' / 'v1v2_b' / 'congelado' / 'indice.json'


# ---------------------------------------------------------------- lecturas (solo lectura)

def db_state(conversation_id=None):
    rows = e4._read_only([
        ("SELECT to_regclass('assistant_config.documentary_rules') IS NOT NULL "
         "AND to_regclass('assistant_config.conversation_turns') IS NOT NULL", None),
        ("SELECT page_id, version, model, md5(rules::text) FROM assistant_config.documentary_rules "
         "ORDER BY page_id, version, model", None),
        ("SELECT count(*) FROM assistant_config.conversation_turns WHERE conversation_id = %s", (conversation_id or '',)),
        ("SELECT count(*) FROM assistant_config.conversation_turns", None),
    ])
    return {'tables': rows[0][0][0], 'rules': [list(r) for r in rows[1]], 'conversation_turns': rows[2][0][0],
            'conversation_turns_total': rows[3][0][0]}


def atlas_references():
    refs = e4.sql_references()
    return {cid: refs[cid] for cid in ('C5a_seguimiento_listado', 'C5b_seguimiento_total')}


# ---------------------------------------------------------------- servidor y HTTP

def port_free(port=8001):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        return sock.connect_ex(('127.0.0.1', port)) != 0


def http(method, path, payload=None, timeout=HTTP_TIMEOUT_S):
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
    request = urllib.request.Request(BASE_URL + path, data=data, method=method,
                                     headers={'Content-Type': 'application/json'} if data else {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode('utf-8', 'replace')
        try:
            return exc.code, json.loads(body)
        except ValueError:
            return exc.code, {'raw': body[:2000]}


class Server:
    """servidor_registrado.py en un subproceso; su salida va a servidor.log (UTF-8)."""

    def __init__(self, out):
        self.out, self.registro = out, out / 'registro'
        self.log_path = out / 'servidor.log'
        env = {**os.environ, 'PYTHONUTF8': '1', 'PYTHONUNBUFFERED': '1'}
        self.log = open(self.log_path, 'w', encoding='utf-8')
        self.process = subprocess.Popen(
            [sys.executable, '-X', 'utf8', str(HERE / 'servidor_registrado.py'), '--autorizado', str(self.registro),
             str(LIMITS['budget_usd']), str(LIMITS['max_attempts'])],
            stdout=self.log, stderr=subprocess.STDOUT, env=env)

    def wait_ready(self, timeout=300):
        started = time.time()
        while time.time() - started < timeout:
            if self.process.poll() is not None:
                raise SystemExit(f'El servidor terminó al arrancar (código {self.process.returncode}); ver servidor.log')
            try:
                if http('GET', '/api/health', timeout=5)[1].get('status') == 'ok' \
                        and (self.registro / 'listo.json').exists():
                    return json.loads((self.registro / 'listo.json').read_text(encoding='utf-8'))
            except (OSError, ValueError):
                pass
            time.sleep(1)
        raise SystemExit('El servidor no quedó listo a tiempo.')

    def log_text(self):
        self.log.flush()
        return self.log_path.read_text(encoding='utf-8', errors='replace')

    def lines(self, name):
        path = self.registro / name
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []

    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.log.close()


# ---------------------------------------------------------------- evaluación

class Calls:
    """Adaptador de los intentos registrados al formato que leen los criterios existentes (guard.records)."""

    def __init__(self, records):
        self.records = [r for r in records if r.get('sent')]
        self.calls = len(self.records)
        self.cost = sum(r.get('cost_usd') or 0 for r in self.records)


def published(status, body, internal):
    return (status == 200 and isinstance(body, dict) and body.get('status') == 'success' and not body.get('error')
            and bool((body.get('answer') or '').strip()) and body.get('answer') == (internal or {}).get('answer'))


def evaluate(turn, result, references, calls, before, after, out):
    if turn['kind'] == 'e6':
        checks, contrast, _ = e3.evaluate_e3a({**result, 'rules_extracted_pages': []}, out)
        checks.pop('reglas_extraidas_automaticamente', None)  # la caché ya tiene las páginas: no se exige extraer
        (out / 'contraste.json').write_text(json.dumps(contrast, ensure_ascii=False, indent=1, default=str),
                                            encoding='utf-8')
        before_rows = {tuple(r[:3]): r[3] for r in before['rules']}
        after_rows = {tuple(r[:3]): r[3] for r in after['rules']}
        checks['reglas_previas_sin_cambios'] = all(after_rows.get(k) == v for k, v in before_rows.items())
    else:
        case = CASES[turn['case']]
        checks = e4.evaluate(case, result, references[turn['case']], calls)
        if turn.get('after'):
            checks['historial_persistido_del_turno_anterior'] = before['conversation_turns'] >= 1
    checks['respuesta_http_publicada'] = published(result['http_status'], result['http_body'], result['response'])
    return checks


# ---------------------------------------------------------------- ejecución (llamadas reales)

def ejecutar(out_dir, state=None, references=None, start=None, post=None, free=None, code_problems=None):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    os.environ.update(servidor.MODELS)
    problems = (code_problems or codigo.problems)(servidor.MODELS)
    if problems:
        raise SystemExit(f'Parada previa: {problems}')
    if not (free or port_free)():
        raise SystemExit('El puerto 8001 está ocupado.')
    state, post = state or db_state, post or (lambda payload: http('POST', '/api/query', payload))
    initial = state()
    if not initial['tables']:
        raise SystemExit('Faltan tablas de assistant_config.')
    if initial['rules'] != EXPECTED_RULES:
        raise SystemExit(f'Las reglas guardadas no son las esperadas: {initial["rules"]}')
    refs = (references or atlas_references)()
    frozen = json.loads(FROZEN_V1V2B.read_text(encoding='utf-8'))['references']
    if any(refs[cid] != frozen[cid] for cid in refs):
        raise SystemExit('Los datos de Atlas cambiaron desde la congelación de v1v2_b.')
    out.mkdir(parents=True)
    server = (start or Server)(out)
    summary = {'phase': 'validación por POST /api/query', 'limits': LIMITS, 'initial_state': initial,
               'references': refs, 'turns': {}}
    try:
        summary['server'] = server.wait_ready()
        conversations, stopped = {}, None
        for turn in TURNS:
            if stopped:
                summary['turns'][turn['id']] = {'skipped': f'no ejecutado: {stopped}'}
                continue
            if turn.get('after') and not summary['turns'].get(turn['after'], {}).get('passes'):
                summary['turns'][turn['id']] = {'skipped': f'no ejecutado: {turn["after"]} no pasa'}
                continue
            # Opcional: conversación nueva, pero solo si el turno indicado pasó (no se gasta más tras un fallo).
            if turn.get('requires_passed') and not summary['turns'].get(turn['requires_passed'], {}).get('passes'):
                summary['turns'][turn['id']] = {'skipped': f'no ejecutado: {turn["requires_passed"]} no pasa'}
                continue
            conversation_id = conversations.get(turn.get('after'))
            before = state(conversation_id)
            if turn.get('after') and before['conversation_turns'] < 1:
                summary['turns'][turn['id']] = {'skipped': f'no ejecutado: {turn["after"]} no quedó persistido'}
                continue
            turn_out = out / turn['id']
            turn_out.mkdir()
            marks = (len(server.log_text()), len(server.lines('llamadas.jsonl')), len(server.lines('resultados.jsonl')),
                     len(server.lines('pendientes.jsonl')))
            payload = {'question': turn['question'], **({'conversation_id': conversation_id} if conversation_id else {})}
            started = time.time()
            try:
                status, body = post(payload)
            except OSError as exc:
                status, body = None, {'transport_error': f'{type(exc).__name__}: {exc}'}
            seconds = round(time.time() - started, 1)
            log = server.log_text()[marks[0]:]
            records = server.lines('llamadas.jsonl')[marks[1]:]
            results = server.lines('resultados.jsonl')[marks[2]:]
            pending = server.lines('pendientes.jsonl')[marks[3]:]
            internal = results[-1].get('result') if results and 'result' in results[-1] else None
            conversations[turn['id']] = (body or {}).get('conversation_id') if isinstance(body, dict) else None
            after = state(conversations[turn['id']])
            error = None if status == 200 and internal is not None else \
                f'HTTP {status}: {json.dumps(body, ensure_ascii=False)[:300]}'
            result = {'response': internal, 'error': error, 'http_status': status, 'http_body': body, 'log': log,
                      'pending': pending, 'documentary_checks': [json.loads(line.split('] ', 1)[1])
                                                                 for line in log.splitlines()
                                                                 if line.startswith('[SQL DOCUMENTARY RULE CHECK] ')]}
            calls = Calls(records)
            checks = evaluate(turn, result, refs, calls, before, after, turn_out)
            for name, value in (('respuesta_http.json', body), ('resultado_interno.json', internal)):
                (turn_out / name).write_text(json.dumps(value, ensure_ascii=False, indent=1, default=str),
                                             encoding='utf-8')
            (turn_out / 'log.txt').write_text(log, encoding='utf-8')
            (turn_out / 'llamadas.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in records),
                                                     encoding='utf-8')
            refused = [r for r in records if not r.get('sent')]
            summary['turns'][turn['id']] = {
                'passes': all(checks.values()), 'checks': checks, 'http_status': status, 'seconds': seconds,
                'conversation_id': conversations[turn['id']], 'calls': calls.calls,
                'cost_usd': round(calls.cost, 6), 'refused_attempts': refused,
                'retries': [r['attempt'] for r in calls.records if r.get('retry_count') not in (None, '0')],
                'calls_by_format': [[r.get('model'), r.get('format')] for r in calls.records],
                'conversation_turns_after': after['conversation_turns'], 'rules_after': after['rules'],
                'diagnostico': [line for line in log.splitlines() if line.startswith(
                    ('[ANALYSIS STATE] Cambio rechazado', '[ANALYSIS STATE] Step=', '[SQL REPAIR REQUEST]',
                     '[SYNTHESIS CORRECTION]', '[SQL DOCUMENTARY RULE CHECK]', '[ORCH STEP ERROR]'))]}
            if refused or '[REGISTRADOR LIMITE]' in log:
                stopped = f'límite del registrador en {turn["id"]}'
    finally:
        server.stop()
    records = server.lines('llamadas.jsonl')
    summary['calls'] = sum(1 for r in records if r.get('sent'))
    summary['cost_usd'] = round(max([r.get('cumulative_cost_usd') or 0 for r in records] or [0]), 6)
    summary['final_state'] = state()
    summary['passes'] = all(t.get('passes') for t in summary['turns'].values())
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({'passes': summary['passes'], 'calls': summary['calls'], 'cost_usd': summary['cost_usd'],
                      'turns': {t: {k: v.get(k) for k in ('passes', 'calls', 'cost_usd', 'skipped')}
                                for t, v in summary['turns'].items()}}, ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: validar_http.py ejecutar --autorizado <dir_salida>. '
                         'Sin autorización no se arranca ni se llama a nada.')
