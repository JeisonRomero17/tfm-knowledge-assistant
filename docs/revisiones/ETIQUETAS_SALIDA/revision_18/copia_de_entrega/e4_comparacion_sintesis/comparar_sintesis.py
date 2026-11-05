"""Comparación acotada de modelos de síntesis (mini frente a Sol) sobre las peticiones grabadas del fallo de C5a
(2.ª secuencia de E4, 2026-11-03). NO EJECUTADA.

Peticiones (reconstruidas con el código de producción, `SynthesisService.synthesize`, a partir de los pasos grabados
de C5a, y exigidas idénticas a las grabadas):
- `inicial`: la generación inicial (llamada 7 de la ejecución);
- `correccion`: la corrección única (llamada 8), construida por producción a partir del 1.er intento grabado de mini.
Cada petición se envía tal cual; no se encadena una corrección propia de cada brazo.

Brazos (diferencias declaradas; el resto de parámetros, igual que el original):
- `mini`: gpt-5.4-mini, sin `reasoning` ni `max_output_tokens` (como en producción);
- `sol`: gpt-6.1-sol, `reasoning={'effort': 'medium'}` y `max_output_tokens=32000` (lo fija la guarda de E3).
3 repeticiones por petición y brazo = 12 llamadas, en orden alterno (mini, sol, mini, sol…), sin reintentos y sin
parar al primer éxito. Mismo contrato (`SynthesisGeneration`) y mismas instrucciones (`SYNTHESIS_SYSTEM_PROMPT`).

Evaluación de cada salida (determinista, con las funciones de producción y la evidencia grabada):
- `aceptada_por_produccion`: la regla de producción para esa petición (1.er intento: sin evidencias inválidas, sin
  referencias ausentes y sin ningún defecto; corrección: la regla de rechazo del 2.º intento);
- `respuesta_correcta`: el cuerpo contiene el número y el estado de cada una de las 5 filas y ningún identificador
  ajeno a ellas;
- `cobertura_filas`: filas cuyo número y estado aparecen en el cuerpo (de 5);
- `referencias_validas`: ningún defecto de `value_claims` (`_claim_issues`) ni evidencias inválidas;
- `conservacion` (solo `correccion`): de las declaraciones del 1.er intento grabado que eran válidas, las que siguen
  presentes en el nuevo cuerpo deben estar declaradas y ser válidas.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> congelar <dir>                         (sin red ni LLM)
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> ejecutar --autorizado <dir_salida> <dir_congelado>
"""
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
E4 = HERE.parent
RUN = E4 / 'seguimiento_c5b' / 'ejecucion_2' / 'salida' / 'C5a_seguimiento_listado'
QUESTION = 'Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.'
REPETITIONS = 3
ARMS = {'mini': {'model': 'gpt-5.4-mini'},
        'sol': {'model': 'gpt-6.1-sol', 'reasoning': {'effort': 'medium'}}}  # max_output_tokens: lo fija la guarda
REQUESTS = ('inicial', 'correccion')
MAX_CALLS, BUDGET_USD = 12, 1.50


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


e3 = load('comprobar_e3', E4.parent / 'e3' / 'comprobar_e3.py')


class _Captured(BaseException):
    def __init__(self, kwargs):
        super().__init__('capturada')
        self.kwargs = kwargs


def code_version():
    current = e3.code_version()
    for path in (Path(__file__), RUN / 'entradas.jsonl', RUN / 'llamadas.jsonl', RUN / 'respuesta.json'):
        current[Path(path).resolve().relative_to(e3.ROOT).as_posix()] = e3.lf_sha256(path)
    return current


def recorded():
    read = lambda name: [json.loads(line) for line in (RUN / name).read_text(encoding='utf-8').splitlines()]
    ins = [r for r in read('entradas.jsonl') if r['format'] == 'SynthesisGeneration']
    outs = [r for r in read('llamadas.jsonl') if r['format'] == 'SynthesisGeneration']
    steps = json.loads((RUN / 'respuesta.json').read_text(encoding='utf-8'))['steps']
    if len(ins) != 2 or len(outs) != 2:
        raise SystemExit('Se esperaban dos llamadas de síntesis grabadas (inicial y corrección).')
    return ins, outs, steps


