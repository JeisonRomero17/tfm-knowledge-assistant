"""Validación real de los periodos sobre referencia_r12 (NO EJECUTADA sin autorización expresa). Casos, criterios y límites: los de validacion_periodos, sin cambios.

Uso, desde prototype/ (el lanzador carga .env sin mostrarlo), con PostgreSQL activo:
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> congelar
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('validacion_periodos_base', HERE.parent / 'validacion_periodos' / 'validacion_periodos.py')
vp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vp)
rv = vp.rv
rv.FROZEN = HERE / 'congelado' / 'indice.json'
_base_files = rv.harness_files
rv.harness_files = lambda: [Path(__file__), *_base_files()]

if __name__ == '__main__':
    if sys.argv[1:] == ['congelar']:
        rv.congelar()
    elif len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        rv.ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: validacion_periodos_r12.py congelar | ejecutar --autorizado <dir_salida>. Sin autorización no se arranca ni se llama a nada.')
