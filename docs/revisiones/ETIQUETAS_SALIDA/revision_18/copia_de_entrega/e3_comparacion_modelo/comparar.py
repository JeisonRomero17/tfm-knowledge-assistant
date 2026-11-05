"""Comparación acotada del modelo de generación y reparación SQL sobre las peticiones grabadas de E3a (NO EJECUTADA).

Peticiones: la de generación (llamada 6) y la de reparación (llamada 12) de E3a, reconstruidas con el código de
producción (`TextToSQLService.generate` / `repair`, con las respuestas grabadas de las llamadas previas 4 y 5) y
exigidas idénticas a las grabadas. Brazos (diferencias declaradas; el resto de parámetros, igual que el original):
- `mini`: gpt-5.4-mini, sin `reasoning` ni `max_output_tokens` (como en producción);
- `sol`: gpt-6.1-sol, `reasoning={'effort': 'medium'}` y `max_output_tokens=32000` (límite autorizado para Sol;
  lo fija la guarda de E3 para acotar el peor caso).
3 repeticiones de cada petición por brazo = 12 llamadas, sin reintentos; cada reparación parte del candidato
grabado (no se encadenan). Sin revisor LLM.

Evaluación de cada candidato (offline y SQL de solo lectura, herramientas existentes): autorización de tablas y
barrera de CASE de producción; datos actuales y matriz de 30 casos en UTC y America/Lima frente a la lectura
independiente v6 (comparar_sql_ejecutado); complementos 7/7 e identidad del agente con casos sin agente
(complementos_identidad); 15 contraejemplos de E2; hechos de zona (informativo). Categorías: correcto, incorrecto
(alguna discrepancia evaluada o rechazo determinista de producción), sin_sql (declarado no respondible o sin SQL) y
no_concluyente (la herramienta no puede evaluarlo: error de ejecución o forma de salida no reconocida).

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> congelar --autorizado <dir>
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> ejecutar --autorizado <dir_salida> <dir_congelado>
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[5]
E3 = HERE.parent
RUN = E3 / 'ejecucion' / 'salida' / 'e3a'
REPETITIONS = 3
ARMS = {'mini': {'model': 'gpt-5.4-mini'},
        'sol': {'model': 'gpt-6.1-sol', 'reasoning': {'effort': 'medium'}}}  # max_output_tokens: lo fija la guarda
MAX_CALLS, BUDGET_USD = 12, 1.50


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


e3 = load('comprobar_e3', E3 / 'comprobar_e3.py')


class _Captured(BaseException):
    def __init__(self, kwargs):
        super().__init__('capturada')
        self.kwargs = kwargs


def lf_sha256(path):
    return hashlib.sha256(Path(path).read_bytes().decode('utf-8').replace('\r\n', '\n').encode('utf-8')).hexdigest()


def code_version():
    files = {p for p in ROOT.glob('backend/app/**/*.py') if '__pycache__' not in p.parts and ' OLD' not in p.name}
    files |= {HERE / 'comparar.py', E3 / 'comprobar_e3.py', RUN / 'entradas.jsonl', RUN / 'llamadas.jsonl', RUN / 'log.txt',
              *e3.TOOLS.values(), e3.E2_EXAMPLES, E3.parent / 'e2' / 'criterios_e2.json'}
    return {Path(p).resolve().relative_to(ROOT).as_posix(): lf_sha256(p) for p in sorted(files)}


def recorded():
    ins = {r['index']: r for r in map(json.loads, (RUN / 'entradas.jsonl').read_text(encoding='utf-8').splitlines())}
    outs = {r['index']: r for r in map(json.loads, (RUN / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines())}
    log = (RUN / 'log.txt').read_text(encoding='utf-8').splitlines()

    def block(tag):
        start = next(i for i, line in enumerate(log) if line.startswith(tag))
        end = next(i for i in range(start + 1, len(log)) if re.match(r'^\[[A-Z]', log[i]))
        return '\n'.join([log[start][len(tag):]] + log[start + 1:end])
    question = block('[SQL ENTRADA] ').split(' question=', 1)[1]
    context = block('[SQL CONTEXTO DEPENDENCIAS] ')
    return ins, outs, question, context


def capture(method, ins, outs, **arguments):
    """Ejecuta generate/repair de producción con las respuestas grabadas de las llamadas previas y captura la petición."""
    import backend.app.services.text_to_sql_service as tsm
    replies = {ins[4]['format']: outs[4], ins[5]['format']: outs[5]}

    def parse(**kwargs):
        name = getattr(kwargs['text_format'], '__name__', '')
        if name in replies:  # llamadas previas a la del generador: sus respuestas grabadas
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(replies[name]['output_parsed']))
        raise _Captured(kwargs)  # la petición al generador; quien llama exige que sea la grabada
    service = tsm.TextToSQLService.__new__(tsm.TextToSQLService)
    service.client, service.model = SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini'
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            getattr(service, method)(**arguments)
        except _Captured as captured:
            return captured.kwargs
    raise SystemExit(f'{method}: producción no llegó a la petición del generador')


def requests():
    ins, outs, question, context = recorded()
    generation = capture('generate', ins, outs, question=question, domain='cobalto', dependency_context=context)
    payload = json.loads(ins[12]['input'][-1]['content'])
    found = None
    for full_sql in (True, False):
        repair = capture('repair', ins, outs, question=question, domain='cobalto', failed_sql=payload['failed_sql'],
                         failed_structured_query=None, database_error=payload['validation_error'], dependency_context=context,
                         requires_full_sql=full_sql, documentary_predicate_reviews=payload['documentary_predicate_reviews'])
        if repair['input'] == ins[12]['input'] and repair['text_format'].__name__ == ins[12]['format']:
            found = repair
            break
    if generation['input'] != ins[6]['input'] or generation['text_format'].__name__ != ins[6]['format']:
        raise SystemExit('La petición de generación reconstruida no es la grabada.')
    if found is None or found['text_format'].__name__ != ins[12]['format']:
        raise SystemExit('La petición de reparación reconstruida no es la grabada.')
    for kwargs, index in ((generation, 6), (found, 12)):
        if kwargs.get('model') != ins[index]['model'] or kwargs.get('reasoning') is not None:
            raise SystemExit(f'Parámetros de la llamada {index} distintos de los grabados.')
    return {'generacion': generation, 'reparacion': found}


def arm_kwargs(kwargs, arm):
    base = {k: v for k, v in kwargs.items() if k not in ('model', 'reasoning', 'max_output_tokens')}
    return {**base, **ARMS[arm]}


def fingerprint(kwargs):
    return hashlib.sha256(json.dumps({'input': kwargs['input'], 'model': kwargs.get('model'),
                                                       'reasoning': kwargs.get('reasoning'),
                                                       'format': kwargs['text_format'].model_json_schema()},
                                                      ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


# ---------------------------------------------------------------- evaluación (offline, solo lectura)

def evaluate(parsed, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    if parsed is None:
        return {'category': 'no_concluyente', 'reason': 'sin objeto parseado'}
    sql = (parsed.get('sql') or '').strip()
    if not parsed.get('answerable', True) or not sql:
        return {'category': 'sin_sql', 'reason': 'declarado no respondible o sin SQL',
                'structured_query': parsed.get('structured_query') is not None}
    from backend.app.services.sql_semantic_validator_service import _operation_facts, assert_documentary_case_residuals
    from backend.app.services.sql_validator import validate_sql
    result = {'sql_sha256': hashlib.sha256(sql.encode('utf-8')).hexdigest()}
    (out_dir / 'candidato.sql').write_text(sql, encoding='utf-8')
    deterministic = []
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            validate_sql(sql=sql.rstrip(';'), domain='cobalto')
    except Exception as exc:  # noqa: BLE001
        deterministic.append(f'autorización: {exc}')
    try:
        assert_documentary_case_residuals(sql)
    except ValueError as exc:
        deterministic.append(f'barrera: {str(exc)[:300]}')
    result['deterministic_rejections'] = deterministic
    schema = json.loads((E3.parent / 'e2' / 'esquema_dominio_cobalto.json').read_text(encoding='utf-8'))
    try:
        refs = _operation_facts(sql, schema)['temporal_context']['naive_timestamp_references']
        result['zone'] = {'references': len(refs), 'occurrences_without_zone': sum(r['occurrences'] for r in refs if not r['zone_applied'])}
    except Exception as exc:  # noqa: BLE001 - informativo
        result['zone'] = {'error': str(exc)}
    inconclusive, wrong = [], list(deterministic)
    for key, script in e3.TOOLS.items():
        code, report = e3.tool(script, out_dir / 'candidato.sql', out_dir / f'{key}.json')
        result[key] = {'exit': code}
        if not report:
            inconclusive.append(f'{key}: la herramienta no produjo informe (exit {code})')
            continue
        if key == 'matriz':
            current = report.get('current_data', {})
            result[key]['current_equal'] = current.get('equal')
            if current.get('equal') is False:
                wrong.append('datos actuales distintos de la referencia')
            for zone in ('UTC', 'America/Lima'):
                matrix = report.get('matrix', {}).get(zone, {})
                if not matrix:
                    inconclusive.append(f'matriz {zone}: sin resultado ({report.get("matrix", {}).get("reason")})')
                    continue
                failed = [d['id'] for d in matrix['disagreements'] if d.get('counted_as_breached') is not None]
                unknown = [d['id'] for d in matrix['disagreements'] if d.get('counted_as_breached') is None]
                result[key][zone] = {'agree': matrix['agree'], 'failed': failed, 'unrecognised': unknown}
                if failed:
                    wrong.append(f'matriz {zone}: {failed}')
                if unknown:
                    inconclusive.append(f'matriz {zone}: forma de salida no reconocida en {unknown}')
        else:
            for zone in ('UTC', 'America/Lima'):
                part = report.get(zone, {})
                comp, identity = part.get('complements', {}), part.get('identity', {})
                result[key][zone] = {'complements': comp.get('agree'), 'cases': comp.get('cases'),
                                     'identity_preserved': identity.get('preserved'), 'error': identity.get('error')}
                if comp.get('agree') is None or identity.get('preserved') is None:
                    inconclusive.append(f'complementos {zone}: no evaluable ({identity.get("error")})')
                else:
                    if comp['agree'] != comp['cases']:
                        wrong.append(f'complementos {zone}: {comp["agree"]}/{comp["cases"]}')
                    if not identity['preserved']:
                        wrong.append(f'identidad o casos sin agente {zone}: no conservados')
    try:
        examples = e3.e2_examples(sql)
        result['contraejemplos_e2'] = examples
        failed = sorted(k for k, v in examples.items() if v['counted'] is not None and not v['agrees'])
        unknown = sorted(k for k, v in examples.items() if v['counted'] is None)
        if failed:
            wrong.append(f'contraejemplos E2: {failed}')
        if unknown:
            inconclusive.append(f'contraejemplos E2 no evaluables: {unknown}')
    except Exception as exc:  # noqa: BLE001 - error al ejecutar el candidato
        inconclusive.append(f'contraejemplos E2: {type(exc).__name__}: {str(exc)[:200]}')
    result['wrong'], result['inconclusive'] = wrong, inconclusive
    result['category'] = 'incorrecto' if wrong else 'no_concluyente' if inconclusive else 'correcto'
    return result


# ---------------------------------------------------------------- congelación y ejecución

def congelar(out_dir):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    built = requests()
    out.mkdir(parents=True, exist_ok=True)
    plan = []
    for arm in ARMS:
        for name, kwargs in built.items():
            for repetition in range(1, REPETITIONS + 1):
                k = arm_kwargs(kwargs, arm)
                plan.append({'arm': arm, 'request': name, 'repetition': repetition, 'fingerprint': fingerprint(k),
                             'model': k['model'], 'reasoning': k.get('reasoning'),
                             'worst_case_usd': round(e3.worst_usd(k, 'https://api.openai.com/v1/'), 6)})
    index = {'code': code_version(), 'arms': ARMS, 'repetitions': REPETITIONS, 'max_calls': MAX_CALLS, 'budget_usd': BUDGET_USD,
             'plan': plan, 'recorded_identical': {'generacion': 6, 'reparacion': 12}}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    for name, kwargs in built.items():
        (out / f'peticion_{name}.json').write_text(json.dumps({'input': kwargs['input'],
                                                                'format': kwargs['text_format'].__name__},
                                                               ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'calls': len(plan), 'worst_case_per_call': sorted({p['worst_case_usd'] for p in plan})}, ensure_ascii=False))
    return index


def ejecutar(out_dir, frozen_dir, client=None):
    out, frozen_dir = Path(out_dir), Path(frozen_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    index = json.loads((frozen_dir / 'indice.json').read_text(encoding='utf-8'))
    current = code_version()
    changed = sorted(p for p in set(index['code']) | set(current) if index['code'].get(p) != current.get(p))
    if changed:
        raise SystemExit(f'El código o las entradas cambiaron desde la congelación: {changed[:5]}')
    built = requests()
    if client is None:
        from openai import OpenAI
        client = OpenAI(max_retries=0, timeout=e3.TIMEOUT_S)
    out.mkdir(parents=True)
    guard = e3.Guard(out, MAX_CALLS, BUDGET_USD)
    runs, stop = [], None
    with guard.installed():
        for item in index['plan']:
            kwargs = arm_kwargs(built[item['request']], item['arm'])
            run = {k: item[k] for k in ('arm', 'request', 'repetition')}
            if fingerprint(kwargs) != item['fingerprint']:
                raise SystemExit(f'{run}: la petición no coincide con la congelada.')
            if stop:
                run['skipped'] = f'no ejecutada: {stop}'
            else:
                try:
                    response = client.responses.parse(**kwargs)
                    run['parsed'] = getattr(response, 'output_parsed', None)
                    run['parsed'] = run['parsed'].model_dump(mode='json') if run['parsed'] is not None else None
                except e3.E3Limit as exc:
                    run['skipped'] = f'no ejecutada: {exc}'
                    stop = str(exc)
                except Exception as exc:  # noqa: BLE001 - fallo del proveedor: se registra
                    run['error'] = f'{type(exc).__name__}: {exc}'
            runs.append(run)
    for number, run in enumerate(runs, start=1):
        if 'parsed' in run:
            run['evaluation'] = evaluate(run['parsed'], out / f'{number:02d}_{run["arm"]}_{run["request"]}_{run["repetition"]}')
        elif 'error' in run:
            run['evaluation'] = {'category': 'no_concluyente', 'reason': run['error']}
    table = {}
    for run in runs:
        cell = table.setdefault(run['arm'], {}).setdefault(run['request'], {})
        category = (run.get('evaluation') or {}).get('category', 'no_ejecutada')
        cell[category] = cell.get(category, 0) + 1
    summary = {'phase': 'comparación de modelo de generación y reparación (E3a, peticiones grabadas)',
               'calls': guard.calls, 'cost_usd': round(guard.cost, 6), 'budget_usd': BUDGET_USD,
               'complete': all('skipped' not in r for r in runs), 'stopped': stop, 'by_arm_and_request': table,
               'runs': [{k: r.get(k) for k in ('arm', 'request', 'repetition', 'skipped', 'error')} |
                        {'category': (r.get('evaluation') or {}).get('category')} for r in runs],
               'note': 'evidencia limitada sobre estas dos peticiones; tres repeticiones no permiten una causa general'}
    (out / 'resultados.json').write_text(json.dumps(runs, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in summary.items() if k != 'runs'}, ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'congelar' and sys.argv[2] == '--autorizado':
        congelar(sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: comparar.py congelar --autorizado <dir> | ejecutar --autorizado <dir_salida> <dir_congelado>. '
                         'Sin autorización no se llama a nada.')
