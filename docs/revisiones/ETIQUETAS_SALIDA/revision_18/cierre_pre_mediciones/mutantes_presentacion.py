"""Mutantes del texto de «antes de hoy», uno a uno, sobre una copia exportada de HEAD. Sin red, LLM ni base."""
import io
import subprocess
import tarfile
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
F = 'backend/app/services/execution_scope_service.py'
MUTANTS = [
    ('vuelve el texto incompleto', 'if condition.get("value_source") == "before_current_day":', 'if False:'),
    ('afirma un día sin comprobar', 'if reference.get("day_verified")\n', 'if reference.get("transaction_day_utc", "x")\n'),
    ('cambia otros menor que', 'if condition.get("value_source") == "before_current_day":', 'if operator == "lt":'),
]


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', 'verificar_limite_temporal_estructurado.py', 'PresentacionAntesDeHoyTests']
    done = subprocess.run(args, cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=240)
    return done.returncode, ' '.join(l for l in (done.stdout + done.stderr).splitlines() if l.startswith(('OK', 'FAILED', 'Ran ')))


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    folder = Path(temp) / 'copia'
    folder.mkdir()
    tarfile.open(fileobj=io.BytesIO(subprocess.run(['git', 'archive', 'HEAD'], cwd=REPO, capture_output=True, check=True).stdout)).extractall(folder, filter='data')
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    target = folder / F
    raw = target.read_bytes().decode('utf-8')
    crlf = '\r\n' in raw
    source = raw.replace('\r\n', '\n')
    survived = []
    for name, old, new in MUTANTS:
        assert source.count(old) == 1, name
        changed = source.replace(old, new)
        target.write_bytes((changed.replace('\n', '\r\n') if crlf else changed).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:60], flush=True)
        survived += [] if code else [name]
    print('sobreviven:', survived)
