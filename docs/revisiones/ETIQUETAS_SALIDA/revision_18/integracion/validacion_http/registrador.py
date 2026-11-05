"""Registrador con límite efectivo de gasto para el servidor real (validación por POST /api/query).

Se instala en el proceso del servidor antes de arrancar uvicorn. A diferencia de la guarda de E3, NO altera las
solicitudes: no inyecta max_output_tokens, no cambia max_retries ni ningún otro parámetro, y no añade reintentos.

- Observa cada intento HTTP a OpenAI en SyncAPIClient._send_request, el punto donde el SDK envía cada intento,
  reintentos incluidos. Envía la misma petición, una sola vez, con la función original.
- Antes de cada intento comprueba que lo gastado más el peor caso de ESE intento quepa en el presupuesto, y que no se
  supere el máximo de intentos. Si no cabe, lanza LimiteRegistrador antes de enviar nada. Como es un OpenAIError, el
  SDK lo propaga sin reintentar (`except OpenAIError: raise`), y el backend lo trata como un fallo de OpenAI.
- Peor caso de un intento: los bytes del cuerpo (cota de los tokens de entrada) a la tarifa sin caché más la salida
  máxima del modelo (128 000 tokens según las páginas oficiales de OpenAI de gpt-6.1-sol y gpt-5.4-mini), o
  max_output_tokens si el cuerpo lo trae, con el recargo regional si la URL no es api.openai.com.
- Coste: con el `usage` de la respuesta si el intento devolvió 200; si no, se imputa su peor caso (conservador).
- Observa también, sin cambiar sus resultados, OrchestratorService.ask (guarda el resultado interno completo: pasos,
  SQL y filas que la respuesta HTTP no incluye) y create_pending_query.

No registra cabeceras (contienen la clave). Los cuerpos se guardan con cualquier `sk-…` redactado.
"""
import copy
import hashlib
import json
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

PRICES = {  # USD por millón, las mismas cotas que la guarda de E3 (entrada sin caché = tarifa más alta de escritura)
    'gpt-6.1-sol': {'uncached': 5.00, 'cached': 0.10, 'output': 10.00},
    'gpt-5.4-mini': {'uncached': 0.75, 'cached': 0.075, 'output': 4.50},
}
MAX_OUTPUT = {'gpt-6.1-sol': 128_000, 'gpt-5.4-mini': 128_000}  # páginas de modelos de OpenAI, 2026-11-05
INPUT_MARGIN = 2_000
REGIONAL_UPLIFT = 1.10
SECRET = re.compile(r'sk-[A-Za-z0-9_\-]{8,}')


def _limit_error():
    from openai import OpenAIError

    class LimiteRegistrador(OpenAIError):
        """Límite del registrador: el intento no se envía y el SDK no lo reintenta."""
    return LimiteRegistrador


LimiteRegistrador = _limit_error()


def uplift(url):
    return 1.0 if urlparse(str(url)).hostname == 'api.openai.com' else REGIONAL_UPLIFT


def worst_usd(model, body_bytes, max_output_tokens, url):
    price = PRICES[model]
    output = max_output_tokens or MAX_OUTPUT[model]
    return uplift(url) * ((body_bytes + INPUT_MARGIN) * price['uncached'] + output * price['output']) / 1e6


def usage_usd(model, usage, url):
    price = PRICES[model]
    details = usage.get('input_tokens_details') or {}
    cached = details.get('cached_tokens') or 0
    return uplift(url) * (((usage.get('input_tokens') or 0) - cached) * price['uncached'] + cached * price['cached']
                          + (usage.get('output_tokens') or 0) * price['output']) / 1e6