def capture(steps, first_reply=None):
    """Petición que producción envía: la inicial, o la corrección tras recibir first_reply."""
    import backend.app.services.synthesis_service as ssm
    calls = []

    def parse(**kwargs):
        calls.append(kwargs)
        if first_reply is not None and len(calls) == 1:
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(first_reply))
        raise _Captured(kwargs)
    service = ssm.SynthesisService.__new__(ssm.SynthesisService)
    service.client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            service.synthesize(question=QUESTION, step_results=copy.deepcopy(steps))
        except _Captured as captured:
            return captured.kwargs
    raise SystemExit('Producción no llegó a la petición esperada.')


def requests():
    ins, outs, steps = recorded()
    initial = capture(steps)
    correction = capture(steps, first_reply=outs[0]['output_parsed'])
    for name, kwargs, record in (('inicial', initial, ins[0]), ('correccion', correction, ins[1])):
        if kwargs['input'] != record['input'] or kwargs['text_format'].__name__ != record['format']:
            raise SystemExit(f'La petición {name} reconstruida no es la grabada.')
        if kwargs.get('model') != record['model'] or kwargs.get('reasoning') is not None:
            raise SystemExit(f'Parámetros de la petición {name} distintos de los grabados.')
    return {'inicial': initial, 'correccion': correction}


def arm_kwargs(kwargs, arm):
    base = {k: v for k, v in kwargs.items() if k not in ('model', 'reasoning', 'max_output_tokens')}
    return {**base, **ARMS[arm]}


