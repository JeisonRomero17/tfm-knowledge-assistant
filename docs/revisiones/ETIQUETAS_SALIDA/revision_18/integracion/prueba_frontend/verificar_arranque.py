"""Comprobación gratuita antes de arrancar el backend para la prueba desde el frontend (sin LLM ni red).

1. El código de backend/app es idéntico a referencia_r4 (el validado en V1 → V2) y backend/main.py, que
   referencia_r4 no cubre, no ha cambiado desde 834b49a.
2. Las 8 variables de modelo del proceso son las de la validación (v1v2_b/congelado/indice.json, models_env) y
   llm_config.request_options las resuelve así en cada etapa.
3. Opcional, con --salud URL: GET <URL>/api/health del servidor ya arrancado (gratuito).

No lee ni muestra .env: las variables de modelo deben estar en el entorno del proceso, que tiene precedencia sobre
.env porque el backend llama a load_dotenv() sin override.

Uso, desde prototype/, en la misma consola en la que se arrancará uvicorn:
    ..\\.venv\\Scripts\\python.exe -X utf8 docs\\revisiones\\ETIQUETAS_SALIDA\\revision_18\\integracion\\prueba_frontend\\verificar_arranque.py [--salud http://127.0.0.1:8001]
"""
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, '.')
INTEGRACION = Path(__file__).resolve().parents[1]
REFERENCE = INTEGRACION / 'referencia_r4' / 'indice.json'
FROZEN = INTEGRACION / 'v1v2_b' / 'congelado' / 'indice.json'
MAIN_PY_SHA256 = '69f4b68e36aea01cd40eaf494cca3619afc160634f53c7e7757cfd341940a5b4'  # backend/main.py, sin cambios desde 834b49a
STAGES = {'extraction': 'DOCUMENTARY_EXTRACTION', 'check': 'DOCUMENTARY_CHECK', 'sql_generation': 'SQL_GENERATION',
          'synthesis': 'SYNTHESIS'}


def lf_sha256(path):  # el mismo criterio que comprobar_e3.code_version (finales de línea normalizados)
    return hashlib.sha256(Path(path).read_bytes().decode('utf-8').replace(CRLF, LF).encode('utf-8')).hexdigest()


CRLF, LF = chr(13) + chr(10), chr(10)


def backend_code():  # el mismo alcance que comprobar_e3.code_version: backend/app/**/*.py sin copias « OLD»
    return {p.as_posix(): lf_sha256(p) for p in sorted(Path('backend').glob('app/**/*.py'))
            if '__pycache__' not in p.parts and ' OLD' not in p.name}


def main(argv):
    reference = {p: h for p, h in json.loads(REFERENCE.read_text(encoding='utf-8'))['code'].items()
                 if p.startswith('backend/')}
    current = backend_code()
    changed = sorted(p for p in set(reference) | set(current) if reference.get(p) != current.get(p))
    models = json.loads(FROZEN.read_text(encoding='utf-8'))['models_env']
    process = {name: os.environ.get(name) for name in models}
    from backend.app.core.llm_config import request_options
    resolved = {stage: request_options(stage) for stage in STAGES}
    expected = {stage: {'model': models[f'{prefix}_MODEL'], 'reasoning': {'effort': models[f'{prefix}_EFFORT']}}
                for stage, prefix in STAGES.items()}
    checks = {'backend_identico_a_referencia_r4': not changed,
              'main_py_sin_cambios': lf_sha256('backend/main.py') == MAIN_PY_SHA256,
              'variables_de_modelo_de_la_validacion': process == models,
              'etapas_resueltas_como_en_la_validacion': resolved == expected}
    report = {'checks': checks, 'ficheros_distintos': changed[:10], 'ficheros_backend': len(current),
              'variables_proceso': process, 'etapas': resolved}
    if '--salud' in argv:
        url = argv[argv.index('--salud') + 1].rstrip('/') + '/api/health'
        with urllib.request.urlopen(url, timeout=10) as response:
            report['salud'] = json.loads(response.read().decode('utf-8'))
        checks['servidor_responde'] = report['salud'].get('status') == 'ok'
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if not all(checks.values()):
        raise SystemExit('NO ARRANCAR: la configuración no es la validada.')
    print('OK: código de referencia_r4 y modelos de la validación V1 → V2.')


if __name__ == '__main__':
    main(sys.argv[1:])
