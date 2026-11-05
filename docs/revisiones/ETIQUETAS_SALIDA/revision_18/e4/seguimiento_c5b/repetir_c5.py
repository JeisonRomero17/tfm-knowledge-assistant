"""Secuencia C5a → C5b de E4 (NO EJECUTADA), una vez, en la misma conversación, tras el cambio de C5b.

Síntesis: Sol medium (SYNTHESIS_ENV) para validar la etapa configurable; los demás modelos, los de E3.

Reutiliza `comprobar_e4.py` sin modificarlo: el mismo turno por `OrchestratorService.ask` (`run_turn`), el
historial en memoria con el contrato de producción (`MemoryConversationDB`), los mismos criterios (`evaluate`) y
la guarda de llamadas de E3. Los demás casos de E4 no se repiten. C5b solo se ejecuta si C5a pasa.

La congelación es offline: copia de `../congelado` las páginas y las referencias de C5a y C5b, con la huella del
código actual. Antes de llamar se vuelven a leer en solo lectura las dos referencias SQL y las versiones de
Confluence; si algo difiere, se detiene sin llamar.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> congelar <dir>        (sin red ni LLM)
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> ejecutar --autorizado <dir_salida> <dir_congelado>
"""
import hashlib
import os
import importlib.util
import json
import shutil
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('comprobar_e4', HERE.parent / 'comprobar_e4.py')
e4 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(e4)

BASE_FROZEN = HERE.parent / 'congelado'
SEQUENCE = ['C5a_seguimiento_listado', 'C5b_seguimiento_total']
CASES = [case for case in e4.CASES if case['id'] in SEQUENCE]
LIMITS = {'max_calls_total': 30, 'max_calls_case': 15, 'budget_usd': 1.00}
# Validación de la síntesis configurable (llm_config 'synthesis'): Sol medium en la generación inicial y la
# corrección de la síntesis; el resto, como comprobar_e3.ENV. Producción conserva mini por defecto.
SYNTHESIS_ENV = {'SYNTHESIS_MODEL': 'gpt-6.1-sol', 'SYNTHESIS_EFFORT': 'medium'}


def code_version():
    current = e4.code_version()
    current[Path(__file__).resolve().relative_to(e4.e3.ROOT).as_posix()] = e4.e3.lf_sha256(__file__)
    return current


def sequence_references():
    """Solo lectura: las dos consultas de referencia de la secuencia (transacción READ ONLY)."""
    results =e4._read_only([(CASES[0]['reference']['sql'], None), (CASES[1]['reference']['sql'], None)])
    return {CASES[0]['id']: {'rows': sorted([str(n), str(s)] for n, s in results[0])},
            CASES[1]['id']: {'count': int(results[1][0][0])}}


def congelar(out_dir, base=BASE_FROZEN):
    out, base = Path(out_dir), Path(base)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    source = json.loads((base / 'indice.json').read_text(encoding='utf-8'))
    e4.e3.frozen_structures(base, source)
    (out / 'paginas').mkdir(parents=True)
    for page in source['pages']:
        name = f'{page["page_id"]}_v{page["version"]}.html'
        shutil.copyfile(base / 'paginas' / name, out / 'paginas' / name)
    current = code_version()
    index = {'code': current, 'pages': source['pages'], 'cases': CASES,
             'references': {case_id: source['references'][case_id] for case_id in SEQUENCE},
             'models_env': {**e4.e3.ENV, **SYNTHESIS_ENV}, 'limits': LIMITS,
             'base_frozen': {'dir': base.name, 'indice_sha256': e4.e3.lf_sha256(base / 'indice.json')},
             'code_changed_since_base': sorted(p for p in set(current) | set(source['code'])
                                               if current.get(p) != source['code'].get(p))}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'pages': len(index['pages']), 'references': index['references'],
                      'code_changed_since_base': index['code_changed_since_base']}, ensure_ascii=False))
    return index


