"""E1: evaluación de la extracción automática de reglas con el modelo configurado.

Ejecución original (2026-11-01, fallida) en e1/ejecucion/, con el evaluador y las referencias de
e1/reevaluacion_1/base_original/. Esta versión (corrección A/B y criterio de excepción) evalúa cada intento
por separado; una repetición necesita una congelación y una autorización nuevas.

Entradas (6): la página 524330 v6 (HTML original registrado), sus tres variantes locales
(evaluacion/variantes/) y dos páginas reales más (98518 v3 y 524322 v2), cuyo HTML se descarga en la
congelación con el conector de producción (solo lectura, sin coste) y se fija con su sha256.

Cada extracción usa la función de producción documentary_rule_service.rules_for_structure (contrato,
validación determinista y una corrección) sin caché, para que las tres repeticiones sean independientes, y
se evalúa con evaluar_extraccion.py frente a su referencia. Las referencias son datos de evaluación: no
entran en las peticiones al modelo.

Pasos:
- `congelar --autorizado <dir>`: fija las 6 entradas (HTML, sha256, versión) y la versión del código.
  Descarga las dos páginas reales y se niega si la versión no es la esperada o si algún texto de su
  referencia no está en la estructura (la referencia no le sería aplicable). No llama al LLM.
- `ejecutar --autorizado <dir>`: 3 repeticiones en rondas. Parada: la ronda 1 se completa; si alguna
  extracción de la ronda 1 no pasa, se detiene al terminarla; en las rondas 2 y 3, en la primera que no
  pasa. Las no ejecutadas quedan registradas.

Pasa una extracción si la validación determinista la acepta (con a lo sumo una corrección) y el evaluador
no encuentra errores de significado (omisiones, reglas inventadas, tipos, afirmaciones, excepciones y
relaciones, aplicabilidad, valores, ambigüedad). Los avisos del criterio de clasificación no deciden. Se
evalúa también el intento inicial cuando hubo corrección, por separado. E1 pasa con 18 de 18.

Límites que el arnés hace cumplir antes de cada llamada: MAX_CALLS, MAX_OUTPUT_TOKENS (incluido el
razonamiento), BUDGET_USD con el peor caso de la llamada (cota: bytes UTF-8 de la entrada y del esquema de
salida + 2 000, a la tarifa más alta de entrada sin caché), TIMEOUT_S, max_retries=0, petición idéntica a la
congelada. Una llamada fallida tras enviarse se imputa a su peor caso. Se comprueba la disponibilidad del
modelo sin coste antes de la primera llamada. Se guarda la respuesta completa de la API sin claves.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> congelar --autorizado <dir>
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> ejecutar --autorizado <dir>
Sin --autorizado no se descarga ni se llama a nada.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
R18 = HERE.parent
EVAL = R18 / 'evaluacion'
V6_HTML = R18.parent / 'revision_12' / 'publicacion_sla' / 'pagina_524330_v6_storage.html'

_spec = importlib.util.spec_from_file_location('evaluar_extraccion', EVAL / 'evaluar_extraccion.py')
evaluator = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(evaluator)

MODEL = 'gpt-6.1-sol'  # el mismo del experimento anterior; no se cambia para abaratar
EFFORT = 'medium'
REPETITIONS = 3
ENTRIES = [
    {'name': 'v6', 'source': 'local', 'file': V6_HTML, 'page_id': '524330', 'version': 6,
     'reference': 'referencia_e1_v6.json'},
    {'name': 'v6_umbral', 'source': 'local', 'file': EVAL / 'variantes' / 'pagina_524330_v6_umbral.html',
     'page_id': '524330', 'version': 6, 'reference': 'referencia_e1_v6_umbral.json'},
    {'name': 'v6_caso_retirado', 'source': 'local', 'file': EVAL / 'variantes' / 'pagina_524330_v6_caso_retirado.html',
     'page_id': '524330', 'version': 6, 'reference': 'referencia_e1_v6_caso_retirado.json'},
    {'name': 'v6_excepcion', 'source': 'local', 'file': EVAL / 'variantes' / 'pagina_524330_v6_excepcion.html',
     'page_id': '524330', 'version': 6, 'reference': 'referencia_e1_v6_excepcion.json'},
    {'name': '98518_v3', 'source': 'confluence', 'page_id': '98518', 'version': 3, 'reference': 'referencia_e1_98518_v3.json'},
    {'name': '524322_v2', 'source': 'confluence', 'page_id': '524322', 'version': 2,
     'reference': 'referencia_e1_524322_v2.json'},
]
MAX_CALLS = len(ENTRIES) * REPETITIONS * 2  # 36: cada extracción, con a lo sumo una corrección
MAX_OUTPUT_TOKENS = 32_000
TIMEOUT_S = 300
INPUT_MARGIN_TOKENS = 2_000
# Tarifa oficial Standard, contexto corto (developers.openai.com/api/docs/pricing, 2026-10-31), USD por millón.
PRICE = {'input': 2.00, 'cached_input': 0.10, 'cache_write_30m': 2.50, 'cache_write_12h': 5.00, 'output': 10.00}
UNCACHED_INPUT_RATE = max(PRICE['input'], PRICE['cache_write_30m'], PRICE['cache_write_12h'])
REGIONAL_UPLIFT = 1.10
BUDGET_USD = 3.00  # E1-R1 (autorizado 2026-11-01); la ejecución original usó 7,00
SECRET = re.compile(r'sk-[A-Za-z0-9_\-]{8,}')


class E1Limit(RuntimeError):
    pass


def lf_sha256(path):
    return hashlib.sha256(Path(path).read_bytes().decode('utf-8').replace('\r\n', '\n').encode('utf-8')).hexdigest()


def code_version():
    files = {p for p in ROOT.glob('backend/app/**/*.py') if '__pycache__' not in p.parts and ' OLD' not in p.name}
    files |= {HERE / 'comprobar_extraccion.py', EVAL / 'evaluar_extraccion.py'}
    files |= set(EVAL.glob('referencia_e1_*.json'))
    return {Path(p).resolve().relative_to(ROOT).as_posix(): lf_sha256(p) for p in sorted(files)}


def uplift(base_url):
    from urllib.parse import urlparse
    return 1.0 if urlparse(str(base_url)).hostname == 'api.openai.com' else REGIONAL_UPLIFT


def input_bound(kwargs):
    from openai.lib._pydantic import to_strict_json_schema
    payload = json.dumps(kwargs['input'], ensure_ascii=False) + json.dumps(to_strict_json_schema(kwargs['text_format']))
    return len(payload.encode('utf-8')) + INPUT_MARGIN_TOKENS


def worst_call_usd(kwargs, base_url):
    return uplift(base_url) * (input_bound(kwargs) * UNCACHED_INPUT_RATE + MAX_OUTPUT_TOKENS * PRICE['output']) / 1e6


def charged_cost(tokens, base_url):
    return uplift(base_url) * ((tokens['input'] - tokens['cached_input']) * UNCACHED_INPUT_RATE
                               + tokens['cached_input'] * PRICE['cached_input'] + tokens['output'] * PRICE['output']) / 1e6


def raw_response(response):
    if not hasattr(response, 'model_dump'):
        return None
    return json.loads(SECRET.sub('[REDACTADO]', json.dumps(response.model_dump(mode='json'), ensure_ascii=False,
                                                             default=str)))


# ---------------------------------------------------------------- congelación (sin LLM)

def _structure(html, entry):
    from backend.app.services.confluence_structure_service import structure_from_storage
    return structure_from_storage(html, entry['page_id'], entry['version'])


def congelar(out_dir, fetch=None):
    from backend.app.services.documentary_rule_service import rules_key
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    out.mkdir(parents=True, exist_ok=True)
    if fetch is None:
        from backend.app.connectors.confluence import get_page_content as fetch
    from backend.app.connectors.confluence import extract_storage
    items = []
    for entry in ENTRIES:
        if entry['source'] == 'local':
            html = Path(entry['file']).read_text(encoding='utf-8')
        else:
            page = fetch(entry['page_id'])
            version = (page.get('version') or {}).get('number')
            if version != entry['version']:
                raise SystemExit(f'{entry["name"]}: la página remota está en la versión {version}, no en la '
                                 f'{entry["version"]} de su referencia.')
            html = extract_storage(page)
        structure = _structure(html, entry)
        reference = evaluator.load_reference(entry['reference'])
        missing = evaluator.missing_reference_texts(structure, reference)
        if missing:
            raise SystemExit(f'{entry["name"]}: la referencia no es aplicable; faltan en la página {missing[:5]}.')
        (out / f'{entry["name"]}.html').write_text(html, encoding='utf-8')
        items.append({'name': entry['name'], 'page_id': entry['page_id'], 'version': entry['version'],
                      'reference': entry['reference'], 'storage_sha256': structure['storage_sha256'],
                      'blocks': len(structure['blocks']), 'units': sum(len(b['units']) for b in structure['blocks'])})
    keys = {item['name']: rules_key({'page_id': item['page_id'], 'version': item['version'],
                                     'storage_sha256': item['storage_sha256']}, MODEL) for item in items}
    variants = [name for name in keys if name.startswith('v6_')]
    if any(keys[name] == keys['v6'] for name in variants):
        raise SystemExit('Una variante comparte la clave de caché de la v6: la invalidación no se probaría.')
    index = {'code': code_version(), 'model': MODEL, 'effort': EFFORT, 'entries': items}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'entries': [(i['name'], i['units']) for i in items]}, ensure_ascii=False))
    return index


# ---------------------------------------------------------------- ejecución (llamadas reales)

class GuardedClient:
    """Cliente que solo deja pasar las llamadas permitidas y registra cada una."""

    def __init__(self, client, out_dir, max_calls, budget_usd):
        self.client, self.out, self.max_calls, self.budget = client, Path(out_dir), max_calls, budget_usd
        self.calls, self.cost, self.context, self.parsed = 0, 0.0, {}, []
        self.responses = self

    def _write(self, name, record):
        with open(self.out / name, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')

    def parse(self, **kwargs):
        if kwargs.get('model') != MODEL or kwargs.get('reasoning') != {'effort': EFFORT}:
            raise E1Limit(f'modelo o esfuerzo distintos de los fijados: {kwargs.get("model")} {kwargs.get("reasoning")}')
        if self.calls >= self.max_calls:
            raise E1Limit(f'límite de llamadas ({self.max_calls})')
        worst = worst_call_usd(kwargs, self.client.base_url)
        if self.cost + worst > self.budget:
            raise E1Limit(f'presupuesto: {self.cost:.4f} + {worst:.4f} > {self.budget}')
        self.calls += 1
        entry = {'index': self.calls, **self.context, 'model': MODEL, 'reasoning': kwargs['reasoning'],
                 'max_output_tokens': MAX_OUTPUT_TOKENS, 'timeout_s': TIMEOUT_S, 'max_retries': self.client.max_retries,
                 'base_url': str(self.client.base_url), 'worst_case_usd': round(worst, 6),
                 'input_token_bound': input_bound(kwargs)}
        self._write('entradas.jsonl', {**entry, 'input': kwargs['input']})
        started = time.time()
        try:
            response = self.client.responses.parse(**kwargs, max_output_tokens=MAX_OUTPUT_TOKENS)
        except Exception as exc:  # noqa: BLE001 - se registra; el uso no es medible
            self.cost += worst
            self.parsed.append(None)
            self._write('llamadas.jsonl', {**entry, 'error': f'{type(exc).__name__}: {exc}', 'cost_usd': round(worst, 6),
                                           'cost_basis': 'peor caso (uso no medible)', 'cumulative_cost_usd':
                                           round(self.cost, 6), 'seconds': round(time.time() - started, 2)})
            raise
        usage = getattr(response, 'usage', None)
        details_in, details_out = getattr(usage, 'input_tokens_details', None), getattr(usage, 'output_tokens_details', None)
        tokens = {'input': getattr(usage, 'input_tokens', 0) or 0, 'cached_input': getattr(details_in, 'cached_tokens', 0) or 0,
                  'output': getattr(usage, 'output_tokens', 0) or 0,
                  'reasoning': getattr(details_out, 'reasoning_tokens', 0) or 0}
        cost = charged_cost(tokens, entry['base_url'])
        self.cost += cost
        parsed = getattr(response, 'output_parsed', None)
        self.parsed.append(parsed.model_dump(mode='json') if parsed is not None else None)
        self._write('llamadas.jsonl', {
            **entry, 'response_model': getattr(response, 'model', None), 'status': getattr(response, 'status', None),
            'incomplete_reason': getattr(getattr(response, 'incomplete_details', None), 'reason', None),
            'reasoning_echoed': getattr(getattr(response, 'reasoning', None), 'effort', None), 'tokens': tokens,
            'cost_usd': round(cost, 6), 'cost_basis': 'cota (entrada sin caché a 5,00)',
            'cumulative_cost_usd': round(self.cost, 6), 'seconds': round(time.time() - started, 2),
            'output_parsed': parsed.model_dump(mode='json') if parsed is not None else None,
            'raw_response': raw_response(response)})
        return response


class NoCacheStore:
    def get(self, key):
        return None

    def save(self, key, rules):
        pass


def attempt_reports(drs, parsed_list, structure, reference):
    """Cada intento por separado: validación de producción y, si se puede ensamblar, evaluación."""
    reports = []
    for number, parsed in enumerate(parsed_list, start=1):
        entry = {'attempt': number, 'kind': 'inicial' if number == 1 else 'corrección'}
        if parsed is None:
            reports.append({**entry, 'valid': False, 'validation_errors': ['sin resultado'], 'evaluation': None})
            continue
        extraction = drs.RuleExtraction.model_validate(parsed)
        errors = drs.validate_extraction(extraction, structure)
        try:
            evaluation = evaluator.evaluate_extraction(drs.assemble(extraction, structure, {}), reference, structure)
        except Exception as exc:  # noqa: BLE001 - un intento inválido puede no ensamblarse
            evaluation = {'not_evaluable': f'{type(exc).__name__}: {exc}'}
        reports.append({**entry, 'valid': not errors, 'validation_errors': errors, 'evaluation': evaluation})
    return reports


def make_client():
    from openai import OpenAI
    return OpenAI(max_retries=0, timeout=TIMEOUT_S)


def ejecutar(out_dir, frozen_dir, client=None, max_calls=MAX_CALLS, budget_usd=BUDGET_USD):
    import backend.app.services.documentary_rule_service as drs
    out, frozen_dir = Path(out_dir), Path(frozen_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    index = json.loads((frozen_dir / 'indice.json').read_text(encoding='utf-8'))
    current = code_version()
    changed = sorted(p for p in set(index['code']) | set(current) if index['code'].get(p) != current.get(p))
    if changed:
        raise SystemExit(f'El código o las referencias cambiaron desde la congelación: {changed[:5]}')
    client = client or make_client()
    if client.max_retries != 0:
        raise SystemExit('El cliente debe tener max_retries=0.')
    out.mkdir(parents=True)
    os.environ['DOCUMENTARY_EXTRACTION_MODEL'], os.environ['DOCUMENTARY_EXTRACTION_EFFORT'] = MODEL, EFFORT
    version = {'code': current, 'frozen_index_sha256': lf_sha256(frozen_dir / 'indice.json'), 'model': MODEL,
               'effort': EFFORT, 'max_calls': max_calls, 'budget_usd': budget_usd, 'max_output_tokens': MAX_OUTPUT_TOKENS}
    try:
        info = client.models.retrieve(MODEL)
        version['availability'] = {'id': getattr(info, 'id', None)}
        if getattr(info, 'id', None) != MODEL:
            raise RuntimeError(f'el proveedor devolvió {getattr(info, "id", None)!r}')
    except Exception as exc:  # noqa: BLE001
        version['availability'] = {'error': f'{type(exc).__name__}: {exc}'}
        (out / 'VERSION_CODIGO.json').write_text(json.dumps(version, ensure_ascii=False, indent=1), encoding='utf-8')
        summary = {'phase': 'E1', 'calls': 0, 'cost_usd': 0.0, 'stopped': f'modelo no disponible: {exc}', 'passes': False}
        (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
        return summary
    (out / 'VERSION_CODIGO.json').write_text(json.dumps(version, ensure_ascii=False, indent=1), encoding='utf-8')
    guard = GuardedClient(client, out, max_calls, budget_usd)
    entries = {item['name']: item for item in index['entries']}
    runs, stop = [], None
    for repetition in range(1, REPETITIONS + 1):
        for spec in ENTRIES:
            item = entries[spec['name']]
            run = {'repetition': repetition, 'entry': item['name']}
            if stop:
                run['skipped'] = f'no ejecutada: {stop}'
            else:
                html = (frozen_dir / f'{item["name"]}.html').read_text(encoding='utf-8')
                structure = _structure(html, spec)
                if structure['storage_sha256'] != item['storage_sha256']:
                    raise SystemExit(f'{item["name"]}: el HTML congelado cambió.')
                guard.context = {'repetition': repetition, 'entry': item['name']}
                first = guard.calls
                log = io.StringIO()
                try:
                    with contextlib.redirect_stdout(log):
                        rules = drs.rules_for_structure(guard, structure, NoCacheStore())
                    report = evaluator.evaluate_extraction(rules, evaluator.load_reference(item['reference']),
                                                           structure)
                    run.update(valid=True, evaluation=report, passes=report['passes'], rules=len(rules['rules']),
                               limitations=rules['limitations'])
                except drs.DocumentaryExtractionError as exc:
                    run.update(valid=False, error=str(exc), passes=False)
                except E1Limit as exc:
                    run.update(skipped=f'no ejecutada: {exc}', passes=False)
                    stop = str(exc)
                except Exception as exc:  # noqa: BLE001 - fallo del proveedor: se registra y no pasa
                    run.update(valid=False, error=f'{type(exc).__name__}: {exc}', passes=False)
                run.update(calls=guard.calls - first, log=log.getvalue(), attempts=attempt_reports(
                    drs, guard.parsed[first:], structure, evaluator.load_reference(item['reference'])))
                if not run.get('passes') and repetition > 1 and not stop:
                    stop = f'primera extracción que no pasa en la ronda {repetition} ({item["name"]})'
            runs.append(run)
            (out / f'rep{repetition}_{item["name"]}.json').write_text(json.dumps(run, ensure_ascii=False, indent=1,
                                                                                default=str), encoding='utf-8')
        if repetition == 1 and not stop and not all(r.get('passes') for r in runs):
            stop = 'alguna extracción de la ronda 1 no pasa'
    done = [r for r in runs if 'skipped' not in r]
    summary = {'phase': 'E1', 'model': MODEL, 'effort': EFFORT, 'calls': guard.calls, 'max_calls': max_calls,
               'cost_usd': round(guard.cost, 6), 'budget_usd': budget_usd, 'stopped': stop,
               'passes': len(done) == len(ENTRIES) * REPETITIONS and all(r['passes'] for r in done),
               'runs': [{**{k: r.get(k) for k in ('repetition', 'entry', 'valid', 'passes', 'calls', 'skipped', 'error')},
                         'initial_valid': (r.get('attempts') or [{}])[0].get('valid'),
                         'initial_passes': ((r.get('attempts') or [{}])[0].get('evaluation') or {}).get('passes'),
                         'warnings': len((r.get('evaluation') or {}).get('warnings', []))}
                        for r in runs],
               'note': 'cada repetición se conserva; no se elige la mejor ni se decide por mayoría'}
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'congelar' and sys.argv[2] == '--autorizado':
        congelar(sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: comprobar_extraccion.py congelar --autorizado <dir> | '
                         'ejecutar --autorizado <dir_salida> <dir_congelado>. Sin autorización no se descarga ni se '
                         'llama a nada.')
