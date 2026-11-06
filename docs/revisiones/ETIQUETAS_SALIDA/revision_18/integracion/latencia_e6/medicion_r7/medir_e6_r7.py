"""Medición de E6 completo por POST /api/query con referencia_r7 (NO EJECUTADA sin autorización).

Reutiliza validar_http.py sin cambiar su registrador (no altera solicitudes ni añade reintentos), su contabilidad, sus
paradas previas ni los criterios de E6. Solo fija la batería: E6 en 3 conversaciones nuevas, en un mismo servidor, cada
una solo si la anterior pasó todos sus criterios. La comprobación de código exige referencia_r7.

Después, `analizar` resume cada ejecución (ver analizar_medicion.py).

Uso, desde prototype/ (con .env cargado por el lanzador, sin mostrarlo), con el puerto 8001 libre:
    python -X utf8 docs/…/e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VALIDACION = HERE.parents[1] / 'validacion_http'
_spec = importlib.util.spec_from_file_location('validar_http', VALIDACION / 'validar_http.py')
vh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vh)

RUNS = ['E6_r1', 'E6_r2', 'E6_r3']
vh.TURNS = [{'id': run, 'kind': 'e6', 'question': vh.e3.QUESTION_E6, **({'requires_passed': RUNS[i - 1]} if i else {})}
            for i, run in enumerate(RUNS)]
vh.LIMITS = {'budget_usd': 3.50, 'max_attempts': 60}

if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        vh.ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: medir_e6_r7.py ejecutar --autorizado <dir_salida>. '
                         'Sin autorización no se arranca ni se llama a nada.')
