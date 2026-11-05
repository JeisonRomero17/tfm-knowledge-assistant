"""E2 (versión 2, NO EJECUTADA): comprobación por regla con las reglas extraídas automáticamente en E1-R1.

Corrección tras la ejecución 1 (fallida, `ejecucion/`, con el arnés de `ejecucion/base_arnes/`): el arnés ya
no prepara las entradas del revisor. Recorre producción: `validate_sql_semantics` con la pregunta completa del
registro real 0d0961024c71 (E6), su contexto de dependencias, la revisión de predicados y la decisión de orden
registradas. Producción lee el alcance, pasa a `validate_sql_operation` el esquema del dominio que corresponde
(`get_domain_schema`, dict), calcula los hechos, obtiene las estructuras y reglas de TODAS las páginas de la
evidencia (524330 v6, 98518 v3, 524322 v2) y llama a `check_rules`. El arnés intercepta esa llamada y guarda
sus argumentos exactos; la llamada real usa esos mismos argumentos con la función de producción.

Para llegar ahí sin LLM, la revisión de criterios del usuario y la de operación se sustituyen por respuestas
fijas (stub; nunca se envían a nadie): criterios population y priority cubiertos con su línea del SQL; operación
sin incidencias. No forman parte de la petición del revisor documental; la revisión de criterios solo aporta
los fragmentos del usuario que `decide` usa en la exhaustividad (resueltos por producción).

Reglas: el almacén de producción se sustituye por uno en memoria con la estructura de cada página (HTML
congelado en E1-R1) y, en la ronda r, la extracción r de E1-R1 de cada página, con su clave de caché de
producción. Si producción pidiera una extracción, el stub falla: no hay llamadas de extracción.

Diseño, parada y límites: 13 SQL × 3 rondas = 39 llamadas (ronda r = repetición r de E1-R1); aceptación falsa
→ parada inmediata; fallo en la ronda 1 → al terminarla; rondas 2-3 → primer fallo; límite → inmediata.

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
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
R18 = HERE.parent
E1R1 = R18 / 'e1' / 'repeticion_1'
RECONSTRUCTION = R18.parent / 'revision_15' / 'herramientas' / 'reconstruccion_0d0961024c71.py'

_spec = importlib.util.spec_from_file_location('evaluar_e2', HERE / 'evaluar_e2.py')
evaluator = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(evaluator)

MODEL = 'gpt-6.1-sol'
EFFORT = 'medium'
DOMAIN = 'cobalto'
ROUNDS = (1, 2, 3)
PAGES = {'524330': ('v6', 6), '98518': ('98518_v3', 3), '524322': ('524322_v2', 2)}
MAX_CALLS = len(ROUNDS) * 13  # 39: una comprobación por SQL y ronda, sin correcciones
MAX_OUTPUT_TOKENS = 32_000
TIMEOUT_S = 300
BUDGET_USD = 8.00
INPUT_MARGIN_TOKENS = 2_000
PRICE = {'input': 2.00, 'cached_input': 0.10, 'cache_write_30m': 2.50, 'cache_write_12h': 5.00, 'output': 10.00}
UNCACHED_INPUT_RATE = max(PRICE['input'], PRICE['cache_write_30m'], PRICE['cache_write_12h'])
REGIONAL_UPLIFT = 1.10
SECRET = re.compile(r'sk-[A-Za-z0-9_\-]{8,}')
ENV = {'DOCUMENTARY_EXTRACTION_MODEL': MODEL, 'DOCUMENTARY_EXTRACTION_EFFORT': EFFORT,
       'DOCUMENTARY_CHECK_MODEL': MODEL, 'DOCUMENTARY_CHECK_EFFORT': EFFORT}


class E2Limit(RuntimeError):
    pass


class E2InputError(SystemExit):
    """Las entradas que produce el recorrido de producción no son utilizables (p. ej. esquema de tipo incorrecto)."""


class _Captured(BaseException):
    """Detiene producción justo en check_rules (BaseException: no la captura ningún except Exception)."""

    def __init__(self, arguments):
        super().__init__('check_rules interceptado')
        self.arguments = arguments


def sql_names():
    return sorted(p.stem for p in (HERE / 'sql').glob('*.sql'))


def lf_sha256(path):
    return hashlib.sha256(Path(path).read_bytes().decode('utf-8').replace('\r\n', '\n').encode('utf-8')).hexdigest()


def code_version():
    files = {p for p in ROOT.glob('backend/app/**/*.py') if '__pycache__' not in p.parts and ' OLD' not in p.name}
    files |= {HERE / name for name in ('comprobar_e2.py', 'evaluar_e2.py', 'criterios_e2.json', 'contraejemplos_e2.json')}
    files |= set((HERE / 'sql').glob('*.sql'))
    files |= {E1R1 / 'salida' / 'llamadas.jsonl', RECONSTRUCTION}
    files |= {E1R1 / 'congelado' / f'{name}.html' for name, _ in PAGES.values()}
    return {Path(p).resolve().relative_to(ROOT).as_posix(): lf_sha256(p) for p in sorted(files)}


def read_sql(name):
    return (HERE / 'sql' / f'{name}.sql').read_text(encoding='utf-8').rstrip('\n')


# ---------------------------------------------------------------- reglas de E1-R1 (almacén en memoria)

def structures():
    from backend.app.services.confluence_structure_service import structure_from_storage
    return {page: structure_from_storage((E1R1 / 'congelado' / f'{name}.html').read_text(encoding='utf-8'), page, version)
            for page, (name, version) in PAGES.items()}


def rule_sets():
    """{ronda: {página: reglas}}: la extracción aceptada de cada página en esa repetición de E1-R1."""
    import backend.app.services.documentary_rule_service as drs
    found = structures()
    calls = [json.loads(line) for line in (E1R1 / 'salida' / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    out = {}
    for repetition in ROUNDS:
        out[repetition] = {}
        for page, (name, _) in PAGES.items():
            run = json.loads((E1R1 / 'salida' / f'rep{repetition}_{name}.json').read_text(encoding='utf-8'))
            assert run['passes'], (repetition, name)
            accepted = [c for c in calls if c['entry'] == name and c['repetition'] == repetition][-1]
            extraction = drs.RuleExtraction.model_validate(accepted['output_parsed'])
            assert drs.validate_extraction(extraction, found[page]) == []
            out[repetition][page] = drs.assemble(extraction, found[page], drs.rules_key(found[page], MODEL))
    return out


class MemoryStore:
    """Mismo contrato que el almacén de producción (_DefaultStore): get, save, structures."""

    def __init__(self, found, rules):
        self.found, self.data = found, {json.dumps(r['key'], sort_keys=True): r for r in rules.values()}

    def get(self, key):
        return self.data.get(json.dumps(key, sort_keys=True))

    def save(self, key, rules):
        raise AssertionError('producción pidió una extracción nueva: E2 no la admite')

    def structures(self, page_id):
        structure = self.found.get(str(page_id))
        return [(structure['version'], structure['storage_sha256'], structure)] if structure else []


# ---------------------------------------------------------------- recorrido de producción hasta check_rules

def recorded():
    spec = importlib.util.spec_from_file_location('reconstruccion', RECONSTRUCTION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    by, question, context = module.recorded()
    return {'question': question, 'dependency_context': context,
            'predicate_reviews': by['SQL PREDICATE REVIEW'][0]['json'], 'ordering': by['SQL ORDERING DECISION'][0]['json']}


def _line_ref(sql, code):
    from backend.app.services.sql_semantic_validator_service import sql_candidate
    number = next(n for n, text in enumerate(sql.split('\n'), start=1) if code in text)
    return {'candidate_id': sql_candidate(sql)['sql_candidate_id'], 'line_from': number, 'line_to': number, 'code': code}


USER_CODE = {'population': 'FROM support.cases c', 'priority': "c.priority = 'HIGH'"}


class StubReviews:
    """Revisiones previas de producción sin LLM; cualquier otra llamada es un error."""

    def __init__(self, sql):
        self.sql, self.formats = sql, []
        self.responses = SimpleNamespace(parse=self.parse)

    def parse(self, **kwargs):
        name = getattr(kwargs['text_format'], '__name__', '')
        self.formats.append(name)
        if name == 'SQLCriteriaReview':
            contract = json.loads(kwargs['input'][1]['content'].split('\n', 1)[1])
            data = {'checks': [{'key': key, 'covered': True, 'sql_lines': [_line_ref(self.sql, USER_CODE[key])],
                                'reason': 'stub del arnés E2'} for key in contract['all_required_criteria']]}
        elif name == 'SQLOperationReview':
            data = {'errors': [], 'valid': True}
        else:
            raise AssertionError(f'llamada no prevista en la preparación de E2: {name}')
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))


def production_inputs(name, repetition, sets=None, found=None, context=None):
    """Argumentos exactos con los que producción llama a check_rules para este SQL y ronda."""
    import backend.app.services.documentary_rule_service as drs
    import backend.app.services.sql_semantic_validator_service as vm
    sets, found, context = sets or rule_sets(), found or structures(), context or recorded()
    sql = read_sql(name)
    stub = StubReviews(sql)
    generator = SimpleNamespace(client=stub, model='stub-sin-llamada')

    def capture(*args, **kwargs):
        names = ('client', 'rule_sets', 'sql', 'schema', 'facts', 'current_question', 'criteria', 'keys',
                 'criterion_checks')
        raise _Captured(dict(zip(names, args)) | kwargs)
    log = io.StringIO()
    with patch.dict(os.environ, ENV), patch.object(drs, 'STORE', MemoryStore(found, sets[repetition])), \
            patch.object(vm, 'check_rules', capture), contextlib.redirect_stdout(log):
        try:
            vm.validate_sql_semantics(generator, context['question'], DOMAIN, sql, context['dependency_context'],
                                      documentary_predicate_reviews=context['predicate_reviews'],
                                      ordering_decision=context['ordering'])
        except _Captured as captured:
            arguments = captured.arguments
        except Exception as exc:  # noqa: BLE001 - producción no pudo preparar la comprobación
            raise E2InputError(f'{name}: el recorrido de producción falló antes de la comprobación por regla: '
                               f'{type(exc).__name__}: {exc}') from exc
        else:
            raise E2InputError(f'{name}: producción no llegó a la comprobación por regla')
    arguments.pop('client')
    arguments['criterion_checks'] = list(arguments.get('criterion_checks') or [])
    validate_inputs(name, arguments)
    return arguments, stub.formats


def validate_inputs(name, arguments):
    """Rechaza entradas que no son las que necesita el revisor: el fallo de la ejecución 1 (esquema de texto,
    hechos temporales y de agrupación degradados por un error de tipo)."""
    schema, facts = arguments['schema'], arguments['facts']
    if not isinstance(schema, dict) or not schema.get('tables'):
        raise E2InputError(f'{name}: esquema de tipo incorrecto ({type(schema).__name__}); se espera el dict del dominio')
    temporal, grouping = facts.get('temporal_context') or {}, facts.get('grouping_identity') or {}
    if temporal.get('status') == 'unknown' or not temporal.get('current_time_functions'):
        raise E2InputError(f'{name}: temporal_context no resuelto: {temporal.get("reason")}')
    if grouping.get('status') == 'unknown' and 'object has no attribute' in str(grouping.get('reason')):
        raise E2InputError(f'{name}: grouping_identity degradado por un error de tipo: {grouping.get("reason")}')
    pages = sorted(rule_set['key']['page_id'] for rule_set in arguments['rule_sets'])
    if pages != sorted(PAGES):
        raise E2InputError(f'{name}: páginas de las reglas {pages}; la evidencia registrada tiene {sorted(PAGES)}')


def build(name, repetition, sets=None, found=None, context=None):
    from backend.app.services.documentary_rule_check_service import build_check_request
    arguments, formats = production_inputs(name, repetition, sets, found, context)
    items, assertions, request = build_check_request(arguments['rule_sets'], arguments['sql'], arguments['schema'],
                                                     arguments['facts'], arguments['current_question'],
                                                     arguments['criteria'])
    return arguments, items, assertions, request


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


def schema_sha256(schema):
    return hashlib.sha256(json.dumps(schema, ensure_ascii=False, sort_keys=True, default=str).encode('utf-8')).hexdigest()


def representation(rule_set):
    by_id = {rule['id']: rule for rule in rule_set['rules']}
    return {unit: {'kind': rule['kind'], 'group': rule['units'],
                   'exception_of': sorted(by_id[t]['units'][0] for t in rule['exception_of'] if t in by_id)}
            for rule in rule_set['rules'] for unit in rule['units']}


def differences(sets, criteria):
    """Unidades de cualquier página representadas de forma distinta entre rondas y SQL en que intervienen."""
    out = []
    for page in PAGES:
        views = {r: representation(sets[r][page]) for r in ROUNDS}
        for unit in views[ROUNDS[0]]:
            variants = {r: views[r].get(unit) for r in ROUNDS}
            if len({json.dumps(v, sort_keys=True) for v in variants.values()}) == 1:
                continue
            roles = {n: ('defecto' if page == '524330' and unit in s['defect_units'] else
                         'consecuencia' if page == '524330' and unit in s['consequence_units'] else None)
                     for n, s in criteria['sql'].items()}
            out.append({'page': page, 'unit': unit, 'variants': variants,
                        'detection_sensitive': sorted(n for n, r in roles.items() if r),
                        'false_negation_sensitive': sorted(n for n, s in criteria['sql'].items()
                                                           if not evaluator.has_defect(s))})
    return out


def classification_problems(criteria, examples):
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


# ---------------------------------------------------------------- congelación (sin LLM)

def congelar(out_dir):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    criteria = evaluator.load_criteria()
    names = sql_names()
    if sorted(criteria['sql']) != names or len(names) != 13:
        raise SystemExit(f'Los SQL no coinciden con criterios_e2.json: {names}')
    problems = classification_problems(criteria, json.loads((HERE / 'contraejemplos_e2.json').read_text(encoding='utf-8')))
    if problems:
        raise SystemExit(f'La clasificación ejecutada no respalda los criterios: {problems[:5]}')
    sets, found, context = rule_sets(), structures(), recorded()
    built = {(r, n): build(n, r, sets, found, context) for r in ROUNDS for n in names}  # valida antes de escribir
    out.mkdir(parents=True, exist_ok=True)
    requests, schema = [], None
    for (repetition, name), (arguments, items, assertions, request) in built.items():
        schema = arguments['schema']
        requests.append({'round': repetition, 'sql': name, 'fingerprint': fingerprint(request),
                         'input_token_bound': input_bound(request),
                         'worst_case_usd': round(worst_call_usd(request, 'https://api.openai.com/v1/'), 6),
                         'rules': len(items), 'exhaustive_assertions': len(assertions),
                         'pages': sorted({i['page'] for i in items}),
                         'user_fragments': [f for c in arguments['criterion_checks'] if c.get('covered')
                                            for f in c.get('sql_fragments') or []],
                         'temporal_context_ok': True, 'grouping_identity': arguments['facts']['grouping_identity'].get('status')})
        (out / f'peticion_r{repetition}_{name}.json').write_text(json.dumps(describe(request), ensure_ascii=False, indent=1),
                                                                encoding='utf-8')
    (out / 'esquema.json').write_text(json.dumps(schema, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    (out / 'diferencias_e1r1.json').write_text(json.dumps(differences(sets, criteria), ensure_ascii=False, indent=1),
                                               encoding='utf-8')
    index = {'code': code_version(), 'model': MODEL, 'effort': EFFORT, 'schema_sha256': schema_sha256(schema),
             'pages': PAGES, 'requests': requests,
             'worst_case_total_usd': round(sum(r['worst_case_usd'] for r in requests), 4)}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'requests': len(requests), 'worst_case_total_usd': index['worst_case_total_usd'],
                      'worst_case_per_call': [min(r['worst_case_usd'] for r in requests),
                                              max(r['worst_case_usd'] for r in requests)],
                      'rules_per_request': sorted({r['rules'] for r in requests})}, ensure_ascii=False))
    return index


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
        entry = {'index': self.calls, **self.context, 'model': MODEL, 'reasoning': kwargs['reasoning'],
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


def ejecutar(out_dir, frozen_dir, client=None, max_calls=MAX_CALLS, budget_usd=BUDGET_USD):
    from backend.app.services.documentary_rule_check_service import check_rules
    out, frozen_dir = Path(out_dir), Path(frozen_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    index = json.loads((frozen_dir / 'indice.json').read_text(encoding='utf-8'))
    current = code_version()
    changed = sorted(p for p in set(index['code']) | set(current) if index['code'].get(p) != current.get(p))
    if changed:
        raise SystemExit(f'El código, los criterios o las entradas cambiaron desde la congelación: {changed[:5]}')
    sets, found, context, criteria = rule_sets(), structures(), recorded(), evaluator.load_criteria()
    first, *_ = build(sql_names()[0], ROUNDS[0], sets, found, context)
    if schema_sha256(first['schema']) != index['schema_sha256']:
        raise SystemExit('El esquema del dominio cambió desde la congelación.')
    client = client or make_client()
    if client.max_retries != 0:
        raise SystemExit('El cliente debe tener max_retries=0.')
    out.mkdir(parents=True)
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
    frozen = {(r['round'], r['sql']): r for r in index['requests']}
    guard = GuardedClient(client, out, max_calls, budget_usd)
    runs, stop = [], None
    for repetition in ROUNDS:
        for name in sql_names():
            run = {'round': repetition, 'sql': name}
            spec = criteria['sql'][name]
            if stop:
                run['skipped'] = f'no ejecutada: {stop}'
            else:
                arguments, items, assertions, request = build(name, repetition, sets, found, context)
                if fingerprint(request) != frozen[(repetition, name)]['fingerprint']:
                    raise SystemExit(f'r{repetition} {name}: la petición no coincide con la congelada.')
                guard.context = {'round': repetition, 'sql': name, 'fingerprint': fingerprint(request)}
                guard.last, before = None, guard.calls
                user_fragments = [f for c in arguments['criterion_checks'] if c.get('covered')
                                  for f in c.get('sql_fragments') or []]
                log = io.StringIO()
                try:
                    with patch.dict(os.environ, ENV), contextlib.redirect_stdout(log):
                        check_rules(guard, **arguments)
                    run.update(evaluator.classify(guard.last, items, assertions, arguments['sql'], arguments['keys'],
                                                  spec, user_fragments))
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
               'by_category': {c: sum(1 for r in done if r.get('category') == c)
                               for c in sorted({r.get('category') for r in done})},
               'verdict_changes_between_rounds': verdict_changes(runs),
               'runs': [{k: r.get(k) for k in ('round', 'sql', 'category', 'passes', 'calls', 'skipped', 'error')}
                        for r in runs],
               'note': 'cada ejecución se conserva; no se elige la mejor ni se decide por mayoría'}
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in summary.items() if k != 'runs'}, ensure_ascii=False, indent=1))
    return summary


def verdict_changes(runs):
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
