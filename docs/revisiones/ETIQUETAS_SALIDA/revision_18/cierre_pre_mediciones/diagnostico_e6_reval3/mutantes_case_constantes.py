"""Mutantes de la propagación de NULL frente a un CASE de constantes, uno a uno, sobre una copia exportada de un commit.
Sin red, LLM ni base. Primero ejecuta la copia sin mutar (debe pasar) y se detiene si queda poca memoria libre.

Uso, desde prototype/: ..\\.venv\\Scripts\\python.exe -X utf8 <este script> [nombre del mutante ...]
Variable MUTANTES_REF: commit que se exporta (por defecto HEAD).
"""
import ctypes
import io
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
F = 'backend/app/services/sql_operation_facts_service.py'
SUITE = 'verificar_propagacion_case_constantes.py'
CLASSES = ['CaseConstantesE6Tests', 'CaseConstantesFormasTests', 'CaseConstantesNegativasTests', 'CaseConstantesConservacionTests',
           'PropagacionNullIntervaloTests']
MUTANTS = [
    ('sin CASE comparado a la derecha', F, '        case = _case_operand_after(tokens, end + 1, frames)\n', '        case = None\n'),
    ('sin CASE comparado a la izquierda', F, '        case = _case_operand_before(tokens, start - 2, frames)\n', '        case = None\n'),
    ('no se pasan los CASE del SQL', F, '        comparison = _comparison_span(tokens, start, end, frames)\n',
     '        comparison = _comparison_span(tokens, start, end)\n'),
    ('CASE anidado aceptado', F,
     "    if any(other is not frame and frame['start'] < other['start'] < frame['end'] for other in frames):\n        return None\n    words = _words(tokens)\n    if 'select'",
     "    words = _words(tokens)\n    if 'select'"),
    ('subconsulta aceptada', F, "    if 'select' in words[frame['start']:frame['end']]:\n        return None\n", ''),
    ('tipos mezclados aceptados', F, '    if len(kinds) != 1:\n        return None\n', '    if not kinds:\n        return None\n'),
    ('resultado con más que una constante', F, '        if not result or constant is None or constant[0] != len(result):\n',
     '        if not result or constant is None:\n'),
    ('residuo no comprobado', F, '    if not can_be_null:\n        results.append(residual)\n', ''),
    ('nunca puede ser NULL', F, "    can_be_null = residual is None or (len(residual) == 1 and residual[0].lower() == 'null')\n",
     '    can_be_null = False\n'),
    ('sin ELSE no cuenta como NULL', F, "    can_be_null = residual is None or (len(residual) == 1 and residual[0].lower() == 'null')\n",
     "    can_be_null = residual is not None and len(residual) == 1 and residual[0].lower() == 'null'\n"),
    ('paréntesis de cierre sin comprobar', F, "    if tokens[end:end + opened] != [')'] * opened:\n        return None\n", ''),
    ('paréntesis de apertura sin comprobar', F, "    if start < 0 or tokens[start:frame['start']] != ['('] * closed:\n        return None\n",
     '    if start < 0:\n        return None\n'),
    ('nulabilidad perdida a la derecha', F, '            return start, end + 1 + case[0], case[1], case[2]\n',
     '            return start, end + 1 + case[0], case[1], False\n'),
    ('sin clave de nulabilidad', F, "        verified['compared_operand_can_be_null'] = any(operand_null)\n", '        pass\n'),
    ('clave de nulabilidad siempre', F, "    if any(kind.startswith('case_of_') for kind in compared_with):\n", '    if True:\n'),
    ('tipo del CASE sin distinguir', F, "    return 'case_of_' + kinds.pop() + 's', can_be_null\n", '    return kinds.pop(), can_be_null\n'),
]

REF = os.environ.get('MUTANTES_REF', 'HEAD')
MIN_FREE_GB = 1.2


def free_gb():
    """Memoria física libre (Windows), para no lanzar un mutante sin margen."""
    class Status(ctypes.Structure):
        _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong), ('ullTotalPhys', ctypes.c_ulonglong),
                    ('ullAvailPhys', ctypes.c_ulonglong), ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                    ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong), ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
    status = Status()
    status.dwLength = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.ullAvailPhys / 2 ** 30


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', SUITE, *CLASSES]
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
