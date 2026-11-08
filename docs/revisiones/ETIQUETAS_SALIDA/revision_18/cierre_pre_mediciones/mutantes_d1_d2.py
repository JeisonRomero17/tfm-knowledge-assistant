"""Mutantes de D1 y D2, uno a uno, sobre una copia exportada de HEAD. Sin red, LLM ni base."""
import io
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
S = 'backend/app/services/structured_sql_service.py'
O = 'backend/app/services/orchestrator_service.py'
A = 'backend/app/services/analysis_state_service.py'
CLASSES = ['LiteralesTemporalesTests', 'SecuenciaPeriodoPerdidoTests', 'EstadoActualHoyTests', 'CorreccionPeriodoPropioTests']
MUTANTS = [
    ('literal sin validar', S, "                validate_temporal_literals(key, name, columns[name].get('type'), values)\n", ''),
    ('sin validar el calendario', S, "                datetime.fromisoformat(text.replace('Z', '+00:00'))\n", '                pass\n'),
    ('timestamp admite zona', S, "'timestamp' if 'timestamp' in kind else None)", "'timestamptz' if 'timestamp' in kind else None)"),
    ('date admite hora', S, "family = ('date' if kind == 'date' else", "family = ('timestamp' if kind == 'date' else"),
    ('solo el primer valor', S, '    for value in values:\n        text = str(value).strip()', '    for value in values[:1]:\n        text = str(value).strip()'),
    ('guarda desactivada', O, '                if lost_periods:\n', '                if False:\n'),
    ('aclaración se vuelve fallo', O, '                    if temporal_reading(fragment) == "ambiguous":\n', '                    if False:\n'),
    ('population cuenta como periodo', S, "if key != 'population' and isinstance(criterion, dict) and criterion.get('origin') == 'user']", "if isinstance(criterion, dict) and criterion.get('origin') == 'user']"),
    ('criterio documental cuenta', S, "if key != 'population' and isinstance(criterion, dict) and criterion.get('origin') == 'user']", "if key != 'population' and isinstance(criterion, dict)]"),
    ('estado exige periodo', S, "    if temporal_reading(question) in (None, 'state'):\n        return []\n", "    if temporal_reading(question) is None:\n        return []\n"),
    ('estado ofrece el tipo', S, "    if question is not None and temporal_reading(question) == 'state':\n        return None\n", ''),
    ('hecho leído como estado', S, "    if EVENT_WORDS.search(question) or len(mentions) > 1 or mentions[0][0] != 'current_day':\n", "    if len(mentions) > 1 or mentions[0][0] != 'current_day':\n"),
    ('ayer leído como estado', S, "    if EVENT_WORDS.search(question) or len(mentions) > 1 or mentions[0][0] != 'current_day':\n", "    if EVENT_WORDS.search(question) or len(mentions) > 1:\n"),
    ('clave acreditada sin tipo', S, "            if required and not any(c.get('value_source') == required['value_source'] for c in binding['conditions']):\n", '            if False:\n'),
    ('corrección sin nombrar el periodo', A, '                            + temporal_period_hint(question)\n', ''),
    ('D3: resolve no detecta', A, '                if temporal_reading(question) == "event":\n', '                if False:\n'),
    ('D3: resolve corrige lo ambiguo', A, '                if temporal_reading(question) == "event":\n', '                if temporal_reading(question) in ("event", "ambiguous"):\n'),
    ('D3: pista en lectura ambigua', S, "    if temporal_reading(question) != 'event':\n        return ''\n", "    if temporal_reading(question) in (None, 'state'):\n        return ''\n"),
    ('D3: revisa antes de rechazar', A, '                            raise ValueError(lost_period_message(lost_periods))\n', '                            review_analysis_state(self.client, self.model, question, {}, candidate, sql_capabilities, catalog, None, None); raise ValueError(lost_period_message(lost_periods))\n'),
]


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', 'verificar_periodos_robustez.py', *CLASSES]
    done = subprocess.run(args, cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=240)
    return done.returncode, ' '.join(l for l in (done.stdout + done.stderr).splitlines() if l.startswith(('OK', 'FAILED', 'Ran ')))


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    folder = Path(temp) / 'copia'
    folder.mkdir()
    tarfile.open(fileobj=io.BytesIO(subprocess.run(['git', 'archive', 'HEAD'], cwd=REPO, capture_output=True, check=True).stdout)).extractall(folder, filter='data')
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    survived = []
    for name, path, old, new in [m for m in MUTANTS if not sys.argv[1:] or m[0] in sys.argv[1:]]:
        target = folder / path
        raw = target.read_bytes().decode('utf-8')
        crlf = '\r\n' in raw
        source = raw.replace('\r\n', '\n')
        assert source.count(old) == 1, (name, source.count(old))
        changed = source.replace(old, new)
        target.write_bytes((changed.replace('\n', '\r\n') if crlf else changed).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:60], flush=True)
        survived += [] if code else [name]
        target.write_bytes(raw.encode('utf-8'))
    print('sobreviven:', survived)
