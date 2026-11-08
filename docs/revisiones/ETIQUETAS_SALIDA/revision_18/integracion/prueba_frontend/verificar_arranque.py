"""Comprobación gratuita antes de arrancar el backend para probar desde el frontend (sin LLM ni red).

Versión vigente: la de ../validacion_http/codigo.py (referencia_r7). Usa la misma comprobación que el servidor de la
validación por POST /api/query:
1. backend/app/**/*.py (sin copias « OLD») y backend/main.py idénticos a la referencia vigente;
2. las 8 variables de modelo del proceso iguales a las de esa referencia, y llm_config.request_options las resuelve así
   en cada etapa;
3. opcional, con --salud URL: GET <URL>/api/health del servidor ya arrancado (gratuito);
4. opcional, con --cargar-env FICHERO: carga ese fichero sin mostrarlo y sin sustituir las variables del proceso, para
   comprobar la configuración definida en .env.

No lee ni muestra .env: las variables de modelo deben estar en el entorno del proceso, que tiene precedencia sobre .env
porque el backend llama a load_dotenv() sin override.

Historial: la ejecución 1 de la prueba manual usó la versión que exigía referencia_r4 (commit 6aff630); la ejecución 2,
la que exigía referencia_r5 (commit ef3c529).

Uso, desde prototype/, en la misma consola en la que se arrancará uvicorn:
    ..\\.venv\\Scripts\\python.exe -X utf8 docs\\revisiones\\ETIQUETAS_SALIDA\\revision_18\\integracion\\prueba_frontend\\verificar_arranque.py [--salud http://127.0.0.1:8001]
"""
import importlib.util
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, '.')
INTEGRACION = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


codigo = load('codigo', INTEGRACION / 'validacion_http' / 'codigo.py')
MODELS = json.loads(codigo.REFERENCE.read_text(encoding='utf-8'))['models_env']


def main(argv):
    if '--cargar-env' in argv:
        from dotenv import load_dotenv
        load_dotenv(argv[argv.index('--cargar-env') + 1], override=False)
    problems = codigo.problems(MODELS)
    report = {'referencia': codigo.REFERENCE.parent.name, 'problemas': problems,
              'huella_backend': codigo.backend_digest()[:16],
              'variables_proceso': {name: os.environ.get(name) for name in MODELS}}
    checks = {f'codigo_y_modelos_de_{codigo.REFERENCE.parent.name}': not problems}
    if '--salud' in argv:
        url = argv[argv.index('--salud') + 1].rstrip('/') + '/api/health'
        with urllib.request.urlopen(url, timeout=10) as response:
            report['salud'] = json.loads(response.read().decode('utf-8'))
        checks['servidor_responde'] = report['salud'].get('status') == 'ok'
    report['checks'] = checks
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if not all(checks.values()):
        raise SystemExit(f'NO ARRANCAR: la configuración no es la validada ({codigo.REFERENCE.parent.name}).')
    print(f'OK: código de {codigo.REFERENCE.parent.name} y modelos validados.')


if __name__ == '__main__':
    main(sys.argv[1:])
