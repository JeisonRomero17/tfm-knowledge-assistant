"""Arranque real sin consultas en 127.0.0.1:8001 (sin llamadas a OpenAI) y detención solo del proceso propio."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PY = str(Path('..').resolve() / '.venv/Scripts/python.exe')
VALIDATED = {k: ('gpt-6.1-sol' if k.endswith('_MODEL') else 'medium') for k in (
    'DOCUMENTARY_EXTRACTION_MODEL', 'DOCUMENTARY_EXTRACTION_EFFORT', 'DOCUMENTARY_CHECK_MODEL', 'DOCUMENTARY_CHECK_EFFORT',
    'SQL_GENERATION_MODEL', 'SQL_GENERATION_EFFORT', 'SYNTHESIS_MODEL', 'SYNTHESIS_EFFORT')}
base = {k: v for k, v in os.environ.items() if k not in VALIDATED and k != 'LLM_PROFILE'}
base.update({'PYTHONUTF8': '1', 'PYTHONUNBUFFERED': '1'})


def start(name, extra, wait_ready):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        log_path = Path(folder) / 'log.txt'
        with open(log_path, 'w', encoding='utf-8') as log:
            process = subprocess.Popen([PY, '-X', 'utf8', '-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', '8001'],
                                       env={**base, **extra}, stdout=log, stderr=subprocess.STDOUT)
        health = None
        deadline = time.time() + 240
        while time.time() < deadline and process.poll() is None:
            text = log_path.read_text(encoding='utf-8', errors='replace')
            if wait_ready and 'Backend listo' in text:
                with urllib.request.urlopen('http://127.0.0.1:8001/api/health', timeout=10) as response:
                    health = json.loads(response.read().decode('utf-8'))
                break
            time.sleep(1)
        code = process.poll()
        if code is None:
            process.terminate()
            process.wait(timeout=30)
        text = log_path.read_text(encoding='utf-8', errors='replace')
    lines = [l[:600] for l in text.splitlines() if l.startswith(('[LLM CONFIG]', '[STARTUP] Backend listo')) or 'LLMConfigurationError' in l]
    print('===', name, '| salida anticipada:', code, '| salud:', health, '| BGE cargado:', 'Warm-up completado' in text)
    print('\n'.join(lines))


start('validated por proceso', VALIDATED, True)
start('incompleta: una sola etapa', {'SYNTHESIS_MODEL': 'gpt-6.1-sol'}, False)
start('perfil validated con un valor distinto', {**VALIDATED, 'LLM_PROFILE': 'validated', 'SYNTHESIS_EFFORT': 'high'}, False)
