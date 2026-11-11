"""Tercera tanda: P1 y P7 de la revalidación. Mutantes de las correcciones, uno a uno, sobre una copia exportada de HEAD. Sin red, LLM ni base.

Uso, desde prototype/: ..\\.venv\\Scripts\\python.exe -X utf8 <este script> [nombre del mutante ...]
"""
import io
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
O = 'backend/app/services/orchestrator_service.py'
A = 'backend/app/services/analysis_state_service.py'
S = 'backend/app/services/structured_sql_service.py'
T = 'backend/app/services/text_to_sql_service.py'
Q = 'backend/app/services/sql_service.py'
V = 'backend/app/services/sql_semantic_validator_service.py'
P = 'backend/app/services/planner_service.py'
CLASSES = ['RevalP1RevisorEstadoTests', 'RevalP7CitaTests', 'RevalConservacionTests', 'RevalContratosRevisionTests']
MUTANTS = [
    # P1: revisor del estado
    ('errores sin los defectos tipificados', A, '    defect_errors = review_defect_errors(review)\n', '    defect_errors = []\n'),
    ('contradicción ignorada', A, '    errors = list(review.errors) + review_contradictions(review)\n', '    errors = list(review.errors)\n'),
    ('comprobación defect sin defecto ignorada', A, '        if check.status == "defect" and (check.scope_id, check.key) not in declared:\n', '        if False:\n'),
    ('valid=false sin defectos no es contradictorio', A, '    if not review.valid and not errors and not only_inconclusive and review.criterion_checks:\n', '    if False:\n'),
    ('errors vuelve al esquema del estado', A, '         "population_issues", "valid"], ["errors"]))', '         "population_issues", "valid"], []))'),
    ('comprobaciones del estado al final', A, '        ["criterion_checks", "defects", "population_composition",', '        ["defects", "population_composition",'),
    ('mensaje sin fragmento', A, '            parts.append(f"fragmento=«{item.fragment}»")\n', '            pass\n'),
    ('defecto sin key ni restricción ausente', A, '        parts = [f"scope_id={item.scope_id}", f"key={item.key}" if item.key else "restricción ausente"]',
     '        parts = [f"scope_id={item.scope_id}"]'),
    # P7: citas por tramo
    ('sin palabras numeradas', T, '    request = {**payload, "question_words": question_words(payload["current_question"])}\n', '    request = dict(payload)\n'),
    ('sin cita desde el tramo', T, '        plan = with_span_quotes(plan_format.model_validate(response.output_parsed.model_dump()), payload["current_question"])\n',
     '        plan = plan_format.model_validate(response.output_parsed.model_dump())\n'),
    ('tramo sin comprobar el rango', T, '    if type(start) is not int or type(end) is not int or not 0 <= start <= end < len(positions):',
     '    if type(start) is not int or type(end) is not int:'),
    ('validación literal retirada', T, '            if not is_literal(field.request_quote, payload["current_question"], USER_TEXT):', '            if False:'),
    ('el esquema pide la cita', T, '    value.get("properties", {}).pop("request_quote", None)\n', '    pass\n'),
    ('la generación recibe el tramo', T, 'exclude={"fields": {"__all__": {"request_kind", "request_span"}}})', 'exclude={"fields": {"__all__": {"request_kind"}}})'),
    ('tramo recortado', T, '    return question[positions[start][0]:positions[end][1]]', '    return question[positions[start][0]:positions[end][0]]'),
]


REF = __import__('os').environ.get('MUTANTES_REF', 'HEAD')
MIN_FREE_GB = 1.2


def free_gb():
    """Memoria física libre (Windows), para no lanzar un mutante sin margen."""
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong), ('ullTotalPhys', ctypes.c_ulonglong),
                    ('ullAvailPhys', ctypes.c_ulonglong), ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                    ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong), ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
    status = Status()
    status.dwLength = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.ullAvailPhys / 2 ** 30


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', 'verificar_revalidacion_fallos.py', *CLASSES]
    done = subprocess.run(args, cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
    return done.returncode, ' '.join(line for line in (done.stdout + done.stderr).splitlines() if line.startswith(('OK', 'FAILED', 'Ran ')))


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    folder = Path(temp) / 'copia'
    folder.mkdir()
    tarfile.open(fileobj=io.BytesIO(subprocess.run(['git', 'archive', REF], cwd=REPO, capture_output=True, check=True).stdout)).extractall(folder, filter='data')
    print('REF', subprocess.run(['git', 'rev-parse', '--short', REF], cwd=REPO, capture_output=True, text=True).stdout.strip(), flush=True)
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    sources = {}
    for name, path, old, new in MUTANTS:
        raw = (folder / path).read_bytes().decode('utf-8')
        assert raw.replace('\r\n', '\n').count(old) == 1, (name, raw.replace('\r\n', '\n').count(old))
    survived = []
    for name, path, old, new in [m for m in MUTANTS if not sys.argv[1:] or m[0] in sys.argv[1:]]:
        if free_gb() < MIN_FREE_GB:
            print(f'[PAUSA MEMORIA] {free_gb():.2f} GB libres antes de «{name}»: se detiene sin ejecutarlo.', flush=True)
            break
        target = folder / path
        raw = target.read_bytes().decode('utf-8')
        crlf = '\r\n' in raw
        changed = raw.replace('\r\n', '\n').replace(old, new)
        target.write_bytes((changed.replace('\n', '\r\n') if crlf else changed).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:60], flush=True)
        survived += [] if code else [name]
        target.write_bytes(raw.encode('utf-8'))
    print('sobreviven:', survived)
