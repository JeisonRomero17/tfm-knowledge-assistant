"""Mutantes de los periodos relativos, uno a uno, sobre una copia exportada de HEAD. Sin red, LLM ni base."""
import io
import subprocess
import tarfile
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
S = 'backend/app/services/structured_sql_service.py'
T = 'backend/app/services/text_to_sql_service.py'
E = 'backend/app/services/sql_executor.py'
Q = 'backend/app/services/sql_service.py'
X = 'backend/app/services/execution_scope_service.py'
CLASSES = ['PeriodosCompilacionTests', 'PeriodosActivacionIndebidaTests', 'PeriodosSeguimientoTests', 'PeriodosLimitesMostradosTests', 'PeriodosEjecutorTests', 'PeriodosConsultasExistentesTests']
MUTANTS = [
    ('hoy incluye mañana', S, "'CURRENT_DATE', 'CURRENT_DATE + 1'),\n)", "'CURRENT_DATE', 'CURRENT_DATE + 2'),\n)"),
    ('ayer incluye hoy', S, "'CURRENT_DATE - 1', 'CURRENT_DATE'),", "'CURRENT_DATE - 1', 'CURRENT_DATE + 1'),"),
    ('siete días son ocho', S, "'CURRENT_DATE - 6', 'CURRENT_DATE + 1'),", "'CURRENT_DATE - 7', 'CURRENT_DATE + 1'),"),
    ('semana de seis días', S, "f'{_WEEK_START} + 7'),", "f'{_WEEK_START} + 6'),"),
    ('frontera inferior excluida', S, "predicates.append(f'{expression} >= {lower} AND {expression} < {upper}' if lower", "predicates.append(f'{expression} > {lower} AND {expression} < {upper}' if lower"),
    ('sin acreditación', S, "if accredited is None or accredited['value_source'] != source:", 'if False:'),
    ('admite otro periodo', S, "if accredited is None or accredited['value_source'] != source:", 'if accredited is None:'),
    ('cualquier operador', S, "if condition['operator'] != accredited['operator'] or condition['values'] or", "if condition['values'] or"),
    ('admite valores', S, "if condition['operator'] != accredited['operator'] or condition['values'] or", "if condition['operator'] != accredited['operator'] or"),
    ('ignora otra expresión temporal', S, "if len(found) != 1 or OTHER_TIME_EXPRESSION.search(remaining) or (strict and re.search(r'\\d', remaining)):", "if len(found) != 1:"),
    ('admite dos periodos', S, "if len(found) != 1 or OTHER_TIME_EXPRESSION.search(remaining)", "if not found or OTHER_TIME_EXPRESSION.search(remaining)"),
    ('ignora la negación', S, "return None if re.search(NEGATION_BEFORE, original[:start].casefold()) else (source, matched)", 'return (source, matched)'),
    ('la cifra del periodo exige valor', S, "                expected_numbers -= numbers(condition.get('value_quote'))\n", '                pass\n'),
    ('seguimiento sin acreditar', S, "return accredited_temporal_bound(key, criterion, None if kept else question)", 'return accredited_temporal_bound(key, criterion, question)'),
    ('tipo en SQL completo', T, '        payload.pop("accredited_temporal_bounds", None)\n', ''),
    ('no lee los límites', E, '            if relative_bounds:\n', '            if False:\n'),
    ('no pasa los límites', Q, '**({"relative_bounds": bounds} if bounds else {})', ''),
    ('muestra límites sin comprobar', X, 'if bound is None or not reference.get("day_verified"):', 'if bound is None:'),
    ('inventa un límite ausente', X, 'if bound is None or not reference.get("day_verified"):', 'if not reference.get("day_verified"):'),
    ('sin la zona', X, "end = f\"{bound['to']} 00:00 UTC (excluido)\"", "end = f\"{bound['to']}\""),
]


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', 'verificar_periodos_relativos.py', *CLASSES]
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
    import sys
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
