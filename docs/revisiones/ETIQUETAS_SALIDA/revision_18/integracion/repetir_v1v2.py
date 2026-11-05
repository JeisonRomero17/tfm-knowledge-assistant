"""Repetición única de V1 → V2 del backend integrado (NO EJECUTADA), con el código de referencia_r4.

Reutiliza validar_integrado.py sin cambiar sus criterios, su guarda ni sus paradas previas; solo restringe la
batería a los dos turnos de E6 y fija sus límites:
  V1  E6 completo contra la referencia independiente (criterios de E3a), respuesta publicada, extracción de reglas
      y su persistencia en documentary_rules;
  V2  solo si V1 pasa: E6 de nuevo, en otra conversación, con las reglas recuperadas de la base sin extraerlas.
Los otros siete casos no se repiten.

Uso, desde prototype/ (con la clave y la base de .env cargadas por el lanzador, sin mostrarlas):
    python -X utf8 <este script> congelar --autorizado <dir>          (lecturas gratuitas)
    python -X utf8 <este script> ejecutar --autorizado <dir_salida> <dir_congelado>
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('validar_integrado', HERE / 'validar_integrado.py')
vi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vi)

TURN_IDS = ['V1_e6_extraccion', 'V2_e6_cache']
vi.TURNS = [turn for turn in vi.TURNS if turn['id'] in TURN_IDS]
vi.LIMITS = {'budget_usd': 2.00, 'max_calls_total': 80, 'max_calls_e6': 40, 'max_calls_case': 15}

if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'congelar' and sys.argv[2] == '--autorizado':
        vi.congelar(sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        vi.ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: repetir_v1v2.py congelar --autorizado <dir> | ejecutar --autorizado <dir_salida> '
                         '<dir_congelado>. Sin autorización no se lee ni se llama a nada.')
