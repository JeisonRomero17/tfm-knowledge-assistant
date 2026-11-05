"""Experimento de modelo (NO EJECUTADO): el brazo B con gpt-6.1-sol como única variable.

Mismas entradas, mismo contrato, mismas reglas y criterios aprobados que el brazo B
(revision_17/brazo_b/): el mensaje de sistema, el de desarrollador, el usuario (pregunta, esquema, SQL
numerado, verified_facts, reglas) y el formato cerrado de salida son idénticos a las peticiones
congeladas del brazo B; solo cambia el campo `model`. Se reutilizan sin modificarlas las funciones del
brazo B (build_request, describe, decide) y su evaluador; comprobar_reglas.py no se toca, para no alterar
la procedencia del brazo B ya ejecutado.

Pasos:
- `congelar <dir>`: comprueba que cada petición, salvo `model`, es idéntica a la congelada del brazo B y
  registra su huella, la versión del código y los sha256 de la lista y los criterios aprobados.
- `ejecutar --autorizado <dir>`: antes de cualquier llamada de pago comprueba la disponibilidad del modelo
  con `models.retrieve` (sin coste); si falla, no se hace ninguna llamada. Después, el mismo recorrido y la
  misma parada que el brazo B.

Límites que el arnés hace cumplir antes de cada llamada: MAX_CALLS, MAX_OUTPUT_TOKENS (incluido el
razonamiento), BUDGET_USD con el peor caso de la llamada sobre el tamaño real de la petición, TIMEOUT_S,
max_retries=0, entrada por debajo del umbral de contexto largo y petición idéntica a la congelada. El coste
se imputa con cota superior: la tarifa oficial no define cuándo se cobra la escritura en caché, así que
toda entrada no leída de la caché se cobra a la tarifa más alta de escritura (12 h). Una llamada fallida
tras enviarse se imputa a su peor caso.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> congelar <dir>
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> ejecutar --autorizado <dir>
Sin --autorizado no se hace ninguna llamada.
"""
import hashlib
import importlib.util
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
ARM_B = HERE.parent / 'brazo_b'
ARM_B_FROZEN = ARM_B / 'peticiones_congeladas'
FROZEN_DIR = HERE / 'peticiones_congeladas'
APPROVAL = ARM_B / 'aprobacion.json'

spec = importlib.util.spec_from_file_location('comprobar_reglas', ARM_B / 'comprobar_reglas.py')
cr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cr)
evaluador, piloto = cr.evaluador, cr.piloto

MODEL = 'gpt-6.1-sol'
EFFORT = cr.EFFORT  # medium, como en el brazo B (y valor por defecto del modelo)
REPETITIONS = cr.REPETITIONS
MAX_CALLS = cr.MAX_CALLS  # 15
MAX_OUTPUT_TOKENS = cr.MAX_OUTPUT_TOKENS  # 32 000, salida visible + razonamiento
TIMEOUT_S = 300
LONG_CONTEXT_TOKENS = 272_000  # por encima, tarifa de contexto largo: no se llama
# Tarifa oficial Standard, contexto corto (developers.openai.com/api/docs/pricing, 2026-10-31), USD por millón.
PRICE = {'input': 2.00, 'cached_input': 0.10, 'cache_write_30m': 2.50, 'cache_write_12h': 5.00, 'output': 10.00}
UNCACHED_INPUT_RATE = max(PRICE['input'], PRICE['cache_write_30m'], PRICE['cache_write_12h'])  # cota: 5,00
BUDGET_USD = 4.50


class ModelUnavailable(RuntimeError):
    pass


SECRET_PATTERN = re.compile(r'sk-[A-Za-z0-9_\-]{8,}')


def raw_response(response):
    """Respuesta completa de la API tal como la deserializa el SDK (sin el cliente ni cabeceras), con
    cualquier patrón de clave `sk-…` sustituido. Permite contrastar después el texto recibido con el
    objeto parseado."""
    if not hasattr(response, 'model_dump'):
        return None
    text = json.dumps(response.model_dump(mode='json'), ensure_ascii=False, default=str)
    return json.loads(SECRET_PATTERN.sub('[REDACTADO]', text))


def code_version():
    version = cr.code_version()
    version[(HERE / 'comprobar_sol.py').resolve().relative_to(ROOT).as_posix()] = cr.lf_sha256(HERE / 'comprobar_sol.py')
    return dict(sorted(version.items()))


def fixed_part(described):
    """La petición descrita sin `model`: debe ser idéntica a la del brazo B."""
    return {key: value for key, value in described.items() if key != 'model'}


