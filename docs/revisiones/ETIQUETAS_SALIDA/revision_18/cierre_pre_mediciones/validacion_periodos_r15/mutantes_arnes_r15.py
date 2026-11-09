"""Mutantes de la ruta de P8 en el arnés de r15, uno a uno, sobre una copia temporal. Sin red, LLM ni base."""
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
RUN = 'docs/revisiones/E5_R1/herramientas/run_offline.py'
MUTANTS = [
    ('sin ruta de aclaración', "    if isinstance(exchange['body'], dict) and exchange['body'].get('status') == 'clarification_required':\n", '    if False:\n'),
    ('cualquier aclaración es pertinente', "'aclaracion_pertinente': any(word in text for word in RELEVANT_WORDS)", "'aclaracion_pertinente': True"),
    ('aclaración sin identificador aceptada', "'aclaracion_con_identificador': bool(clarification.get('id'))", "'aclaracion_con_identificador': True"),
    ('respuesta sin identificador de aclaración', ", 'clarification_id': exchange['body']['clarification']['id']}", '}'),
    ('respuesta fuera de la conversación', "'conversation_id': exchange['conversation'], ", ''),
    ('impertinente continúa', '        if not all(checks.values()):\n            return\n', ''),
    ('una sola petición', "'max_requests': 2}", "'max_requests': 1}"),
    ('referencia solo OPEN', "c.status IN ('OPEN', 'IN_PROGRESS')\"", "c.status IN ('OPEN')\""),
    ('respuesta fijada con otro sentido', "FIXED_REPLY = 'Contar los casos de Cobalto que están abiertos actualmente'", "FIXED_REPLY = 'Contar los casos de Cobalto creados hoy'"),
]


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', RUN, '.', str((folder / 'prueba_validacion_r15_offline.py').relative_to(REPO))]
    done = subprocess.run(args, cwd=REPO, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
    return done.returncode, ' '.join(line for line in (done.stdout + done.stderr).splitlines() if line.startswith(('OK', 'FAILED', 'Ran ')))


folder = HERE.parent / '_mutantes_r15'
shutil.rmtree(folder, ignore_errors=True)
folder.mkdir()
try:
    for name in ('validacion_periodos_r15.py', 'comprobar_referencia_p8.py', 'prueba_validacion_r15_offline.py'):
        shutil.copy2(HERE / name, folder / name)
    copied_test = folder / 'prueba_validacion_r15_offline.py'
    expected = "r15.rv.FROZEN.parent.parent.name, 'validacion_periodos_r15'"
    test_text = copied_test.read_text(encoding='utf-8')
    assert test_text.count(expected) == 1
    copied_test.write_text(test_text.replace(expected, "r15.rv.FROZEN.parent.parent.name, '_mutantes_r15'"), encoding='utf-8')  # solo cambia la carpeta de la copia
    target = folder / 'validacion_periodos_r15.py'
    source = target.read_bytes().decode('utf-8').replace('\r\n', '\n')
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    survived = []
    for name, old, new in [m for m in MUTANTS if not sys.argv[1:] or m[0] in sys.argv[1:]]:
        assert source.count(old) == 1, (name, source.count(old))
        target.write_bytes(source.replace(old, new).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:60], flush=True)
        survived += [] if code else [name]
    print('sobreviven:', survived)
finally:
    shutil.rmtree(folder, ignore_errors=True)
