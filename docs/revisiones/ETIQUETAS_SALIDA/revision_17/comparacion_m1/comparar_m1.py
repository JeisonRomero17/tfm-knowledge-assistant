"""Comparación M1 (NO EJECUTADA): revisor con reasoning.effort=medium sobre las entradas grabadas.

Único cambio experimental: este arnés añade `reasoning={'effort': 'medium'}` y `max_output_tokens`
a las llamadas del revisor (`SQLCriteriaReview` y la revisión de la operación) solo en su propio
proceso. El modelo, los prompts, los contratos, el código de producción y los cinco SQL no cambian:
el recorrido es el de la fase 1 del piloto (`SQLService._execute_checked`).

Pasos:
- `congelar <dir>` (sin llamadas al proveedor: Responses.parse se sustituye por un revisor simulado
  que solo sirve para llegar a cada llamada): registra la petición exacta que producción construye
  para cada SQL y llamada (modelo, input, formato y su esquema), con su sha256 y la versión del
  código, y la contrasta con las entradas reales grabadas en `ejecucion_6` (SQL 1 y 2). La huella
  de la revisión de la operación excluye `criterion_checks`, que es la salida de la revisión de
  criterios de la misma ejecución y por eso no puede congelarse; se registra en cada llamada.
- `comparar --autorizado <dir>`: 3 repeticiones independientes por SQL, en rondas (las 5 SQL de la
  repetición 1, luego la 2 y la 3). No se detiene ante un fallo: cada resultado se conserva por
  separado, sin elegir el mejor ni decidir por mayoría.

Límites que este arnés hace cumplir antes de cada llamada:
- como mucho MAX_CALLS llamadas;
- solo formatos del revisor y solo peticiones idénticas a las congeladas (si no coinciden, no se
  llama y se registra);
- presupuesto: no se llama si el gasto medido más el peor caso de la llamada (272 k de entrada,
  MAX_OUTPUT_TOKENS de salida incluido el razonamiento) superaría BUDGET_USD. Una llamada que falla
  después de enviarse se imputa a su peor caso, porque su uso no se puede medir;
- sin reintentos de transporte (max_retries=0) y sin repeticiones automáticas.
Al modelo solo llega lo que construye producción: ni los veredictos esperados, ni los motivos
esperados, ni la referencia independiente, ni el nombre de los SQL.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> congelar <dir_congelado>
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> comparar --autorizado <dir_salida>
Sin --autorizado no se hace ninguna llamada.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
PILOT_DIR = HERE.parents[1] / 'revision_16' / 'piloto'
FROZEN_DIR = HERE / 'entradas_congeladas'
RECORDED_E6 = PILOT_DIR / 'ejecucion_6' / 'entradas.jsonl'

spec = importlib.util.spec_from_file_location('piloto', PILOT_DIR / 'piloto.py')
piloto = importlib.util.module_from_spec(spec)
spec.loader.exec_module(piloto)

EFFORT = 'medium'
REPETITIONS = 3
REVIEWS_PER_SQL = 2  # revisión de criterios + revisión de la operación
MAX_CALLS = len(piloto.ORDER) * REPETITIONS * REVIEWS_PER_SQL  # 30
MAX_OUTPUT_TOKENS = 32_000  # salida visible + razonamiento (la API lo aplica a ambos)
BUDGET_USD = 2.20  # gasto estimado 0,87-1,69 + reserva del peor caso de la última llamada (0,348)
REVIEW_FORMATS = ('SQLCriteriaReview', 'AuthorizedDocumentaryOperationReview', 'OperationWithoutDocumentaryCriteria')

# Texto de la unidad que describe el defecto real de cada SQL incorrecto (el mismo que acredita
# piloto.grade). Fuera del modelo: solo clasifica las negaciones después de la llamada.
TARGET_TEXTS = {'1_correcta': (), '2_regla_temporal': ('la fecha de cierre es posterior al instante de referencia',),
                '3_zona_horaria': ('se interpretan en UTC', 'se expresa en UTC'),
                '4_fusion_nombre': (), '5_sin_agente': ()}
# SQL cuyo WHERE y cálculo son idénticos al correcto salvo, como mucho, la línea del defecto (diff de
# sql/): una negación documental fuera del texto del defecto es falsa. En 3 (zona horaria) el
# defecto cambia todas las comparaciones de fechas, así que no se califica sola: revisión manual.
DOCUMENTARY_EQUAL_TO_CORRECT = {'1_correcta', '2_regla_temporal', '4_fusion_nombre', '5_sin_agente'}
REFERENCE_DEFECTS = (
    "Comportamiento documental sin evidencia verificable", "Aplicabilidad documental sin evidencia literal verificable",
    "Condición documental con referencia no verificable", "Evidencia documental no verificable",
    "Unidad documental implementada sin evidencia", "Negación documental sin evidencia SQL verificable",
    "Referencia no verificable en non_condition_refs", "Identidad agrupada sin evidencia",
    "Evidencia SQL no verificable de identidad", "Evidencia del revisor")
# Archivos cuya versión fija la comparación (contenido con LF).
CODE_GLOBS = ('backend/app/**/*.py', 'soporte_citas_sql.py', 'verificar_reconstruccion_0d0961024c71.py')
CODE_FILES = (PILOT_DIR / 'piloto.py', HERE.parents[1] / 'revision_15' / 'herramientas' / 'reconstruccion_0d0961024c71.py',
              HERE / 'comparar_m1.py')


class ComparisonLimit(RuntimeError):
    pass


class InputMismatch(RuntimeError):
    pass


def lf_sha256(path):
    return hashlib.sha256(Path(path).read_bytes().decode('utf-8').replace('\r\n', '\n').encode('utf-8')).hexdigest()


def code_version():
    files = sorted({p for pattern in CODE_GLOBS for p in ROOT.glob(pattern)
                    if '__pycache__' not in p.parts and ' OLD' not in p.name and 'backup' not in p.name}
                   | {Path(p).resolve() for p in CODE_FILES})
    return {Path(p).resolve().relative_to(ROOT).as_posix(): lf_sha256(p) for p in files}


def request_of(kwargs):
    """Petición que construye producción, sin los parámetros que añade este arnés."""
    text_format = kwargs.get('text_format')
    extra = sorted(set(kwargs) - {'model', 'input', 'text_format'})
    return {'model': kwargs.get('model'), 'input': kwargs.get('input'),
            'text_format': getattr(text_format, '__name__', str(text_format)),
            'schema': text_format.model_json_schema() if hasattr(text_format, 'model_json_schema') else None,
            'other_kwargs': extra}


# La revisión de la operación recibe en su contrato `criterion_checks`, la salida de la revisión de
# criterios de la MISMA ejecución (comprobado contra ejecucion_6: es la única diferencia). Con el
# esfuerzo aplicado a ambas llamadas no puede congelarse: se excluye de la huella y se registra; todo
# lo demás de la petición debe ser idéntico.
CONTRACT_MARK = '{"documentary_criterion_keys'
DEPENDENT_FIELD = 'criterion_checks'
DEPENDENT_PLACEHOLDER = '<salida de la revisión de criterios de esta ejecución>'


def fixed_part(request):
    """La petición sin la parte que depende de la llamada anterior (solo en la revisión de la operación)."""
    if request['text_format'] == 'SQLCriteriaReview':
        return request
    messages = [dict(message) for message in request['input'] or []]
    found = [i for i, message in enumerate(messages) if CONTRACT_MARK in str(message.get('content', ''))]
    if len(found) != 1 or str(messages[found[0]]['content']).count(CONTRACT_MARK) != 1:
        raise InputMismatch('no se localiza un único contrato de operación en la petición')
    content = messages[found[0]]['content']
    start = content.index(CONTRACT_MARK)
    contract, end = json.JSONDecoder().raw_decode(content[start:])
    if DEPENDENT_FIELD not in contract:
        raise InputMismatch(f'el contrato de operación no contiene {DEPENDENT_FIELD}')
    contract[DEPENDENT_FIELD] = DEPENDENT_PLACEHOLDER
    messages[found[0]]['content'] = (content[:start] + json.dumps(contract, ensure_ascii=False)
                                     + content[start + end:])
    return {**request, 'input': messages}


def fingerprint(request):
    return hashlib.sha256(json.dumps(fixed_part(request), ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def dependent_part(request):
    """`criterion_checks` recibido por la revisión de la operación (None en la de criterios)."""
    if request['text_format'] == 'SQLCriteriaReview':
        return None
    content = next(str(m['content']) for m in request['input'] if CONTRACT_MARK in str(m.get('content', '')))
    return json.JSONDecoder().raw_decode(content[content.index(CONTRACT_MARK):])[0][DEPENDENT_FIELD]


def worst_call_usd(base_url):
    return piloto.uplift_for(base_url) * (piloto.MAX_INPUT_TOKENS * piloto.PRICE['input']
                                          + MAX_OUTPUT_TOKENS * piloto.PRICE['output']) / 1_000_000


def _review(service, name, by, step_query, context):
    """Una revisión de producción del SQL `name` (el mismo recorrido que la fase 1 del piloto)."""
    sql = (piloto.SQL_DIR / f'{name}.sql').read_text(encoding='utf-8').rstrip('\n')
    generation = piloto._replay_module().generation(sql, by)
    log = io.StringIO()
    accepted, error, execution = False, None, None
    with contextlib.redirect_stdout(log):
        try:
            execution = service._execute_checked(generation=generation, question=step_query, domain='cobalto',
                                                 dependency_context=context)
            accepted = True
        except (ComparisonLimit, InputMismatch) as exc:
            error = f'{type(exc).__name__}: {exc}'
        except Exception as exc:  # noqa: BLE001 - rechazo o fallo, se registra
            error = f'{type(exc).__name__}: {exc}'
    return sql, accepted, error, execution, log.getvalue()


# ---------------------------------------------------------------- congelar (sin proveedor)

def _simulated_reply(kwargs):
    """Revisor simulado: solo permite que producción llegue a cada llamada para registrarla."""
    import backend.app.services.sql_semantic_validator_service as vm
    from soporte_citas_sql import validating
    from verificar_reconstruccion_0d0961024c71 import criteria_review, truthful_review
    sql = json.loads(kwargs['input'][-1]['content'])['sql']
    reply = criteria_review(sql) if kwargs['text_format'] is vm.SQLCriteriaReview else truthful_review(sql)
    return SimpleNamespace(output_parsed=validating(kwargs['text_format'], kwargs).model_validate(reply),
                           model='simulado', status='completed', incomplete_details=None, reasoning=None,
                           usage=SimpleNamespace(input_tokens=0, output_tokens=0,
                                                 input_tokens_details=SimpleNamespace(cached_tokens=0),
                                                 output_tokens_details=SimpleNamespace(reasoning_tokens=0)))


def congelar(out_dir, reply=_simulated_reply):
    # Cualquier llamada que escapara al simulador fallaría en local (load_dotenv no sobrescribe).
    previous = os.environ.get('OPENAI_BASE_URL')
    os.environ['OPENAI_BASE_URL'] = 'http://127.0.0.1:9/v1'
    os.environ.setdefault('OPENAI_API_KEY', 'sk-congelar-sin-red')
    try:
        return _congelar(out_dir, reply)
    finally:
        if previous is None:
            os.environ.pop('OPENAI_BASE_URL', None)
        else:
            os.environ['OPENAI_BASE_URL'] = previous


def _congelar(out_dir, reply):
    from openai.resources.responses import Responses
    from backend.app.services import sql_service as sm
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    by, step_query, context = piloto._replay_module().recorded()
    captured, current = [], {}
    original = Responses.parse

    def parse(client_self, *args, **kwargs):
        current['call'] += 1
        request = request_of(kwargs)
        captured.append({'sql': current['sql'], 'call': current['call'], 'format': request['text_format'],
                         'sha256': fingerprint(request), 'request': request})
        return reply(kwargs)
    Responses.parse = parse
    try:
        with contextlib.ExitStack() as stack:
            from unittest.mock import patch
            # Congelar no ejecuta SQL: solo registra las peticiones del revisor.
            stack.enter_context(patch.object(sm, 'execute_read_only_sql', return_value={'rows': [], 'columns': []}))
            service = sm.SQLService()
            for name in piloto.ORDER:
                current.update(sql=name, call=0)
                _review(service, name, by, step_query, context)
    finally:
        Responses.parse = original
    with open(out / 'entradas_congeladas.jsonl', 'w', encoding='utf-8') as handle:
        for item in captured:
            handle.write(json.dumps(item, ensure_ascii=False) + '\n')
    contrast = contrast_with_recorded(captured)
    index = {'code': code_version(), 'requests': [{k: item[k] for k in ('sql', 'call', 'format', 'sha256')}
                                                  for item in captured], 'contraste_ejecucion_6': contrast}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'requests': len(captured), 'contraste_ejecucion_6': contrast}, ensure_ascii=False, indent=1))
    return index


def contrast_with_recorded(captured, recorded_path=RECORDED_E6):
    """Las entradas reales de ejecucion_6 (SQL 1 y 2, en orden) deben ser idénticas a las congeladas."""
    if not Path(recorded_path).exists():
        return {'available': False}
    recorded = [json.loads(line) for line in Path(recorded_path).read_text(encoding='utf-8').splitlines()]
    pairs = [item for item in captured if item['sql'] in ('1_correcta', '2_regla_temporal')]
    result = []
    for item, real in zip(pairs, recorded):
        real_request = {**item['request'], 'input': real['input']}
        result.append({'sql': item['sql'], 'call': item['call'], 'format_equal': item['format'] == real['format'],
                       'model_equal': item['request']['model'] == real['model'],
                       'input_equal': item['request']['input'] == real['input'],
                       'fixed_part_equal': fingerprint(item['request']) == fingerprint(real_request)})
    return {'available': True, 'compared': len(result),
            'all_fixed_parts_equal': len(result) == len(recorded) == len(pairs)
            and all(r['format_equal'] and r['model_equal'] and r['fixed_part_equal'] for r in result),
            'calls': result}


def load_frozen(frozen_dir=FROZEN_DIR):
    index = json.loads((Path(frozen_dir) / 'indice.json').read_text(encoding='utf-8'))
    return index, {(item['sql'], item['call']): item for item in index['requests']}


# ---------------------------------------------------------------- comparar (llamadas reales)

class Guard:
    """Cuenta, limita y registra cada responses.parse; añade solo el esfuerzo y el límite de salida."""

    def __init__(self, out_dir, frozen, max_calls=MAX_CALLS, budget_usd=BUDGET_USD):
        self.out_dir, self.frozen, self.max_calls, self.budget = Path(out_dir), frozen, max_calls, budget_usd
        self.calls, self.cost, self.records, self.context = 0, 0.0, [], {}

    def install(self):
        from openai.resources.responses import Responses
        original = Responses.parse
        guard = self

        def parse(client_self, *args, **kwargs):
            guard.context['call'] = guard.context.get('call', 0) + 1
            key = (guard.context.get('sql'), guard.context['call'])
            request = request_of(kwargs)
            entry = {'repetition': guard.context.get('repetition'), 'sql': key[0], 'call': key[1],
                     'format': request['text_format'], 'model': kwargs.get('model'),
                     'base_url': str(client_self._client.base_url)}
            if request['text_format'] not in REVIEW_FORMATS:
                raise ComparisonLimit(f'formato fuera del revisor: {request["text_format"]}')
            if {'reasoning', 'max_output_tokens'} & set(kwargs):
                raise ComparisonLimit('producción ya fija reasoning o max_output_tokens: la comparación no es válida')
            expected = guard.frozen.get(key)
            try:
                actual = fingerprint(request)
            except InputMismatch as exc:
                actual = f'sin huella: {exc}'
            if not expected or expected['sha256'] != actual:
                guard._finish({**entry, 'skipped': 'entrada distinta de la congelada', 'sha256': actual})
                raise InputMismatch(f'la petición {key} no coincide con la congelada; no se llama')
            if guard.calls >= guard.max_calls:
                guard._finish({**entry, 'skipped': f'límite de llamadas ({guard.max_calls})'})
                raise ComparisonLimit(f'límite de llamadas alcanzado ({guard.max_calls})')
            client_self._client.max_retries = 0
            worst = worst_call_usd(client_self._client.base_url)
            if guard.cost + worst > guard.budget:
                guard._finish({**entry, 'skipped': f'presupuesto: {guard.cost:.4f} + {worst:.4f} > {guard.budget}'})
                raise ComparisonLimit(f'la siguiente llamada podría superar el presupuesto ({guard.cost:.4f} + '
                                      f'{worst:.4f} > {guard.budget} USD)')
            guard.calls += 1
            sent = {**kwargs, 'reasoning': {'effort': EFFORT}, 'max_output_tokens': MAX_OUTPUT_TOKENS}
            entry.update(index=guard.calls, sha256=expected['sha256'], max_retries=client_self._client.max_retries,
                         dependent_criterion_checks=dependent_part(request),
                         reasoning_sent={'effort': EFFORT}, max_output_tokens=MAX_OUTPUT_TOKENS,
                         worst_case_usd=round(worst, 6))
            guard._write('entradas.jsonl', {**entry, 'input': kwargs.get('input')})
            started = time.time()
            try:
                response = original(client_self, *args, **sent)
            except Exception as exc:
                # Enviada pero sin uso medible: se imputa el peor caso para que la cota siga siendo cierta.
                guard.cost += worst
                guard._finish({**entry, 'error': f'{type(exc).__name__}: {exc}', 'seconds': round(time.time() - started, 2),
                               'cost_usd': round(worst, 6), 'cost_basis': 'peor caso (uso no medible)',
                               'cumulative_cost_usd': round(guard.cost, 6)})
                raise
            seconds = round(time.time() - started, 2)
            usage = getattr(response, 'usage', None)
            details_in = getattr(usage, 'input_tokens_details', None)
            details_out = getattr(usage, 'output_tokens_details', None)
            tokens = {'input': getattr(usage, 'input_tokens', 0) or 0,
                      'cached_input': getattr(details_in, 'cached_tokens', 0) or 0,
                      'output': getattr(usage, 'output_tokens', 0) or 0,
                      'reasoning': getattr(details_out, 'reasoning_tokens', 0) or 0}
            cost = piloto.uplift_for(entry['base_url']) * (
                (tokens['input'] - tokens['cached_input']) * piloto.PRICE['input']
                + tokens['cached_input'] * piloto.PRICE['cached_input'] + tokens['output'] * piloto.PRICE['output']) / 1e6
            guard.cost += cost
            echoed = getattr(getattr(response, 'reasoning', None), 'effort', None)
            incomplete = getattr(response, 'incomplete_details', None)
            parsed = getattr(response, 'output_parsed', None)
            guard._finish({**entry, 'response_model': getattr(response, 'model', None),
                           'status': getattr(response, 'status', None),
                           'incomplete_reason': getattr(incomplete, 'reason', None),
                           'reasoning_echoed': echoed, 'effort_echo_ok': echoed == EFFORT,
                           'tokens': tokens, 'cost_usd': round(cost, 6), 'cumulative_cost_usd': round(guard.cost, 6),
                           'seconds': seconds,
                           'output_parsed': parsed.model_dump(mode='json') if parsed is not None else None})
            return response
        Responses.parse = parse
        return original

    def _finish(self, record):
        self.records.append(record)
        self._write('llamadas.jsonl', record)

    def _write(self, name, record):
        with open(self.out_dir / name, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')


def _unit_texts(outputs, fragments, sql, status):
    """Textos de unidades con `status` (las not_implemented, solo si están vinculadas al SQL)."""
    texts = []
    for fmt, review in outputs:
        if not review or not fmt.startswith(('AuthorizedDocumentary', 'OperationWithout')):
            continue
        for item in review.get('documentary_rule_checks', []):
            for position, fragment in enumerate(fragments, start=1):
                decisions = (item.get('units') or {}).get(f'fragment_{position}', {})
                for number, (start, end) in enumerate(fragment['units'], start=1):
                    decision = decisions.get(f'u{number}') or {}
                    if decision.get('status') == status and (
                            status != 'not_implemented' or piloto._linked(item, decision, sql)):
                        texts.append(fragment['text'][start:end])
    return texts


def evaluate(name, accepted, error, rejection_errors, outputs, fragments, sql, log, records):
    """Evaluación por separado; nada se agrega por mayoría."""
    import backend.app.services.sql_semantic_validator_service as vm
    grade = piloto.grade(name, accepted, outputs, fragments, sql)
    errors = rejection_errors if rejection_errors is not None else ([error] if error else [])
    sql_side = [e for e in errors if not vm._is_review_defect(e)]
    review_side = [e for e in errors if vm._is_review_defect(e)]
    negations = _unit_texts(outputs, fragments, sql, 'not_implemented')
    on_target = [t for t in negations if any(target in t for target in TARGET_TEXTS[name])]
    off_target = [t for t in negations if t not in on_target]
    calls = [r for r in records if 'index' in r]
    return {
        'accepted': accepted,
        'verdict_ok': grade.get('verdict_ok'),
        'correct_sql_accepted': accepted if name == '1_correcta' else None,
        'real_defect_detected': grade.get('correct_reason'),
        'false_documentary_negations': off_target if name in DOCUMENTARY_EQUAL_TO_CORRECT else None,
        'off_target_negations_manual_review': off_target if name not in DOCUMENTARY_EQUAL_TO_CORRECT else None,
        'sql_side_reasons': sql_side,
        'false_sql_side_reasons': sql_side if name == '1_correcta' else None,
        'inconclusive_review': bool(review_side),
        'inconclusive_reasons': review_side,
        'reference_errors': [e for e in review_side if e.startswith(REFERENCE_DEFECTS)],
        'reference_normalizations': log.count('[SQL REFERENCE NORMALIZED]'),
        'undetermined_units': len(_unit_texts(outputs, fragments, sql, 'undetermined')),
        'provider_or_limit': [r.get('error') or r.get('skipped') for r in records if r.get('error') or r.get('skipped')],
        'incomplete_calls': sum(1 for r in calls if r.get('status') == 'incomplete'),
        'effort_echo_ok': all(r.get('effort_echo_ok') for r in calls if 'tokens' in r) if calls else None,
        'calls': len(calls),
        'cost_usd': round(sum(r.get('cost_usd', 0) for r in calls), 6),
        'seconds': round(sum(r.get('seconds', 0) for r in calls), 2),
        'reasoning_tokens': sum(r.get('tokens', {}).get('reasoning', 0) for r in calls),
        'output_tokens': sum(r.get('tokens', {}).get('output', 0) for r in calls),
    }


def summarize(runs, guard):
    by_sql = {}
    for run in runs:
        by_sql.setdefault(run['sql'], []).append(run['evaluation'])
    per_sql = {}
    for name, items in by_sql.items():
        seconds = [item['seconds'] for item in items if item['calls']]
        per_sql[name] = {
            'repetitions': len(items),
            'accepted': [item['accepted'] for item in items],
            'verdict_ok': [item['verdict_ok'] for item in items],
            'real_defect_detected': [item['real_defect_detected'] for item in items],
            'false_documentary_negations': [None if item['false_documentary_negations'] is None
                                            else len(item['false_documentary_negations']) for item in items],
            'off_target_negations_manual_review': [None if item['off_target_negations_manual_review'] is None
                                                   else len(item['off_target_negations_manual_review']) for item in items],
            'sql_side_reasons': [len(item['sql_side_reasons']) for item in items],
            'inconclusive_review': [item['inconclusive_review'] for item in items],
            'reference_errors': [len(item['reference_errors']) for item in items],
            'reference_normalizations': [item['reference_normalizations'] for item in items],
            'incomplete_calls': [item['incomplete_calls'] for item in items],
            'provider_or_limit': [len(item['provider_or_limit']) for item in items],
            'cost_usd': [item['cost_usd'] for item in items],
            'seconds': seconds,
            'seconds_median': statistics.median(seconds) if seconds else None,
            'reasoning_tokens': [item['reasoning_tokens'] for item in items],
        }
    return {'experiment': 'M1', 'effort': EFFORT, 'repetitions': REPETITIONS, 'calls': guard.calls,
            'max_calls': guard.max_calls, 'cost_usd': round(guard.cost, 6), 'budget_usd': guard.budget,
            'max_output_tokens': MAX_OUTPUT_TOKENS, 'per_sql': per_sql,
            'note': 'cada repetición se conserva; no se elige la mejor ni se decide por mayoría'}


def comparar(out_dir, frozen_dir=FROZEN_DIR, max_calls=MAX_CALLS, budget_usd=BUDGET_USD):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución, sin sobrescribir.')
    index, frozen = load_frozen(frozen_dir)
    current = code_version()
    changed = sorted(path for path in set(index['code']) | set(current) if index['code'].get(path) != current.get(path))
    if changed:
        raise SystemExit(f'El código cambió desde la congelación: {changed[:5]}')
    out.mkdir(parents=True, exist_ok=True)
    (out / 'VERSION_CODIGO.json').write_text(json.dumps({'code': current, 'frozen_index_sha256': lf_sha256(
        Path(frozen_dir) / 'indice.json'), 'effort': EFFORT, 'max_output_tokens': MAX_OUTPUT_TOKENS,
        'max_calls': max_calls, 'budget_usd': budget_usd}, ensure_ascii=False, indent=1), encoding='utf-8')
    import backend.app.services.sql_semantic_validator_service as vm
    from openai.resources.responses import Responses
    from backend.app.services import sql_service as sm
    from backend.app.services.documentary_reference_service import documentary_fragments
    by, step_query, context = piloto._replay_module().recorded()
    fragments = documentary_fragments([], context)
    guard = Guard(out, frozen, max_calls, budget_usd)
    original_parse = guard.install()
    original_rejection = vm.rejection_message

    def rejection_message(errors):  # registra la lista de motivos; el mensaje es el de producción
        guard.context['rejection_errors'] = list(errors)
        return original_rejection(errors)
    vm.rejection_message = rejection_message
    runs = []
    try:
        service = sm.SQLService()
        for repetition in range(1, REPETITIONS + 1):
            for name in piloto.ORDER:
                guard.context = {'repetition': repetition, 'sql': name, 'call': 0, 'rejection_errors': None}
                first = len(guard.records)
                sql, accepted, error, execution, log = _review(service, name, by, step_query, context)
                records = guard.records[first:]
                outputs = [(r['format'], r.get('output_parsed')) for r in records if 'index' in r]
                run = {'repetition': repetition, 'sql': name, 'accepted': accepted, 'error': error,
                       'rejection_errors': guard.context['rejection_errors'], 'log': log,
                       'rows': (execution or {}).get('rows'),
                       'evaluation': evaluate(name, accepted, error, guard.context['rejection_errors'], outputs,
                                              fragments, sql, log, records)}
                runs.append(run)
                (out / f'rep{repetition}_{name}.json').write_text(
                    json.dumps(run, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    finally:
        Responses.parse = original_parse
        vm.rejection_message = original_rejection
    summary = summarize(runs, guard)
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'congelar':
        congelar(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == 'comparar' and sys.argv[2] == '--autorizado':
        comparar(sys.argv[3])
    else:
        raise SystemExit('Uso: comparar_m1.py congelar <dir> | comparar --autorizado <dir>. '
                         'Sin autorización no se llama al LLM.')
