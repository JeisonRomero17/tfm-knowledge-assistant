"""Mutantes del límite «antes de hoy», uno a uno, sobre una copia exportada de HEAD. Sin red, LLM ni base."""
import io
import subprocess
import tarfile
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
S = 'backend/app/services/structured_sql_service.py'
T = 'backend/app/services/text_to_sql_service.py'
Q = 'backend/app/services/sql_service.py'
CLASSES = ['AntesDeHoyCompilacionTests', 'AntesDeHoyActivacionIndebidaTests', 'ConteoEstructuradoObligatorioTests', 'FormatoSolicitudesTests']
MUTANTS = [
    ('frontera inclusiva', S, "predicates.append(f'{expression} < CURRENT_DATE')", "predicates.append(f'{expression} <= CURRENT_DATE')"),
    ('admite otro operador', S, "if condition['operator'] != 'lt' or condition['values'] or", "if condition['values'] or"),
    ('admite valores', S, "if condition['operator'] != 'lt' or condition['values'] or", "if condition['operator'] != 'lt' or"),
    ('admite cualquier columna', S, "    if 'timestamp' not in kind and kind != 'date':\n        raise ValueError(f'{key}: before_current_day solo se compara con columnas temporales.')\n", ''),
    ('sin exigir acreditación', S, "    if accredited is None:\n        raise ValueError(\n            f'{key}: before_current_day no está acreditado", "    if False:\n        raise ValueError(\n            f'{key}: before_current_day no está acreditado"),
    ('sin exigir la pregunta', S, "    if not reused and question is None:\n", '    if False:\n'),
    ('sin comprobar la pregunta', S, "    if question is not None and (not is_literal(evidence, question, USER_TEXT) or not _bound_text_is_clean(question)):\n        return None\n", ''),
    ('admite criterio documental', S, "if key == 'population' or not isinstance(criterion, dict) or criterion.get('origin') != 'user':", "if key == 'population' or not isinstance(criterion, dict):"),
    ('admite population', S, "if key == 'population' or not isinstance(criterion, dict) or criterion.get('origin') != 'user':", "if not isinstance(criterion, dict) or criterion.get('origin') != 'user':"),
    ('sin comprobar la cita', S, "if not _bound_text_is_clean(statement) or not _bound_text_is_clean(evidence):", 'if not _bound_text_is_clean(statement):'),
    ('sin comprobar la statement', S, "if not _bound_text_is_clean(statement) or not _bound_text_is_clean(evidence):", 'if not _bound_text_is_clean(evidence):'),
    ('ignora la negación', S, "and not re.search(NEGATION_BEFORE, text[:matches[0].start()].casefold()))", ')'),
    ('ignora otras expresiones', S, "return (len(matches) == 1 and not OTHER_TIME_EXPRESSION.search(text)\n", 'return (len(matches) == 1\n'),
    ('la reparación retira el operando', S, "if c.get('values') or c.get('value_source') == 'before_current_day']", "if c.get('values')]"),
    ('tipo ofrecido a todos', T, 'if payload.get("accredited_temporal_bounds") else {}', 'if True else {}'),
    ('sin acreditar en la solicitud', T, '            payload["accredited_temporal_bounds"] = bounds\n', '            pass\n'),
    ('SQL libre permitido al recuento', Q, 'if structured is None and is_simple_count_query(', 'if False and is_simple_count_query('),
]


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', 'verificar_limite_temporal_estructurado.py', *CLASSES]
    done = subprocess.run(args, cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=240)
    return done.returncode, ' '.join(l for l in (done.stdout + done.stderr).splitlines() if l.startswith(('OK', 'FAILED', 'Ran ')))


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    folder = Path(temp) / 'copia'
    folder.mkdir()
    archive = subprocess.run(['git', 'archive', 'HEAD'], cwd=REPO, capture_output=True, check=True).stdout
    tarfile.open(fileobj=io.BytesIO(archive)).extractall(folder, filter='data')
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    survived = []
    for name, path, old, new in MUTANTS:
        target = folder / path
        raw = target.read_bytes().decode('utf-8')
        crlf = '\r\n' in raw
        s = raw.replace('\r\n', '\n')
        assert s.count(old) == 1, (name, s.count(old))
        changed = s.replace(old, new)
        target.write_bytes((changed.replace('\n', '\r\n') if crlf else changed).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:60], flush=True)
        survived += [] if code else [name]
        target.write_bytes(raw.encode('utf-8'))
    print('sobreviven:', survived)
