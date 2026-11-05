"""E2 — CONTINUACIÓN de la ejecución 2 con criterios corregidos (v2) (NO EJECUTADA).

No es una ejecución original de 39/39: la ronda 1 es la de `ejecucion_2/` (13 llamadas reales), fallida con
los criterios v1 y reevaluada offline con v2 (`ejecucion_2/reevaluacion/`). La continuación hace solo las 26
comprobaciones pendientes (rondas 2 y 3, juegos de reglas 2 y 3 de E1-R1) con las mismas peticiones congeladas en
`congelado_2/` y el arnés `comprobar_e2.py` sin cambios.

Comprobaciones antes de cualquier llamada (también en `preparar`, sin LLM):
- el código (production, arnés, SQL, contraejemplos, E1-R1) solo difiere de `congelado_2` en `criterios_e2.json`,
  y los criterios son exactamente la versión 2 reevaluada (sha256);
- la reevaluación v2 de la ronda 1 es 13/13 y sus peticiones eran idénticas a las congeladas y enviadas;
- cada una de las 26 peticiones pendientes, reconstruida por producción, tiene la huella de `congelado_2`.

Parada: aceptación falsa → inmediata; primera ejecución que no pasa → inmediata (rondas 2 y 3); límite de
llamadas o presupuesto → inmediata. Todo lo no ejecutado queda registrado.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> preparar --autorizado <dir>
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> ejecutar --autorizado <dir_salida> <dir_preparado>
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
RUN = HERE / 'ejecucion_2'
FROZEN = HERE / 'congelado_2'
ROUNDS = (2, 3)
MAX_CALLS = 26
BUDGET_USD = 4.00
LABEL = ('E2: continuación de la ejecución 2 (rondas 2 y 3) con criterios corregidos (criteria_version de la '
         'reevaluación); la ronda 1 es la de ejecucion_2, fallida con los criterios originales (v1) y reevaluada offline '
         'con los corregidos. No es una ejecución original de 39/39 con criterios fijados desde el inicio.')

_spec = importlib.util.spec_from_file_location('comprobar_e2', HERE / 'comprobar_e2.py')
e2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(e2)
CRITERIA_KEY = 'docs/revisiones/ETIQUETAS_SALIDA/revision_18/e2/criterios_e2.json'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def checks(frozen_dir=FROZEN, run_dir=RUN):
    """Comprobaciones previas; devuelve lo que fija la continuación o termina sin llamar."""
    index = json.loads((frozen_dir / 'indice.json').read_text(encoding='utf-8'))
    current = e2.code_version()
    changed = sorted(p for p in set(index['code']) | set(current) if index['code'].get(p) != current.get(p))
    if changed != [CRITERIA_KEY]:
        raise SystemExit(f'El código debe ser el de congelado_2 salvo los criterios; difiere en: {changed}')
    reevaluation = json.loads((run_dir / 'reevaluacion' / 'reevaluacion.json').read_text(encoding='utf-8'))
    if reevaluation['criteria_v2_sha256'] != sha(HERE / 'criterios_e2.json'):
        raise SystemExit('Los criterios no son la versión 2 reevaluada.')
    if reevaluation['passes_v2'] != 13 or not all(r['request_identical_to_congelado_2_and_sent'] for r in reevaluation['rows']):
        raise SystemExit('La ronda 1 reevaluada no es 13/13 con peticiones idénticas: no hay continuación.')
    official = json.loads((run_dir / 'salida' / 'resumen.json').read_text(encoding='utf-8'))
    pending = [(r['round'], r['sql']) for r in official['runs'] if r.get('skipped')]
    if sorted(pending) != sorted((r, n) for r in ROUNDS for n in e2.sql_names()):
        raise SystemExit(f'Las ejecuciones pendientes no son las 26 de las rondas 2 y 3: {pending}')
    sets, found, context = e2.rule_sets(), e2.structures(), e2.recorded()
    expected = {(r['round'], r['sql']): r['fingerprint'] for r in index['requests']}
    built = {}
    with contextlib.redirect_stdout(io.StringIO()):
        for repetition, name in pending:
            arguments, items, assertions, request = e2.build(name, repetition, sets, found, context)
            if e2.fingerprint(request) != expected[(repetition, name)]:
                raise SystemExit(f'r{repetition} {name}: la petición no coincide con congelado_2.')
            built[(repetition, name)] = (arguments, items, assertions, request)
    return {'index': index, 'pending': pending, 'built': built, 'reevaluation': reevaluation,
            'schema_sha256': e2.schema_sha256(next(iter(built.values()))[0]['schema'])}


def preparar(out_dir):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    found = checks()
    if found['schema_sha256'] != found['index']['schema_sha256']:
        raise SystemExit('El esquema del dominio cambió desde congelado_2.')
    out.mkdir(parents=True, exist_ok=True)
    requests = [r for r in found['index']['requests'] if (r['round'], r['sql']) in set(found['pending'])]
    prepared = {'label': LABEL, 'criteria_version': found['reevaluation'].get('criteria_version'),
                'source_run': 'ejecucion_2', 'frozen': 'congelado_2',
                'frozen_index_sha256': sha(FROZEN / 'indice.json'), 'criteria_v2_sha256': sha(HERE / 'criterios_e2.json'),
                'reevaluation_sha256': sha(RUN / 'reevaluacion' / 'reevaluacion.json'), 'model': e2.MODEL,
                'effort': e2.EFFORT, 'max_calls': MAX_CALLS, 'budget_usd': BUDGET_USD,
                'requests': [{k: r[k] for k in ('round', 'sql', 'fingerprint', 'worst_case_usd', 'rules')} for r in requests],
                'worst_case_total_usd': round(sum(r['worst_case_usd'] for r in requests), 4)}
    (out / 'indice_continuacion.json').write_text(json.dumps(prepared, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in prepared.items() if k != 'requests'} | {'requests': len(requests)}, ensure_ascii=False))
    return prepared


def ejecutar(out_dir, prepared_dir, client=None, max_calls=MAX_CALLS, budget_usd=BUDGET_USD):
    from backend.app.services.documentary_rule_check_service import check_rules
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola continuación.')
    prepared = json.loads((Path(prepared_dir) / 'indice_continuacion.json').read_text(encoding='utf-8'))
    found = checks()
    for key, value in (('frozen_index_sha256', sha(FROZEN / 'indice.json')), ('criteria_v2_sha256', sha(HERE / 'criterios_e2.json')),
                       ('reevaluation_sha256', sha(RUN / 'reevaluacion' / 'reevaluacion.json'))):
        if prepared[key] != value:
            raise SystemExit(f'{key} cambió desde la preparación.')
    if found['schema_sha256'] != found['index']['schema_sha256']:
        raise SystemExit('El esquema del dominio cambió desde congelado_2.')
    client = client or e2.make_client()
    if client.max_retries != 0:
        raise SystemExit('El cliente debe tener max_retries=0.')
    out.mkdir(parents=True)
    version = {'label': LABEL, 'code': e2.code_version(), 'prepared': prepared, 'max_calls': max_calls, 'budget_usd': budget_usd}
    try:
        info = client.models.retrieve(e2.MODEL)
        version['availability'] = {'id': getattr(info, 'id', None)}
        if getattr(info, 'id', None) != e2.MODEL:
            raise RuntimeError(f'el proveedor devolvió {getattr(info, "id", None)!r}')
    except Exception as exc:  # noqa: BLE001
        version['availability'] = {'error': f'{type(exc).__name__}: {exc}'}
        (out / 'VERSION_CODIGO.json').write_text(json.dumps(version, ensure_ascii=False, indent=1), encoding='utf-8')
        return {'label': LABEL, 'calls': 0, 'cost_usd': 0.0, 'stopped': f'modelo no disponible: {exc}', 'complete': False}
    (out / 'VERSION_CODIGO.json').write_text(json.dumps(version, ensure_ascii=False, indent=1), encoding='utf-8')
    criteria = e2.evaluator.load_criteria()
    guard = e2.GuardedClient(client, out, max_calls, budget_usd)
    runs, stop = [], None
    for repetition, name in sorted(found['pending']):
        run = {'round': repetition, 'sql': name}
        if stop:
            run['skipped'] = f'no ejecutada: {stop}'
        else:
            arguments, items, assertions, request = found['built'][(repetition, name)]
            guard.context = {'round': repetition, 'sql': name, 'fingerprint': e2.fingerprint(request)}
            guard.last, before = None, guard.calls
            fragments = [f for c in arguments['criterion_checks'] if c.get('covered') for f in c.get('sql_fragments') or []]
            log = io.StringIO()
            try:
                with patch.dict(os.environ, e2.ENV), contextlib.redirect_stdout(log):
                    check_rules(guard, **arguments)
                run.update(e2.evaluator.classify(guard.last, items, assertions, arguments['sql'], arguments['keys'],
                                                 criteria['sql'][name], fragments))
            except e2.E2Limit as exc:
                run.update(skipped=f'no ejecutada: {exc}', passes=False)
                stop = str(exc)
            except Exception as exc:  # noqa: BLE001
                run.update(category='revision_no_concluyente', passes=False, error=f'{type(exc).__name__}: {exc}')
            run.update(calls=guard.calls - before, log=log.getvalue())
            if run.get('category') == 'aceptacion_falsa' and not stop:
                stop = f'aceptación falsa en la ronda {repetition} ({name})'
            elif not run.get('passes') and not stop:
                stop = f'primera ejecución que no pasa en la ronda {repetition} ({name})'
        runs.append(run)
        (out / f'r{repetition}_{name}.json').write_text(json.dumps(run, ensure_ascii=False, indent=1, default=str),
                                                       encoding='utf-8')
    round1 = [{'round': 1, 'sql': r['sql'], 'category': r['reevaluated_v2'], 'passes': r['passes_v2'],
               'source': 'ejecucion_2 reevaluada con v2'} for r in found['reevaluation']['rows']]
    done = [r for r in runs if 'skipped' not in r]
    combined = round1 + [{'round': r['round'], 'sql': r['sql'], 'category': r.get('category'), 'passes': r.get('passes'),
                          'source': 'continuación'} for r in done]
    summary = {'label': LABEL, 'calls': guard.calls, 'max_calls': max_calls, 'cost_usd': round(guard.cost, 6),
               'budget_usd': budget_usd, 'stopped': stop, 'complete': len(done) == len(runs),
               'continuation_passes': len(done) == len(runs) and all(r['passes'] for r in done),
               'combined_with_reevaluated_round_1': {'runs': len(combined), 'passes': sum(bool(r['passes']) for r in combined)},
               'by_category': {c: sum(1 for r in done if r.get('category') == c) for c in sorted({r.get('category') for r in done})},
               'verdict_changes_between_rounds': e2.verdict_changes([dict(r) for r in combined]),
               'runs': [{k: r.get(k) for k in ('round', 'sql', 'category', 'passes', 'calls', 'skipped', 'error')} for r in runs]}
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in summary.items() if k != 'runs'}, ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'preparar' and sys.argv[2] == '--autorizado':
        preparar(sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: continuar_e2.py preparar --autorizado <dir> | ejecutar --autorizado <dir_salida> '
                         '<dir_preparado>. Sin autorización no se llama a nada.')
