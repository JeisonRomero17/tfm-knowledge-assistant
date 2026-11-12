"""Código y modelos de la validación por HTTP: backend idéntico a la referencia vigente y variables de modelo validadas.

Referencia vigente: referencia_r20 (r19 + propagación de NULL frente a un CASE de constantes). referencia_r19 = r18 + la corrección del plan solo ante autodependencias y conservando las dependencias válidas. referencia_r18 = (r17 + periodo acreditado para el revisor del estado, D10 con keys mixtas y corrección única de identidad del plan). referencia_r17 = r16 + revisor del estado tipado y citas por tramo del plan de salida. referencia_r16 = r15 + correcciones de los fallos de la batería de mediciones. referencia_r15 = r14 + coherencia del estado actual y salida de aclaración. referencia_r14 = r13 + cierre del flujo temporal. referencia_r13 = r12 + periodo sin key propia dentro de la corrección única. referencia_r12 = r11 + literales temporales explícitos y guarda del periodo perdido. referencia_r11 = r10 + periodos relativos. referencia_r10 = r9 + texto completo de «antes de hoy» en «Criterios aplicados». referencia_r9 = r8 + límite estructurado «antes de hoy». referencia_r8 = r7 + cierre previo a las mediciones. referencia_r7 = r6 + M1: propagación de NULL con INTERVAL literal. Las ejecuciones de salida/ y
salida_h2h3/ se hicieron con referencia_r5 (commit ef3c529); salida_seguimiento_r6/, con referencia_r6 (commit c86ead4).

Mismo criterio de huella que comprobar_e3.code_version: backend/app/**/*.py (sin copias « OLD») con los finales de
línea normalizados, más backend/main.py (el punto de entrada del servidor).
"""
import hashlib
import json
import os
from pathlib import Path

INTEGRACION = Path(__file__).resolve().parents[1]
REFERENCE = INTEGRACION / 'referencia_r20' / 'indice.json'
CRLF, LF = chr(13) + chr(10), chr(10)


def lf_sha256(path):
    return hashlib.sha256(Path(path).read_bytes().decode('utf-8').replace(CRLF, LF).encode('utf-8')).hexdigest()


def backend_code():
    files = [p for p in sorted(Path('backend').glob('app/**/*.py'))
             if '__pycache__' not in p.parts and ' OLD' not in p.name]
    files.append(Path('backend/main.py'))
    return {p.as_posix(): lf_sha256(p) for p in files}


def backend_digest():
    return hashlib.sha256(json.dumps(backend_code(), sort_keys=True).encode('utf-8')).hexdigest()


def problems(models):
    """Lista de problemas (vacía si el código es el de la referencia vigente y los modelos del proceso son los validados)."""
    reference = json.loads(REFERENCE.read_text(encoding='utf-8'))
    found = []
    current = backend_code()
    changed = sorted(p for p in set(current) | set(reference['code']) if current.get(p) != reference['code'].get(p))
    if changed:
        found.append(f'backend distinto de {REFERENCE.parent.name}: {changed[:5]}')
    if reference['models_env'] != models:
        found.append(f'los modelos del servidor no son los de {REFERENCE.parent.name}')
    process = {name: os.environ.get(name) for name in models}
    if process != models:
        found.append(f'variables de modelo del proceso distintas: {process}')
    from backend.app.core.llm_config import request_options
    for stage, prefix in (('extraction', 'DOCUMENTARY_EXTRACTION'), ('check', 'DOCUMENTARY_CHECK'),
                          ('sql_generation', 'SQL_GENERATION'), ('synthesis', 'SYNTHESIS')):
        expected = {'model': models[f'{prefix}_MODEL'], 'reasoning': {'effort': models[f'{prefix}_EFFORT']}}
        if request_options(stage) != expected:
            found.append(f'etapa {stage} resuelta como {request_options(stage)}')
    return found
