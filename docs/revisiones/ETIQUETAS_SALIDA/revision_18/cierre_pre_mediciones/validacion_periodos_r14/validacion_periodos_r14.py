"""Validación real mínima de referencia_r14: solo P8, con su referencia corregida (NO EJECUTADA sin autorización expresa).

El arnés original y el resultado de r13 no se modifican. La evidencia de P1 a P7 se reutiliza: PREPARACION.md explica por qué sigue siendo válida.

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

# core/schema_registry.py: «'Casos abiertos' incluye OPEN e IN_PROGRESS». El criterio original exigía solo OPEN.
OPEN_STATES = ('OPEN', 'IN_PROGRESS')
P8 = next(case for case in vp.CASES if case['id'] == 'P8')
P8['reference_sql'] = "SELECT count(*) FROM support.cases c WHERE c.status IN ('OPEN', 'IN_PROGRESS')"
P8['filters'] = [['"status" IN (\'OPEN\', \'IN_PROGRESS\')', '"status" IN (\'IN_PROGRESS\', \'OPEN\')']]
P8.pop('requires_passed', None)

rv.FROZEN = HERE / 'congelado' / 'indice.json'
rv.GLOBAL_LIMITS = {'budget_usd': 2.00, 'max_attempts': 20, 'max_requests': 1}
rv.PHASES = [{'id': 'F_p8', 'budget_usd': 2.00, 'max_attempts': 20, 'turns': [P8]}]
_base_files = rv.harness_files
rv.harness_files = lambda: [Path(__file__), HERE / 'comprobar_referencia_p8.py', *_base_files()]

if __name__ == '__main__':
    if sys.argv[1:] == ['congelar']:
        rv.congelar()
    elif len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        rv.ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: validacion_periodos_r14.py congelar | ejecutar --autorizado <dir_salida>. Sin autorización no se arranca ni se llama a nada.')