def ejecutar(out_dir, frozen_dir, fetch=None, references=None, orchestrator_factory=None):
    out, frozen_dir = Path(out_dir), Path(frozen_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    index = json.loads((frozen_dir / 'indice.json').read_text(encoding='utf-8'))
    current = code_version()
    changed = sorted(p for p in set(index['code']) | set(current) if index['code'].get(p) != current.get(p))
    if changed:
        raise SystemExit(f'El código cambió desde la congelación: {changed[:5]}')
    if fetch is None:
        from backend.app.connectors.confluence import get_page_content as fetch
    for page in index['pages']:
        remote = (fetch(page['page_id']).get('version') or {}).get('number')
        if remote != page['version']:
            raise SystemExit(f'{page["page_id"]}: Confluence está en la versión {remote}; congelada {page["version"]}.')
    refs = (references or sequence_references)()
    if refs != index['references']:
        raise SystemExit('Las referencias cambiaron desde la congelación.')
    structures = e4.e3.frozen_structures(frozen_dir, index)
    out.mkdir(parents=True)
    conversations = e4.MemoryConversationDB()
    conversation_id = str(uuid.uuid4())  # una sola conversación para C5a y C5b
    summary = {'phase': 'E4 secuencia C5a → C5b', 'conversation_id': conversation_id,
               'code_sha256': hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest(),
               'cases': {}, 'calls': 0, 'cost_usd': 0.0}
    stopped = None
    for case in CASES:
        if stopped:
            summary['cases'][case['id']] = {'skipped': f'no ejecutado: {stopped}'}
            continue
        if case.get('after') and not summary['cases'].get(case['after'], {}).get('passes'):
            summary['cases'][case['id']] = {'skipped': f'no ejecutado: {case["after"]} no pasa'}
            continue
        case_out = out / case['id']
        case_out.mkdir()
        guard = e4.e3.Guard(case_out, max_calls=min(LIMITS['max_calls_case'], LIMITS['max_calls_total'] - summary['calls']),
                            budget_usd=round(LIMITS['budget_usd'] - summary['cost_usd'], 6))
        loads_before = len(conversations.loads)
        with patch.dict(os.environ, SYNTHESIS_ENV):
            result = e4.run_turn(case['question'], conversation_id, case_out, guard, structures, conversations,
                                 orchestrator_factory)
        checks = e4.evaluate(case, result, index['references'][case['id']], guard)
        loads = conversations.loads[loads_before:]
        if case.get('after'):
            checks['historial_del_turno_anterior_cargado'] = bool(loads) and loads[-1]['turns'] >= 1
        log = result['log'].splitlines()
        summary['calls'] += guard.calls
        summary['cost_usd'] = round(summary['cost_usd'] + guard.cost, 6)
        summary['cases'][case['id']] = {
            'passes': all(checks.values()), 'checks': checks, 'calls': guard.calls, 'cost_usd': round(guard.cost, 6),
            'seconds': result['seconds'], 'error': result['error'], 'history_loads': loads,
            'calls_by_format': [[r['model'], r['format']] for r in guard.records],
            'executed_sql': [((s.get('result') or {}).get('generated_sql')) for s in e4._steps(result['response'])
                             if s.get('tool') == 'sql_query'],
            # Diagnóstico, no criterio.
            'state_review_inconclusive': [l for l in log if l.startswith('[ANALYSIS STATE REVIEW INCONCLUSIVE]')],
            'state_corrections': sum(1 for l in log if l.startswith('[ANALYSIS STATE] Cambio rechazado')),
            'synthesis_corrections': [l for l in log if l.startswith('[SYNTHESIS CORRECTION]')]}
        if result['error'] and result['error'].startswith('E3Limit'):
            stopped = f'límite del arnés en {case["id"]} ({result["error"]})'
    summary['history_rows_in_memory'] = len(conversations.rows)
    summary['passes'] = all(c.get('passes') for c in summary['cases'].values())
    summary['stopped'] = stopped
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({k: (v if k != 'cases' else {c: {x: d.get(x) for x in ('passes', 'checks', 'calls', 'cost_usd',
                                                                           'skipped', 'state_review_inconclusive')}
                                                   for c, d in v.items()}) for k, v in summary.items()},
                     ensure_ascii=False, indent=1, default=str))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'congelar':
        congelar(sys.argv[2])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: repetir_c5.py congelar <dir> | ejecutar --autorizado <dir_salida> <dir_congelado>. '
                         'Sin autorización no se llama a nada.')