class Registrador:
    def __init__(self, out_dir, budget_usd, max_attempts):
        self.out = Path(out_dir)
        self.budget, self.max_attempts = budget_usd, max_attempts
        self.cost, self.attempts = 0.0, 0
        self.lock = threading.Lock()
        self.originals = {}

    def _write(self, name, record):
        with open(self.out / name, 'a', encoding='utf-8') as handle:
            handle.write(SECRET.sub('[REDACTADO]', json.dumps(record, ensure_ascii=False, default=str)) + '\n')

    # ------------------------------------------------------------ intentos HTTP a OpenAI

    def send(self, original, client_self, request, *args, **kwargs):
        url = str(request.url)
        body = bytes(request.content or b'')
        with self.lock:
            index = self.attempts + 1
            entry = {'attempt': index, 'time': time.strftime('%Y-%m-%dT%H:%M:%S'), 'method': request.method,
                     'path': urlparse(url).path, 'retry_count': request.headers.get('x-stainless-retry-count'),
                     'body_sha256': hashlib.sha256(body).hexdigest(), 'body_bytes': len(body)}
            try:
                payload = json.loads(body.decode('utf-8')) if body else {}
            except ValueError:
                payload = {}
            model = payload.get('model')
            entry.update({'model': model, 'reasoning': payload.get('reasoning'),
                          'max_output_tokens': payload.get('max_output_tokens'),
                          'format': ((payload.get('text') or {}).get('format') or {}).get('name')})
            refusal = None
            if request.method != 'POST' or not entry['path'].endswith('/responses'):
                refusal = f'punto de la API no previsto: {request.method} {entry["path"]}'
            elif model not in PRICES:
                refusal = f'modelo sin tarifa fijada: {model!r}'
            elif index > self.max_attempts:
                refusal = f'máximo de intentos ({self.max_attempts})'
            worst = None if refusal and model not in PRICES else worst_usd(
                model, len(body), payload.get('max_output_tokens'), url)
            if refusal is None and self.cost + worst > self.budget:
                refusal = f'presupuesto: {self.cost:.4f} + {worst:.4f} > {self.budget}'
            entry['worst_case_usd'] = round(worst, 6) if worst is not None else None
            if refusal:
                self._write('llamadas.jsonl', {**entry, 'sent': False, 'refused': refusal})
                print(f'[REGISTRADOR LIMITE] {refusal}', flush=True)
                raise LimiteRegistrador(f'Límite del registrador: {refusal}')
            self.attempts = index
            self._write('entradas.jsonl', {'attempt': index, 'body': payload})
        started = time.time()
        try:
            response = original(client_self, request, *args, **kwargs)
        except BaseException as exc:
            with self.lock:
                self.cost += worst
                self._write('llamadas.jsonl', {**entry, 'sent': True, 'error': type(exc).__name__,
                                               'cost_usd': round(worst, 6), 'cost_basis': 'peor caso',
                                               'cumulative_cost_usd': round(self.cost, 6),
                                               'seconds': round(time.time() - started, 2)})
            raise
        with self.lock:
            record = {**entry, 'sent': True, 'status_code': response.status_code,
                      'seconds': round(time.time() - started, 2)}
            data = None
            if response.status_code == 200:
                try:
                    data = json.loads(response.content.decode('utf-8'))
                except (ValueError, UnicodeDecodeError):
                    data = None
            usage = (data or {}).get('usage')
            if usage:
                cost = usage_usd(model, usage, url)
                record.update({'cost_usd': round(cost, 6), 'cost_basis': 'usage', 'usage': usage,
                               'response_model': data.get('model'), 'status': data.get('status'),
                               'incomplete_details': data.get('incomplete_details')})
            else:
                cost = worst
                record.update({'cost_usd': round(cost, 6), 'cost_basis': 'peor caso'})
            self.cost += cost
            record['cumulative_cost_usd'] = round(self.cost, 6)
            self._write('llamadas.jsonl', record)
            self._write('respuestas.jsonl', {'attempt': index, 'status_code': response.status_code, 'body': data})
        return response

    # ------------------------------------------------------------ resultado interno del orquestador

    def ask(self, original, orchestrator, *args, **kwargs):
        try:
            result = original(orchestrator, *args, **kwargs)
        except BaseException as exc:
            self._write('resultados.jsonl', {'conversation_id': kwargs.get('conversation_id'),
                                             'exception': type(exc).__name__, 'message': str(exc)[:500]})
            raise
        self._write('resultados.jsonl', {'conversation_id': kwargs.get('conversation_id'),
                                         'result': copy.deepcopy(result)})
        return result

    def pending(self, original, *args, **kwargs):
        self._write('pendientes.jsonl', {'keys': sorted(kwargs)})
        return original(*args, **kwargs)

    def install(self):
        import openai._base_client as base
        import backend.app.services.orchestrator_service as om
        self.out.mkdir(parents=True, exist_ok=True)
        send, ask, pending = base.SyncAPIClient._send_request, om.OrchestratorService.ask, om.create_pending_query
        self.originals = {'send': send, 'ask': ask, 'pending': pending}
        recorder = self

        def _send_request(client_self, request, *args, **kwargs):
            return recorder.send(send, client_self, request, *args, **kwargs)

        def ask_recorded(orchestrator, *args, **kwargs):
            return recorder.ask(ask, orchestrator, *args, **kwargs)

        def pending_recorded(*args, **kwargs):
            return recorder.pending(pending, *args, **kwargs)
        base.SyncAPIClient._send_request = _send_request
        om.OrchestratorService.ask = ask_recorded
        om.create_pending_query = pending_recorded
        return self

    def uninstall(self):
        import openai._base_client as base
        import backend.app.services.orchestrator_service as om
        if self.originals:
            base.SyncAPIClient._send_request = self.originals['send']
            om.OrchestratorService.ask = self.originals['ask']
            om.create_pending_query = self.originals['pending']
            self.originals = {}