def fixed_sha(described):
    return hashlib.sha256(json.dumps(fixed_part(described), ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def sol_request(sql, rules, schema, question):
    request = cr.build_request(sql, rules, schema, question)
    return {**request, 'model': MODEL}


def worst_call_usd(request, base_url):
    bound = cr.input_token_bound(request)
    if bound >= LONG_CONTEXT_TOKENS:
        raise SystemExit(f'Entrada {bound} >= {LONG_CONTEXT_TOKENS}: tarifa de contexto largo, no se llama.')
    return piloto.uplift_for(base_url) * (bound * UNCACHED_INPUT_RATE + MAX_OUTPUT_TOKENS * PRICE['output']) / 1e6


def charged_cost(tokens, base_url):
    """Coste imputado (cota superior) a partir del uso medido."""
    return piloto.uplift_for(base_url) * ((tokens['input'] - tokens['cached_input']) * UNCACHED_INPUT_RATE
                                          + tokens['cached_input'] * PRICE['cached_input']
                                          + tokens['output'] * PRICE['output']) / 1e6


def congelar(out_dir, schema=None, arm_b_frozen=ARM_B_FROZEN):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    arm_b = {json.loads(line)['sql']: json.loads(line) for line in
             (Path(arm_b_frozen) / 'peticiones.jsonl').read_text(encoding='utf-8').splitlines()}
    rules = evaluador.load_rules()
    question, schema = cr._context(), schema if schema is not None else cr._schema()
    items = []
    for name in piloto.ORDER:
        described = cr.describe(sol_request(cr._sql(name), rules, schema, question))
        if fixed_part(described) != fixed_part(arm_b[name]['request']):
            raise SystemExit(f'La petición de {name} no es idéntica a la del brazo B salvo el modelo.')
        items.append({'sql': name, 'model': described['model'], 'fixed_sha256': fixed_sha(described),
                      'arm_b_sha256': arm_b[name]['sha256'], 'input_token_bound': arm_b[name]['input_token_bound']})
    index = {'code': code_version(), 'rules_sha256': cr.lf_sha256(evaluador.RULES_PATH),
             'criteria_sha256': cr.lf_sha256(evaluador.CRITERIA_PATH), 'model': MODEL, 'requests': items}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'requests': len(items), 'model': MODEL}, ensure_ascii=False))
    return index


def check_available(client):
    """Disponibilidad del modelo para la cuenta (GET /models/{id}, sin coste)."""
    try:
        info = client.models.retrieve(MODEL)
    except Exception as exc:  # noqa: BLE001
        raise ModelUnavailable(f'{type(exc).__name__}: {exc}') from exc
    if getattr(info, 'id', None) != MODEL:
        raise ModelUnavailable(f'el proveedor devolvió {getattr(info, "id", None)!r}')
    return {'id': info.id, 'owned_by': getattr(info, 'owned_by', None), 'created': getattr(info, 'created', None)}


def make_client():
    from openai import OpenAI
    return OpenAI(max_retries=0, timeout=TIMEOUT_S)


