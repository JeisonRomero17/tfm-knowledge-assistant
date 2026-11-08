"""Revalidación de referencia_r9: solo T1, T2 y E6 (NO EJECUTADA sin autorización expresa). Plan: PREPARACION.md.

Reutiliza sin cambios el arnés de revalidacion_r8 (criterios, registrador y contabilidad), con otra congelación, solo las fases pendientes y sus límites.

Uso, desde prototype/ (el lanzador carga .env sin mostrarlo), con PostgreSQL activo:
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> congelar
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('revalidacion_r8_base', HERE.parent / 'revalidacion_r8' / 'revalidacion_r8.py')
rv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rv)

BOUND_CHECK = rv.CIERRE / 'zona' / 'comprobar_antes_de_hoy.py'
rv.FROZEN = HERE / 'congelado' / 'indice.json'
rv.GLOBAL_LIMITS = {'budget_usd': 5.00, 'max_attempts': 90, 'max_requests': 5}
rv.PHASES = [phase for phase in rv.PHASES if phase['id'] in ('F3_temporal', 'F4_e6')]
_base_files = rv.harness_files
rv.harness_files = lambda: [Path(__file__), rv.Path(_spec.origin), BOUND_CHECK, *[p for p in _base_files() if p.resolve() != Path(_spec.origin).resolve()]]


def temporal_checks(out):
    """Las dos comprobaciones específicas, solo lectura: el día UTC y el límite «antes de hoy» con su frontera."""
    results = []
    for script, name in ((rv.DAY_CHECK, 'comprobar_dia_utc.txt'), (BOUND_CHECK, 'comprobar_antes_de_hoy.txt')):
        done = subprocess.run([sys.executable, '-X', 'utf8', str(script)], capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=rv.e3.ROOT,
                              env={**os.environ, 'PYTHONUTF8': '1'})
        (out / name).write_text(done.stdout + done.stderr, encoding='utf-8')
        results.append(done.returncode == 0)
    return all(results)


rv.default_temporal_check = temporal_checks

if __name__ == '__main__':
    if sys.argv[1:] == ['congelar']:
        rv.congelar()
    elif len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        rv.ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: revalidacion_r9.py congelar | ejecutar --autorizado <dir_salida>. Sin autorización no se arranca ni se llama a nada.')
