"""Validación del seguimiento por POST /api/query con referencia_r6 (NO EJECUTADA): H2 → H3.

Reutiliza validar_http.py sin cambiar su registrador, su contabilidad conservadora, sus paradas previas, sus
solicitudes ni sus criterios. La comprobación de código (codigo.py) exige referencia_r6: el backend con la corrección
única de fragmentos SQL del planificador. Solo:
- restringe la batería a H2 (C5a, conversación nueva) y H3 (C5b, en la conversación de H2; solo si H2 pasa y su
  historial queda persistido);
- fija los límites: 3,00 USD y 30 intentos a OpenAI, reintentos del SDK incluidos.

Uso, desde prototype/ (con .env cargado por el lanzador, sin mostrarlo), con el puerto 8001 libre:
    python -X utf8 docs/…/e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('validar_http', HERE / 'validar_http.py')
vh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vh)

TURN_IDS = ['H2_c5a', 'H3_c5b']
vh.TURNS = [turn for turn in vh.TURNS if turn['id'] in TURN_IDS]
vh.LIMITS = {'budget_usd': 3.00, 'max_attempts': 30}

if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        vh.ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: seguimiento_r6.py ejecutar --autorizado <dir_salida>. '
                         'Sin autorización no se arranca ni se llama a nada.')