def fingerprint(kwargs):
    return hashlib.sha256(json.dumps({'input': kwargs['input'], 'instructions': kwargs.get('instructions'),
                                      'model': kwargs.get('model'), 'reasoning': kwargs.get('reasoning'),
                                      'format': kwargs['text_format'].model_json_schema()},
                                     ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def _valid_claims(generation, evidence_index, steps, question):
    """Índices de value_claims sin defecto, según la comprobación de producción aplicada a cada declaración sola."""
    import backend.app.services.synthesis_service as ssm
    valid = []
    for index, claim in enumerate(generation.value_claims):
        single = generation.model_copy(update={'value_claims': [claim], 'answer': claim.text})
        cited = set(generation.used_evidence_ids) | {e for op in generation.operations for e in op.evidence_ids}
        if not ssm.SynthesisService._claim_issues(question, single, evidence_index, steps, cited):
            valid.append(index)
    return valid


def evaluate(parsed, request, steps, first_attempt=None):
    import backend.app.services.synthesis_service as ssm
    service = ssm.SynthesisService.__new__(ssm.SynthesisService)
    _, evidence_index = service._build_evidence(copy.deepcopy(steps))
    if parsed is None:
        return {'category': 'sin_salida'}
    generation = ssm.SynthesisGeneration.model_validate(parsed)
    issues = ssm.SynthesisService._generation_issues(QUESTION, generation, evidence_index, copy.deepcopy(steps), [])
    invalid_ids = [e for e in generation.used_evidence_ids if e not in evidence_index]
    missing = bool(evidence_index and generation.evidence_sufficient and not generation.used_evidence_ids)
    if request == 'inicial':
        accepted = not (invalid_ids or missing or any(issues.values()))
    else:  # regla de rechazo del 2.º intento en producción (sin revisión de recuperación: resultado completo)
        accepted = not (invalid_ids or missing or issues['invalid_quotes'] or issues['invalid_operation_ids']
                        or issues['value_claim_issues'])
    rows = [r for s in steps.values() if s.get('tool') == 'sql_query' for r in (s.get('result') or {}).get('rows') or []]
    pairs = [(str(r['invoice_number']), str(r['status'])) for r in rows]
    answer = generation.answer or ''
    covered = sum(1 for number, status in pairs if number in answer and status in answer)
    known = {number for number, _ in pairs}
    foreign = sorted(set(re.findall(r'\bINV-\d+\b', answer)) - known)  # identificadores con la forma de la evidencia
    result = {'aceptada_por_produccion': accepted, 'respuesta_correcta': covered == len(pairs) and not foreign,
              'cobertura_filas': f'{covered}/{len(pairs)}', 'identificadores_ajenos': foreign,
              'referencias_validas': not invalid_ids and not issues['value_claim_issues'],
              'defectos': {k: v for k, v in issues.items() if v}}
    if request == 'correccion' and first_attempt is not None:
        first = ssm.SynthesisGeneration.model_validate(first_attempt)
        kept = [first.value_claims[i] for i in _valid_claims(first, evidence_index, steps, QUESTION)
                if first.value_claims[i].text in answer]
        declared = {(c.text, c.source, json.dumps(c.reference.model_dump() if c.reference else None, sort_keys=True))
                    for c in [generation.value_claims[i] for i in _valid_claims(generation, evidence_index, steps, QUESTION)]}
        texts = {c.text for c in [generation.value_claims[i] for i in _valid_claims(generation, evidence_index, steps, QUESTION)]}
        result['conservacion'] = {'validas_previas_presentes': [c.text for c in kept],
                                  'conservadas': [c.text for c in kept if c.text in texts],
                                  'ok': all(c.text in texts for c in kept)}
        result['conservacion']['identicas'] = [c.text for c in kept if (c.text, c.source, json.dumps(
            c.reference.model_dump() if c.reference else None, sort_keys=True)) in declared]
    result['category'] = 'correcta' if (accepted and result['respuesta_correcta']
                                        and result.get('conservacion', {'ok': True})['ok']) else 'incorrecta'
    return result


def congelar(out_dir):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    built = requests()
    out.mkdir(parents=True, exist_ok=True)
    plan = []
    for repetition in range(1, REPETITIONS + 1):
        for name in REQUESTS:
            for arm in ARMS:  # orden alterno para no agrupar un brazo en el tiempo
                k = arm_kwargs(built[name], arm)
                plan.append({'arm': arm, 'request': name, 'repetition': repetition, 'fingerprint': fingerprint(k),
                             'model': k['model'], 'reasoning': k.get('reasoning'),
                             'worst_case_usd': round(e3.worst_usd(k, 'https://api.openai.com/v1/'), 6)})
    index = {'code': code_version(), 'arms': ARMS, 'repetitions': REPETITIONS, 'max_calls': MAX_CALLS,
             'budget_usd': BUDGET_USD, 'plan': plan, 'recorded_identical': {'inicial': 7, 'correccion': 8}}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'calls': len(plan), 'worst_case_per_call': sorted({p['worst_case_usd'] for p in plan}),
                      'worst_case_total': round(sum(p['worst_case_usd'] for p in plan), 4)}, ensure_ascii=False))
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
    _, outs, steps = recorded()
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
                    parsed = getattr(response, 'output_parsed', None)
                    run['parsed'] = parsed.model_dump(mode='json') if parsed is not None else None
                except e3.E3Limit as exc:
                    run['skipped'] = f'no ejecutada: {exc}'
                    stop = str(exc)
                except Exception as exc:  # noqa: BLE001 - fallo del proveedor: se registra
                    run['error'] = f'{type(exc).__name__}: {exc}'
            runs.append(run)
    for run in runs:
        if 'parsed' in run:
            run['evaluation'] = evaluate(run['parsed'], run['request'], steps,
                                         outs[0]['output_parsed'] if run['request'] == 'correccion' else None)
        elif 'error' in run:
            run['evaluation'] = {'category': 'no_concluyente', 'reason': run['error']}
    table = {}
    for run in runs:
        cell = table.setdefault(run['arm'], {}).setdefault(run['request'], {})
        category = (run.get('evaluation') or {}).get('category', 'no_ejecutada')
        cell[category] = cell.get(category, 0) + 1
    summary = {'phase': 'comparación de modelo de síntesis (C5a, 2.ª secuencia de E4, peticiones grabadas)',
               'calls': guard.calls, 'cost_usd': round(guard.cost, 6), 'budget_usd': BUDGET_USD,
               'complete': all('skipped' not in r for r in runs), 'stopped': stop, 'by_arm_and_request': table,
               'runs': [{k: r.get(k) for k in ('arm', 'request', 'repetition', 'skipped', 'error')}
                        | {x: (r.get('evaluation') or {}).get(x) for x in ('category', 'aceptada_por_produccion',
                                                                          'respuesta_correcta', 'cobertura_filas',
                                                                          'referencias_validas', 'conservacion')}
                        for r in runs],
               'note': 'evidencia limitada a estas dos peticiones; tres repeticiones no permiten una causa general'}
    (out / 'resultados.json').write_text(json.dumps(runs, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in summary.items() if k != 'runs'}, ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'congelar':
        congelar(sys.argv[2])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: comparar_sintesis.py congelar <dir> | ejecutar --autorizado <dir_salida> <dir_congelado>. '
                         'Sin autorización no se llama a nada.')
