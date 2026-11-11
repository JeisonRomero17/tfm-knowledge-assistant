"""Cuarta tanda: P1, P8 y P6 de la segunda revalidación. Mutantes de las correcciones, uno a uno, sobre una copia exportada de HEAD. Sin red, LLM ni base.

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
CLASSES = ['Reval2P1PeriodoAcreditadoTests', 'Reval2P8CorreccionMixtaTests', 'Reval2P6CorreccionPlanTests', 'Reval2ConservacionTests']
MUTANTS = [
    # P1: periodo acreditado para el revisor del estado
    ('el revisor no recibe el periodo', A, '    if accredited and not composition_only:\n', '    if False:\n'),
    ('sin la nota de procedencia', A, '        user["accredited_temporal_note"] = ACCREDITED_TEMPORAL_NOTE\n', ''),
    ('periodo acreditado sin comprobar', A, '            current = accredited_temporal_bound(key, criterion, question)\n',
     '            current = {"value_source": "current_day", "value_quote": "hoy"}\n'),
    ('procedencia siempre de la pregunta', A, '                    "basis": "current_question" if current else "stored_selection",',
     '                    "basis": "current_question",'),
    ('se declaran periodos en peticiones sin periodo', A, '            if bound:\n                found.setdefault', '            if True:\n                bound = bound or {"value_source": None, "value_quote": None}\n                found.setdefault'),
    # P8: keys mixtas
    ('todas las keys como solo periodo', S, "    return [key for key in keys if _only_expresses_a_period((criteria.get(key) or {}).get('evidence_quote') or '')]",
     '    return list(keys)'),
    ('mensaje sin keys mixtas', S, "    if mixed:\n        how.append(", "    if False:\n        how.append("),
    ('sin guarda de la key mixta', A, '                lost = removed_mixed_keys(candidate, kept_mixed_keys) if attempt == 1 else []\n', '                lost = []\n'),
    ('una key mixta puede omitirse', A, '                                (item.get("scope_id"), key) for key in only if key not in inherited}',
     '                                (item.get("scope_id"), key) for key in conflicts if key not in inherited}'),
    ('guarda que no detecta la ausencia', S, '    return sorted(pair for pair in required if pair not in present)', '    return []'),
    # P6: corrección del plan
    ('sin corrección del plan', P, '      if plan.status == "ready":\n          from backend.app.services.planner_service import correct_plan_identity\n',
     '      if False:\n          from backend.app.services.planner_service import correct_plan_identity\n'),
    ('se acepta cualquier cambio', P, '    if corrected is None or not identity_only_change(plan, corrected):\n', '    if corrected is None:\n'),
    ('cambios de pasos aceptados', P, '    if type(corrected) is not type(plan) or len(corrected.steps) != len(plan.steps):\n        return False\n',
     '    if type(corrected) is not type(plan):\n        return False\n'),
    ('cambio de consulta aceptado', P, '    return outer(plan) == outer(corrected) and all(strip(a) == strip(b) for a, b in zip(plan.steps, corrected.steps))',
     '    return outer(plan) == outer(corrected)'),
    ('cambio de pregunta resuelta aceptado', P, '    return outer(plan) == outer(corrected) and all(', '    return all('),
    ('plan válido con llamada', P, '        OrchestratorService._normalize_plan_identity(plan)\n        return plan\n', '        OrchestratorService._normalize_plan_identity(plan)\n'),
    ('el backend borra la autodependencia', P, '        outcome, corrected = "rejected_other_changes", plan\n',
     '        outcome, corrected = "rejected_other_changes", plan.model_copy(update={"steps": [s.model_copy(update={"depends_on": [d for d in s.depends_on if d != s.step_id]}) for s in plan.steps]})\n'),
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
    args = [str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', 'verificar_revalidacion2_fallos.py', *CLASSES]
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
