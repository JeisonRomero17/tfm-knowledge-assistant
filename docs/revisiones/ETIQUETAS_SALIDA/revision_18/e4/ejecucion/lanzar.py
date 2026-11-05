"""Carga prototype/.env en el entorno del proceso (sin mostrarlo) y ejecuta el arnés de E4 sin cambios con los
argumentos dados (congelar --autorizado <dir> | ejecutar --autorizado <dir_salida> <dir_congelado>)."""
import os
import runpy
import sys
from pathlib import Path

from dotenv import load_dotenv

env_file, harness, *args = sys.argv[1:]
load_dotenv(env_file, override=False)
if not os.environ.get('OPENAI_API_KEY'):
    raise SystemExit('OPENAI_API_KEY no está definida tras cargar el .env indicado.')
print('credenciales: cargadas desde', Path(env_file).parent.name + '/.env', flush=True)
sys.argv = [harness, *args]
runpy.run_path(harness, run_name='__main__')
