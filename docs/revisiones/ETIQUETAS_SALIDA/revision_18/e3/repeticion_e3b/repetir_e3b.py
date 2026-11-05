"""Repetición ÚNICA de E3b (NO EJECUTADA) tras la opción 1, sin repetir E3a.

E3b: «¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?», una vez, por `OrchestratorService.ask`, con el
mismo arnés de la 2.ª E3 (`comprobar_e3.py`, sin modificar): guarda de todas las responses.parse (tarifas, peor
caso antes de cada llamada, 32 000 tokens de salida en Sol, sin reintentos del SDK, respuestas guardadas sin
claves), mismos modelos (`comprobar_e3.ENV`: Sol medium en generación/reparación SQL y en las etapas documentales;
gpt-5.4-mini en el resto), mismo aislamiento (turno y consulta pendiente capturados en memoria; almacén documental
en memoria; PostgreSQL y Confluence solo en lectura) y mismos 6 criterios (`comprobar_e3.evaluate_e3b`).

E3a no se ejecuta: su validación (2.ª E3, `ejecucion_2/`) se conserva. La congelación parte de `congelado_2`
(mismas páginas, versiones y filas de referencia) y fija la huella del código nuevo. Antes de llamar: código igual
al congelado, cada página de Confluence en su versión y la consulta de referencia igual a las filas congeladas
(lecturas gratuitas); si algo difiere, se detiene sin llamar.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> congelar <dir>            (sin red ni LLM)
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> ejecutar --autorizado <dir_salida> <dir_congelado>
"""
import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
E3_DIR = HERE.parent
_spec = importlib.util.spec_from_file_location('comprobar_e3', E3_DIR / 'comprobar_e3.py')
e3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(e3)

BASE_FROZEN = E3_DIR / 'congelado_2'
LIMITS = {'max_calls': 15, 'budget_usd': 1.00}  # los mismos que la E3b autorizada en la 2.ª E3


def code_version():
    current = e3.code_version()
    current[Path(__file__).resolve().relative_to(e3.ROOT).as_posix()] = e3.lf_sha256(__file__)
    return current


def congelar(out_dir, base=BASE_FROZEN):
    """Sin red ni LLM: copia páginas, pregunta y referencia de `congelado_2` y fija la huella del código actual."""
    out, base = Path(out_dir), Path(base)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    source = json.loads((base / 'indice.json').read_text(encoding='utf-8'))
    e3.frozen_structures(base, source)  # las páginas congeladas siguen intactas
    (out / 'paginas').mkdir(parents=True)
    for page in source['pages']:
        name = f'{page["page_id"]}_v{page["version"]}.html'
        shutil.copyfile(base / 'paginas' / name, out / 'paginas' / name)
    current = code_version()
    index = {'code': current, 'pages': source['pages'], 'question': source['questions']['e3b'],
             'reference_e3b': source['reference_e3b'], 'models_env': e3.ENV, 'limits': LIMITS,
             'base_frozen': {'dir': base.name, 'indice_sha256': e3.lf_sha256(base / 'indice.json')},
             'code_changed_since_base': sorted(p for p in set(current) | set(source['code'])
                                               if current.get(p) != source['code'].get(p))}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'pages': len(index['pages']), 'code_changed_since_base': index['code_changed_since_base'],
                      'reference_e3b': index['reference_e3b']['rows']}, ensure_ascii=False))
    return index


def ejecutar(out_dir, frozen_dir, fetch=None, reference=None, orchestrator_factory=None):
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
    rows = (reference or e3.reference_plain)()
    if sorted(rows) != sorted(index['reference_e3b']['rows']):
        raise SystemExit(f'La consulta de referencia cambió: {rows} frente a {index["reference_e3b"]["rows"]}.')
    structures = e3.frozen_structures(frozen_dir, index)
    out.mkdir(parents=True)
    (out / 'e3b').mkdir()
    guard = e3.Guard(out / 'e3b', **LIMITS)
    result = e3.run_question(index['question'], out / 'e3b', guard, structures, orchestrator_factory)
    checks, data = e3.evaluate_e3b(result, index['reference_e3b']['rows'], guard)
    log = (out / 'e3b' / 'log.txt').read_text(encoding='utf-8').splitlines()
    summary = {'phase': 'E3b (repetición única tras la opción 1)', 'passes': all(checks.values()), 'checks': checks,
               'calls': guard.calls, 'cost_usd': round(guard.cost, 6), 'seconds': result['seconds'],
               'error': result['error'], 'captured_in_memory': result['captured'],
               'executed_sql': data.get('generated_sql'), 'repaired': data.get('sql_repaired'),
               'repair_error': data.get('repair_error'),
               'calls_by_format': [[r['model'], r['format']] for r in guard.records],
               # Diagnóstico, no criterio: la vía elegida y si la decidió la comprobación de capacidades.
               'generation_mode': [line for line in log if line.startswith('[SQL GENERATION MODE]')],
               'structured_capability': [line for line in log if line.startswith('[SQL STRUCTURED CAPABILITY]')],
               'code_sha256': hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest(),
               'e3a': 'no ejecutada (se conserva la validación de la 2.ª E3)'}
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({k: summary[k] for k in ('passes', 'checks', 'calls', 'cost_usd', 'generation_mode',
                                              'structured_capability', 'error')}, ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'congelar':
        congelar(sys.argv[2])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: repetir_e3b.py congelar <dir> | ejecutar --autorizado <dir_salida> <dir_congelado>. '
                         'Sin autorización no se llama a nada.')
