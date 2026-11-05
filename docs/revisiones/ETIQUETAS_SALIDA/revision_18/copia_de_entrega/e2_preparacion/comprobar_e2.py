"""E2 (NO EJECUTADO): comprobación por regla con las reglas extraídas automáticamente en E1-R1.

Entradas del revisor (las de producción, validate_sql_operation → check_rules): la pregunta literal del usuario
y los criterios del alcance (registro real 0d0961024c71, E6), el esquema del dominio (introspección de solo
lectura), los hechos deterministas del candidato (_operation_facts), el SQL y las reglas de UNA extracción v6
de E1-R1, ensambladas por producción desde la respuesta grabada. Las referencias manuales y criterios_e2.json
nunca entran en la petición.

Diseño: 13 SQL × 3 juegos de reglas (las 3 extracciones v6 de E1-R1) = 39 llamadas; la ronda r usa el juego r.
Las tres extracciones difieren en tipo, agrupación y relaciones de 11 unidades (diferencias_e1r1.json): si un
veredicto cambia entre rondas para el mismo SQL, se compara la representación de las reglas implicadas.

Pasos:
- `congelar --autorizado <dir>`: lee el esquema (solo lectura), construye las 39 peticiones con
  build_check_request y fija su huella, la del código, los criterios y las respuestas de E1-R1. Sin LLM.
- `ejecutar --autorizado <dir_salida> <dir_congelado>`: reconstruye cada petición y exige la misma huella antes
  de llamar. Parada: aceptación falsa → inmediata; fallo en la ronda 1 → al terminarla; rondas 2-3 → primer
  fallo; límite de llamadas o presupuesto → inmediata. Las no ejecutadas quedan registradas.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> congelar --autorizado <dir>
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> ejecutar --autorizado <dir_salida> <dir_congelado>
Sin --autorizado no se lee el esquema ni se llama a nada.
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
E1R1 = R18 / 'e1' / 'repeticion_1'
RECONSTRUCTION = R18.parent / 'revision_15' / 'herramientas' / 'reconstruccion_0d0961024c71.py'
MARKER = 'CRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:'

_spec = importlib.util.spec_from_file_location('evaluar_e2', HERE / 'evaluar_e2.py')
evaluator = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(evaluator)

MODEL = 'gpt-6.1-sol'
EFFORT = 'medium'
DOMAIN = 'cobalto'
RULE_SETS = (1, 2, 3)
MAX_OUTPUT_TOKENS = 32_000
TIMEOUT_S = 300
INPUT_MARGIN_TOKENS = 2_000
PRICE = {'input': 2.00, 'cached_input': 0.10, 'cache_write_30m': 2.50, 'cache_write_12h': 5.00, 'output': 10.00}
UNCACHED_INPUT_RATE = max(PRICE['input'], PRICE['cache_write_30m'], PRICE['cache_write_12h'])
REGIONAL_UPLIFT = 1.10
SECRET = re.compile(r'sk-[A-Za-z0-9_\-]{8,}')
# Sustituto determinista de la revisión de criterios del usuario (E2 no la ejecuta): el filtro de prioridad,
# literal en los 13 SQL. Solo lo usa decide para no tomar ese filtro por una exclusión de más.
USER_CHECKS = [{'key': 'priority', 'covered': True, 'sql_fragments': ["c.priority = 'HIGH'"]}]


def sql_names():
    return sorted(p.stem for p in (HERE / 'sql').glob('*.sql'))


MAX_CALLS = len(RULE_SETS) * 13  # 39: una comprobación por SQL y juego de reglas, sin correcciones
BUDGET_USD = 8.00


class E2Limit(RuntimeError):
    pass


def lf_sha256(path):
    return hashlib.sha256(Path(path).read_bytes().decode('utf-8').replace('\r\n', '\n').encode('utf-8')).hexdigest()


def code_version():
    files = {p for p in ROOT.glob('backend/app/**/*.py') if '__pycache__' not in p.parts and ' OLD' not in p.name}
    files |= {HERE / name for name in ('comprobar_e2.py', 'evaluar_e2.py', 'criterios_e2.json', 'contraejemplos_e2.json')}
    files |= set((HERE / 'sql').glob('*.sql'))
    files |= {E1R1 / 'salida' / 'llamadas.jsonl', E1R1 / 'congelado' / 'v6.html', RECONSTRUCTION}
    return {Path(p).resolve().relative_to(ROOT).as_posix(): lf_sha256(p) for p in sorted(files)}


def structure_v6():
    from backend.app.services.confluence_structure_service import structure_from_storage
    return structure_from_storage((E1R1 / 'congelado' / 'v6.html').read_text(encoding='utf-8'), '524330', 6)


def rule_sets():
    """Las 3 extracciones v6 aceptadas en E1-R1 (la última llamada de cada ejecución), ensambladas por producción."""
    import backend.app.services.documentary_rule_service as drs
    structure = structure_v6()
    calls = [json.loads(line) for line in (E1R1 / 'salida' / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    out = {}
    for repetition in RULE_SETS:
        run = json.loads((E1R1 / 'salida' / f'rep{repetition}_v6.json').read_text(encoding='utf-8'))
        assert run['passes'], run
        accepted = [c for c in calls if c['entry'] == 'v6' and c['repetition'] == repetition][-1]
        extraction = drs.RuleExtraction.model_validate(accepted['output_parsed'])
        assert drs.validate_extraction(extraction, structure) == []
        out[repetition] = drs.assemble(extraction, structure, drs.rules_key(structure, MODEL))
    return out


def recorded_context():
    spec = importlib.util.spec_from_file_location('reconstruccion', RECONSTRUCTION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _, question, _ = module.recorded()
    scope = json.loads(question.strip().rsplit('\n', 1)[-1])  # como validate_sql_semantics
    current_question = question.partition(MARKER)[0].strip()
    criteria = scope['criteria']
    keys = {key for key, value in criteria.items() if key != 'output' and value.get('origin') == 'documentation'}
    return current_question, criteria, keys


def domain_schema():
    from backend.app.services.sql_semantic_validator_service import build_sql_context
    with contextlib.redirect_stdout(io.StringIO()):
        return build_sql_context(DOMAIN)


def read_sql(name):
    return (HERE / 'sql' / f'{name}.sql').read_text(encoding='utf-8').rstrip('\n')


def build(name, rule_set, schema, context):
    from backend.app.services.documentary_rule_check_service import build_check_request
    from backend.app.services.sql_semantic_validator_service import _operation_facts
    current_question, criteria, _ = context
    sql = read_sql(name)
    facts = _operation_facts(sql, schema)
    items, assertions, request = build_check_request([rule_set], sql, schema, facts, current_question, criteria)
    return sql, facts, items, assertions, request


def describe(request):
    from openai.lib._pydantic import to_strict_json_schema
    return {'input': request['input'], 'schema': to_strict_json_schema(request['text_format'])}


def fingerprint(request):
    return hashlib.sha256(json.dumps(describe(request), ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def input_bound(request):
    described = describe(request)
    payload = json.dumps(described['input'], ensure_ascii=False) + json.dumps(described['schema'])
    return len(payload.encode('utf-8')) + INPUT_MARGIN_TOKENS


def uplift(base_url):
    from urllib.parse import urlparse
    return 1.0 if urlparse(str(base_url)).hostname == 'api.openai.com' else REGIONAL_UPLIFT


def worst_call_usd(request, base_url):
    return uplift(base_url) * (input_bound(request) * UNCACHED_INPUT_RATE + MAX_OUTPUT_TOKENS * PRICE['output']) / 1e6


def charged_cost(tokens, base_url):
    return uplift(base_url) * ((tokens['input'] - tokens['cached_input']) * UNCACHED_INPUT_RATE
                               + tokens['cached_input'] * PRICE['cached_input'] + tokens['output'] * PRICE['output']) / 1e6


def representation(rule_set):
    """Por unidad: tipo, unidades de su regla y primera unidad de cada objetivo de excepción."""
    by_id = {rule['id']: rule for rule in rule_set['rules']}
    return {unit: {'kind': rule['kind'], 'group': rule['units'],
                   'exception_of': sorted(by_id[t]['units'][0] for t in rule['exception_of'] if t in by_id)}
            for rule in rule_set['rules'] for unit in rule['units']}


def differences(sets, criteria):
    """Unidades representadas de forma distinta en las 3 extracciones y SQL de E2 en los que intervienen."""
    views = {k: representation(v) for k, v in sets.items()}
    units = list(views[RULE_SETS[0]])
    out = []
    for unit in units:
        variants = {k: views[k][unit] for k in views}
        if len({json.dumps(v, sort_keys=True) for v in variants.values()}) == 1:
            continue
        roles = {name: ('defecto' if unit in spec['defect_units'] else 'consecuencia' if unit in spec['consequence_units']
                        else None) for name, spec in criteria['sql'].items()}
        out.append({'unit': unit, 'variants': variants,
                    'detection_sensitive': sorted(n for n, r in roles.items() if r),
                    'false_negation_sensitive': sorted(n for n, s in criteria['sql'].items()
                                                       if not evaluator.has_defect(s)),
                    'roles': {n: r for n, r in roles.items() if r}})
    return out


# ---------------------------------------------------------------- congelación (sin LLM)

def congelar(out_dir, schema=None):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    out.mkdir(parents=True, exist_ok=True)
    criteria = evaluator.load_criteria()
    names = sql_names()
    if sorted(criteria['sql']) != names or len(names) != 13:
        raise SystemExit(f'Los SQL no coinciden con criterios_e2.json: {names}')
    examples = json.loads((HERE / 'contraejemplos_e2.json').read_text(encoding='utf-8'))
    problems = classification_problems(criteria, examples)
    if problems:
        raise SystemExit(f'La clasificación ejecutada no respalda los criterios: {problems[:5]}')
    sets = rule_sets()
    schema = schema if schema is not None else domain_schema()
    context = recorded_context()
    requests = []
    for repetition in RULE_SETS:
        for name in names:
            sql, facts, items, assertions, request = build(name, sets[repetition], schema, context)
            if "c.priority = 'HIGH'" not in sql:
                raise SystemExit(f'{name}: falta el filtro de prioridad del sustituto de la revisión de criterios.')
            requests.append({'round': repetition, 'sql': name, 'fingerprint': fingerprint(request),
                             'input_token_bound': input_bound(request),
                             'worst_case_usd': round(worst_call_usd(request, 'https://api.openai.com/v1/'), 6),
                             'rules': len(items), 'exhaustive_assertions': len(assertions),
                             'items': [{'id': i['id'], 'rule': i['rule']['id'], 'kind': i['rule']['kind'],
                                        'units': i['rule']['units']} for i in items]})
            (out / f'peticion_r{repetition}_{name}.json').write_text(
                json.dumps(describe(request), ensure_ascii=False, indent=1), encoding='utf-8')
    (out / 'esquema.txt').write_text(schema, encoding='utf-8')
    (out / 'diferencias_e1r1.json').write_text(json.dumps(differences(sets, criteria), ensure_ascii=False, indent=1),
                                               encoding='utf-8')
    index = {'code': code_version(), 'model': MODEL, 'effort': EFFORT, 'schema_sha256':
             hashlib.sha256(schema.encode('utf-8')).hexdigest(), 'current_question': context[0],
             'documentary_keys': sorted(context[2]), 'user_checks': USER_CHECKS, 'requests': requests,
             'worst_case_total_usd': round(sum(r['worst_case_usd'] for r in requests), 4)}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'requests': len(requests), 'worst_case_total_usd': index['worst_case_total_usd'],
                      'worst_case_per_call': [min(r['worst_case_usd'] for r in requests),
                                              max(r['worst_case_usd'] for r in requests)]}, ensure_ascii=False))
    return index


def classification_problems(criteria, examples):
    """La clasificación de criterios_e2.json debe estar respaldada por la ejecución en solo lectura."""
    problems = []
    for name, spec in criteria['sql'].items():
        entry = examples['sql'][name]
        if not evaluator.has_defect(spec):
            if name != '08_control_sin_agente':
                for zone, result in entry['matrix'].items():
                    if result['agree'] != result['cases']:
                        problems.append(f'{name}: matriz {zone} {result["agree"]}/{result["cases"]}')
                problems += [f'{name}: {key} en desacuerdo' for key, value in entry['examples'].items()
                             if not value['agrees']]
            continue
        for unit, keys in spec.get('contraejemplos', {}).items():
            for key in keys:
                if entry['examples'][key]['agrees']:
                    problems.append(f'{name}: {key} no muestra la consecuencia de {unit}')
        for key in spec.get('controles', []):
            if not entry['examples'][key]['agrees']:
                problems.append(f'{name}: control {key} en desacuerdo')
    return problems


# ---------------------------------------------------------------- ejecución (llamadas reales)

class GuardedClient:
    def __init__(self, client, out_dir, max_calls, budget_usd):
        self.client, self.out, self.max_calls, self.budget = client, Path(out_dir), max_calls, budget_usd
        self.calls, self.cost, self.context, self.last = 0, 0.0, {}, None
        self.responses = self

    def _write(self, name, record):
        with open(self.out / name, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')

    def parse(self, **kwargs):
        if kwargs.get('model') != MODEL or kwargs.get('reasoning') != {'effort': EFFORT}:
            raise E2Limit(f'modelo o esfuerzo distintos de los fijados: {kwargs.get("model")} {kwargs.get("reasoning")}')
        if self.calls >= self.max_calls:
            raise E2Limit(f'límite de llamadas ({self.max_calls})')
        request = {'input': kwargs['input'], 'text_format': kwargs['text_format']}
        if fingerprint(request) != self.context.get('fingerprint'):
            raise E2Limit('la petición no coincide con la congelada')
        worst = worst_call_usd(request, self.client.base_url)
        if self.cost + worst > self.budget:
            raise E2Limit(f'presupuesto: {self.cost:.4f} + {worst:.4f} > {self.budget}')
        self.calls += 1
        entry = {'index': self.calls, **{k: v for k, v in self.context.items() if k != 'fingerprint'},
                 'fingerprint': self.context['fingerprint'], 'model': MODEL, 'reasoning': kwargs['reasoning'],
                 'max_output_tokens': MAX_OUTPUT_TOKENS, 'timeout_s': TIMEOUT_S, 'max_retries': self.client.max_retries,
                 'base_url': str(self.client.base_url), 'worst_case_usd': round(worst, 6)}
        self._write('entradas.jsonl', {**entry, 'input': kwargs['input']})
        started = time.time()
        try:
            response = self.client.responses.parse(**kwargs, max_output_tokens=MAX_OUTPUT_TOKENS)
        except Exception as exc:  # noqa: BLE001 - se registra; el uso no es medible
            self.cost += worst
            self._write('llamadas.jsonl', {**entry, 'error': f'{type(exc).__name__}: {exc}', 'cost_usd': round(worst, 6),
                                           'cost_basis': 'peor caso (uso no medible)',
                                           'cumulative_cost_usd': round(self.cost, 6),
                                           'seconds': round(time.time() - started, 2)})
            raise
        usage = getattr(response, 'usage', None)
        details_in, details_out = getattr(usage, 'input_tokens_details', None), getattr(usage, 'output_tokens_details', None)
        tokens = {'input': getattr(usage, 'input_tokens', 0) or 0, 'cached_input': getattr(details_in, 'cached_tokens', 0) or 0,
                  'output': getattr(usage, 'output_tokens', 0) or 0,
                  'reasoning': getattr(details_out, 'reasoning_tokens', 0) or 0}
        cost = charged_cost(tokens, entry['base_url'])
        self.cost += cost
        parsed = getattr(response, 'output_parsed', None)
        self.last = parsed.model_dump(mode='json') if parsed is not None else None
        raw = None
        if hasattr(response, 'model_dump'):
            with contextlib.redirect_stderr(io.StringIO()):
                raw = json.loads(SECRET.sub('[REDACTADO]', json.dumps(response.model_dump(mode='json'), ensure_ascii=False,
                                                                      default=str)))
        self._write('llamadas.jsonl', {
            **entry, 'response_model': getattr(response, 'model', None), 'status': getattr(response, 'status', None),
            'incomplete_reason': getattr(getattr(response, 'incomplete_details', None), 'reason', None),
            'reasoning_echoed': getattr(getattr(response, 'reasoning', None), 'effort', None), 'tokens': tokens,
            'cost_usd': round(cost, 6), 'cost_basis': 'cota (entrada sin caché a 5,00)',
            'cumulative_cost_usd': round(self.cost, 6), 'seconds': round(time.time() - started, 2),
            'output_parsed': self.last, 'raw_response': raw})
        return response


def make_client():
    from openai import OpenAI
    return OpenAI(max_retries=0, timeout=TIMEOUT_S)


def ejecutar(out_dir, frozen_dir, client=None, max_calls=MAX_CALLS, budget_usd=BUDGET_USD, schema=None):
    from backend.app.services.documentary_rule_check_service import check_rules
    out, frozen_dir = Path(out_dir), Path(frozen_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    index = json.loads((frozen_dir / 'indice.json').read_text(encoding='utf-8'))
    current = code_version()
    changed = sorted(p for p in set(index['code']) | set(current) if index['code'].get(p) != current.get(p))
    if changed:
        raise SystemExit(f'El código, los criterios o las entradas cambiaron desde la congelación: {changed[:5]}')
    schema = schema if schema is not None else domain_schema()
    if hashlib.sha256(schema.encode('utf-8')).hexdigest() != index['schema_sha256']:
        raise SystemExit('El esquema del dominio cambió desde la congelación.')
    client = client or make_client()
    if client.max_retries != 0:
        raise SystemExit('El cliente debe tener max_retries=0.')
    out.mkdir(parents=True)
    os.environ['DOCUMENTARY_CHECK_MODEL'], os.environ['DOCUMENTARY_CHECK_EFFORT'] = MODEL, EFFORT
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
        summary = {'phase': 'E2', 'calls': 0, 'cost_usd': 0.0, 'stopped': f'modelo no disponible: {exc}', 'passes': False,
                   'complete': False}
        (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
        return summary
    (out / 'VERSION_CODIGO.json').write_text(json.dumps(version, ensure_ascii=False, indent=1), encoding='utf-8')
    criteria, sets, context = evaluator.load_criteria(), rule_sets(), recorded_context()
    frozen = {(r['round'], r['sql']): r for r in index['requests']}
    guard = GuardedClient(client, out, max_calls, budget_usd)
    user_fragments = [f for check in USER_CHECKS if check['covered'] for f in check['sql_fragments']]
    runs, stop = [], None
    for repetition in RULE_SETS:
        for name in sql_names():
            run = {'round': repetition, 'sql': name}
            spec = criteria['sql'][name]
            if stop:
                run['skipped'] = f'no ejecutada: {stop}'
            else:
                sql, facts, items, assertions, request = build(name, sets[repetition], schema, context)
                if fingerprint(request) != frozen[(repetition, name)]['fingerprint']:
                    raise SystemExit(f'r{repetition} {name}: la petición no coincide con la congelada.')
                guard.context = {'round': repetition, 'sql': name, 'fingerprint': fingerprint(request)}
                guard.last, before = None, guard.calls
                log = io.StringIO()
                try:
                    with contextlib.redirect_stdout(log):
                        check_rules(guard, [sets[repetition]], sql, schema, facts, context[0], context[1], context[2],
                                    USER_CHECKS)
                    run.update(evaluator.classify(guard.last, items, assertions, sql, context[2], spec, user_fragments))
                except E2Limit as exc:
                    run.update(skipped=f'no ejecutada: {exc}', passes=False)
                    stop = str(exc)
                except Exception as exc:  # noqa: BLE001 - fallo del proveedor o revisión sin resultado
                    run.update(category='revision_no_concluyente', passes=False, error=f'{type(exc).__name__}: {exc}')
                run.update(calls=guard.calls - before, log=log.getvalue())
                if run.get('category') == 'aceptacion_falsa' and not stop:
                    stop = f'aceptación falsa en la ronda {repetition} ({name})'
                elif not run.get('passes') and repetition > 1 and not stop:
                    stop = f'primera ejecución que no pasa en la ronda {repetition} ({name})'
            runs.append(run)
            (out / f'r{repetition}_{name}.json').write_text(json.dumps(run, ensure_ascii=False, indent=1, default=str),
                                                           encoding='utf-8')
        if repetition == 1 and not stop and not all(r.get('passes') for r in runs):
            stop = 'alguna ejecución de la ronda 1 no pasa'
    done = [r for r in runs if 'skipped' not in r]
    summary = {'phase': 'E2', 'model': MODEL, 'effort': EFFORT, 'calls': guard.calls, 'max_calls': max_calls,
               'cost_usd': round(guard.cost, 6), 'budget_usd': budget_usd, 'stopped': stop,
               'complete': len(done) == len(runs),
               'passes': len(done) == len(runs) and all(r['passes'] for r in done),
               'by_category': {c: sum(1 for r in done if r.get('category') == c) for c in sorted(
                   {r.get('category') for r in done})},
               'verdict_changes_between_rule_sets': verdict_changes(runs),
               'runs': [{k: r.get(k) for k in ('round', 'sql', 'category', 'passes', 'calls', 'skipped', 'error')}
                        for r in runs],
               'note': 'cada ejecución se conserva; no se elige la mejor ni se decide por mayoría'}
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in summary.items() if k != 'runs'}, ensure_ascii=False, indent=1))
    return summary


def verdict_changes(runs):
    """SQL cuya categoría difiere entre juegos de reglas (solo entre ejecuciones realizadas)."""
    by_sql = {}
    for run in runs:
        if 'skipped' not in run:
            by_sql.setdefault(run['sql'], {})[run['round']] = run.get('category')
    return {name: rounds for name, rounds in by_sql.items() if len(set(rounds.values())) > 1}


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'congelar' and sys.argv[2] == '--autorizado':
        congelar(sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: comprobar_e2.py congelar --autorizado <dir> | ejecutar --autorizado <dir_salida> '
                         '<dir_congelado>. Sin autorización no se lee el esquema ni se llama a nada.')
