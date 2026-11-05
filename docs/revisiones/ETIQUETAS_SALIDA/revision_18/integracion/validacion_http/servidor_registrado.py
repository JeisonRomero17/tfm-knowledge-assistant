"""Servidor real con el registrador instalado (lo arranca validar_http.py; no se usa a mano).

Equivale a `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001` (sin --reload), con las 8 variables
de modelo de la validación en el entorno del proceso (como en prueba_frontend/INSTRUCCIONES.md) y el registrador
instalado antes de importar la aplicación. Antes de arrancar comprueba el código (referencia_r5) y los modelos.

Uso: python -X utf8 servidor_registrado.py --autorizado <dir_registro> <presupuesto_usd> <max_intentos>
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
MODELS = {
    'DOCUMENTARY_EXTRACTION_MODEL': 'gpt-6.1-sol', 'DOCUMENTARY_EXTRACTION_EFFORT': 'medium',
    'DOCUMENTARY_CHECK_MODEL': 'gpt-6.1-sol', 'DOCUMENTARY_CHECK_EFFORT': 'medium',
    'SQL_GENERATION_MODEL': 'gpt-6.1-sol', 'SQL_GENERATION_EFFORT': 'medium',
    'SYNTHESIS_MODEL': 'gpt-6.1-sol', 'SYNTHESIS_EFFORT': 'medium',
}
PORT = 8001


def main(argv):
    if len(argv) != 4 or argv[0] != '--autorizado':
        raise SystemExit('Uso: servidor_registrado.py --autorizado <dir_registro> <presupuesto_usd> <max_intentos>. '
                         'Sin autorización no se arranca nada.')
    out, budget, attempts = Path(argv[1]), float(argv[2]), int(argv[3])
    os.environ.update(MODELS)
    import importlib.util
    spec = importlib.util.spec_from_file_location('codigo', HERE / 'codigo.py')
    codigo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(codigo)
    problems = codigo.problems(MODELS)
    if problems:
        raise SystemExit(f'NO ARRANCAR: {problems}')
    spec = importlib.util.spec_from_file_location('registrador', HERE / 'registrador.py')
    registrador = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(registrador)
    recorder = registrador.Registrador(out, budget, attempts).install()
    (out / 'listo.json').write_text(json.dumps({
        'pid': os.getpid(), 'port': PORT, 'budget_usd': budget, 'max_attempts': attempts,
        'models_env': {k: os.environ.get(k) for k in MODELS}, 'backend_code_sha256': codigo.backend_digest(),
    }, ensure_ascii=False, indent=1), encoding='utf-8')
    import uvicorn
    uvicorn.run('backend.main:app', host='127.0.0.1', port=PORT)
    recorder.uninstall()


if __name__ == '__main__':
    main(sys.argv[1:])