def ejecutar(out_dir, frozen_dir=FROZEN_DIR, client=None, schema=None, max_calls=MAX_CALLS, budget_usd=BUDGET_USD,
             approval_path=APPROVAL):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución, sin sobrescribir.')
    index = json.loads((Path(frozen_dir) / 'indice.json').read_text(encoding='utf-8'))
    cr.check_approval(index, approval_path)
    current = code_version()
    changed = sorted(p for p in set(index['code']) | set(current) if index['code'].get(p) != current.get(p))
    if changed:
        raise SystemExit(f'El código cambió desde la congelación: {changed[:5]}')
    frozen = {item['sql']: item['fixed_sha256'] for item in index['requests']}
    rules, criteria = evaluador.load_rules(), evaluador.load_criteria()
    rule_ids = [rule['id'] for rule in rules['reglas']]
    question, schema = cr._context(), schema if schema is not None else cr._schema()
    client = client or make_client()
    if client.max_retries != 0:
        raise SystemExit('El cliente debe tener max_retries=0.')
    out.mkdir(parents=True)

    def write(name, record):
        with open(out / name, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')

    version = {'code': current, 'rules_sha256': index['rules_sha256'], 'criteria_sha256': index['criteria_sha256'],
               'model': MODEL, 'effort': EFFORT, 'max_output_tokens': MAX_OUTPUT_TOKENS, 'timeout_s': TIMEOUT_S,
               'max_calls': max_calls, 'budget_usd': budget_usd, 'price': PRICE,
               'uncached_input_rate': UNCACHED_INPUT_RATE}
    try:
        version['availability'] = check_available(client)
    except ModelUnavailable as exc:
        version['availability'] = {'error': str(exc)}
        (out / 'VERSION_CODIGO.json').write_text(json.dumps(version, ensure_ascii=False, indent=1), encoding='utf-8')
        summary = {'arm': 'modelo', 'model': MODEL, 'calls': 0, 'cost_usd': 0.0, 'stopped': f'modelo no disponible: {exc}',
                   'arm_passes': False, 'per_sql': {}}
        (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
        print(json.dumps(summary, ensure_ascii=False, indent=1))
        return summary
    (out / 'VERSION_CODIGO.json').write_text(json.dumps(version, ensure_ascii=False, indent=1), encoding='utf-8')
    calls, cost, runs, stop = 0, 0.0, [], None
    for repetition in range(1, REPETITIONS + 1):
        for name in piloto.ORDER:
            run = {'repetition': repetition, 'sql': name}
            if stop:
                run.update(skipped=f'no ejecutada: {stop}')
            else:
                sql = cr._sql(name)
                request = sol_request(sql, rules, schema, question)
                worst = worst_call_usd(request, client.base_url)
                if fixed_sha(cr.describe(request)) != frozen.get(name):
                    run.update(skipped='petición distinta de la congelada')
                elif calls >= max_calls:
                    run.update(skipped=f'límite de llamadas ({max_calls})')
                elif cost + worst > budget_usd:
                    run.update(skipped=f'presupuesto: {cost:.4f} + {worst:.4f} > {budget_usd}')
                else:
                    calls += 1
                    entry = {'index': calls, 'repetition': repetition, 'sql': name, 'model': MODEL,
                             'reasoning': {'effort': EFFORT}, 'max_output_tokens': MAX_OUTPUT_TOKENS,
                             'timeout_s': TIMEOUT_S, 'max_retries': client.max_retries,
                             'base_url': str(client.base_url), 'worst_case_usd': round(worst, 6)}
                    write('entradas.jsonl', {**entry, 'input': request['input']})
                    started = time.time()
                    try:
                        response = client.responses.parse(model=MODEL, input=request['input'],
                                                          text_format=request['text_format'],
                                                          reasoning={'effort': EFFORT},
                                                          max_output_tokens=MAX_OUTPUT_TOKENS)
                    except Exception as exc:  # noqa: BLE001 - se registra; el uso no es medible
                        cost += worst
                        record = {**entry, 'error': f'{type(exc).__name__}: {exc}', 'cost_usd': round(worst, 6),
                                  'cost_basis': 'peor caso (uso no medible)', 'cumulative_cost_usd': round(cost, 6),
                                  'seconds': round(time.time() - started, 2)}
                        write('llamadas.jsonl', record)
                        run.update(call=record, outcome=None)
                    else:
                        usage = getattr(response, 'usage', None)
                        details_in = getattr(usage, 'input_tokens_details', None)
                        details_out = getattr(usage, 'output_tokens_details', None)
                        tokens = {'input': getattr(usage, 'input_tokens', 0) or 0,
                                  'cached_input': getattr(details_in, 'cached_tokens', 0) or 0,
                                  'output': getattr(usage, 'output_tokens', 0) or 0,
                                  'reasoning': getattr(details_out, 'reasoning_tokens', 0) or 0}
                        call_cost = charged_cost(tokens, entry['base_url'])
                        cost += call_cost
                        parsed = getattr(response, 'output_parsed', None)
                        review = parsed.model_dump(mode='json') if parsed is not None else None
                        echoed = getattr(getattr(response, 'reasoning', None), 'effort', None)
                        record = {**entry, 'response_model': getattr(response, 'model', None),
                                  'status': getattr(response, 'status', None),
                                  'incomplete_reason': getattr(getattr(response, 'incomplete_details', None),
                                                               'reason', None),
                                  'reasoning_echoed': echoed, 'effort_echo_ok': echoed == EFFORT, 'tokens': tokens,
                                  'cost_usd': round(call_cost, 6), 'cost_basis': 'cota (entrada sin caché a 5,00)',
                                  'cumulative_cost_usd': round(cost, 6), 'seconds': round(time.time() - started, 2),
                                  'output_parsed': review, 'raw_response': raw_response(response)}
                        write('llamadas.jsonl', record)
                        run.update(call=record, outcome=cr.decide(review, sql, rule_ids) if review else None)
                    run['evaluation'] = evaluador.evaluate_rule_review(name, run['outcome'], criteria)
                    if run['outcome'] is None:
                        run['evaluation'].update(ran=True, no_review=True)
                    evaluation = run['evaluation']
                    if evaluation['false_acceptance']:
                        stop = f'aceptación de un SQL con defecto documental ({name}, repetición {repetition})'
                    elif repetition > 1 and not evaluation['passes']:
                        stop = f'primera ejecución que no pasa en la ronda {repetition} ({name})'
            if 'evaluation' not in run:
                run['evaluation'] = {'ran': False, 'passes': False, 'false_acceptance': False}
            runs.append(run)
            (out / f'rep{repetition}_{name}.json').write_text(json.dumps(run, ensure_ascii=False, indent=1,
                                                                          default=str), encoding='utf-8')
        if repetition == 1 and not stop and not all(r['evaluation']['passes'] for r in runs):
            stop = 'alguna ejecución de la ronda 1 no pasa'
    summary = cr.summarize(runs, calls, cost, max_calls, budget_usd, stop)
    summary.update(arm='modelo', model=MODEL)
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'congelar':
        congelar(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: comprobar_sol.py congelar <dir> | ejecutar --autorizado <dir>. '
                         'Sin autorización no se llama al LLM.')
