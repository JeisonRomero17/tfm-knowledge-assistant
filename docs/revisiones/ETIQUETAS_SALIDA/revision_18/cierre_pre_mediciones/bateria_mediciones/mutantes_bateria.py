"""Mutantes del ejecutor de la batería, uno a uno, sobre una copia temporal. Sin red, LLM ni base.

Uso, desde prototype/: ..\\.venv\\Scripts\\python.exe -X utf8 <este script> [nombre del mutante ...]
"""
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
RUN = 'docs/revisiones/E5_R1/herramientas/run_offline.py'
TARGET = 'ejecutar_bateria.py'
MUTANTS = [
    ('la dependencia se ignora', "                if needed and outcome[needed]['resultado'] not in SUCCESS:\n", '                if False:\n'),
    ('una aclaración fallida cuenta como éxito', '        successes = sum(counts[outcome] for outcome in SUCCESS)\n',
     "        successes = sum(counts[outcome] for outcome in SUCCESS + ('no_pasa_aclaracion',))\n"),
    ('lo no ejecutado cuenta como éxito', '        successes = sum(counts[outcome] for outcome in SUCCESS)\n', '        successes = sum(counts[outcome] for outcome in SUCCESS + NOT_RUN)\n'),
    ('criterios ausentes ignorados', '    passed = not missing and _meets(final, required)\n', "    passed = final.get('passes') is True\n"),
    ('la aclaración no se exige', '        if not required or missing or not _meets(clarification, required):\n', '        if False:\n'),
    ('aclaración y directa confundidas', "    outcome = ('pasa_tras_aclaracion' if clarification else 'pasa_directa') if passed else 'no_pasa'\n",
     "    outcome = 'pasa_directa' if passed else 'no_pasa'\n"),
    ('margen del día UTC ignorado', '        if not stopped and minutes_to_utc_midnight(now) < UTC_MARGIN_MINUTES:\n', '        if False:\n'),
    ('límite del registrador ignorado', "                if '[REGISTRADOR LIMITE]' in server.log_text() and not stopped:\n", '                if False:\n'),
    ('una parada no detiene', "                    stopped = here = f'{exc} ({case[\"case\"]} en {round_id})'\n", "                    here = f'{exc} ({case[\"case\"]} en {round_id})'\n"),
    ('el cambio de día no detiene', "            stopped = stopped or f'cambió el día UTC durante {round_id}'\n", '            pass\n'),
    ('servidor no listo ignorado', "                stopped = f'el backend de 8001 no quedó listo en {round_id}: {exc}'\n", '                pass\n'),
    ('error del arnés sin capturar', '                except Exception:\n                    error = traceback.format_exc(limit=6)\n',
     '                except ZeroDivisionError:\n                    error = traceback.format_exc(limit=6)\n'),
    ('referencias sin comprobar', "    if frozen.get('references') != references:\n", '    if False:\n'),
    ('arnés sin comprobar', "    if frozen.get('harness_sha256') != harness_sha256():\n", '    if False:\n'),
    ('backend sin comprobar', "    if frozen.get('code_sha256') != vh.codigo.backend_digest():\n", '    if False:\n'),
    ('plan sin comprobar', "    if frozen.get('plan') != plan():\n", '    if False:\n'),
    ('evaluadores fuera de la congelación', ' *vp.CHECKS, *rv.harness_files()]', ' *vp.CHECKS]'),
    ('E6 sin los evaluadores por nombre', '                    **rv.EVALUATION_DEPENDENCIES, **(dependencies or {})}', '                    **(dependencies or {})}'),
    ('periodos encadenados como en la validación', "    case.pop('requires_passed', None)", '    pass'),
    ('fuentes externas sin comprobar', " + list((usable or e4.references_usable)(live['atlas']))", ''),
    ('reglas sin comprobar', "    if state()['rules'] != vh.EXPECTED_RULES:\n        raise SystemExit('Las reglas guardadas no son las esperadas.')\n", ''),
    ('puerto sin comprobar', "    if not free():\n        raise SystemExit('El puerto 8001 está ocupado.')\n", ''),
]


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', RUN, '.', str((folder / 'prueba_bateria_offline.py').relative_to(REPO))]
    done = subprocess.run(args, cwd=REPO, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
    return done.returncode, ' '.join(line for line in (done.stdout + done.stderr).splitlines() if line.startswith(('OK', 'FAILED', 'Ran ')))


folder = HERE.parent / '_mutantes_bateria'
shutil.rmtree(folder, ignore_errors=True)
shutil.copytree(HERE, folder, ignore=shutil.ignore_patterns('__pycache__', '*.txt', 'salida*'))
try:
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    target = folder / TARGET
    raw = target.read_bytes().decode('utf-8')
    crlf = '\r\n' in raw
    source = raw.replace('\r\n', '\n')
    for name, old, new in MUTANTS:
        assert source.count(old) == 1, (name, source.count(old))
    survived = []
    for name, old, new in [m for m in MUTANTS if not sys.argv[1:] or m[0] in sys.argv[1:]]:
        changed = source.replace(old, new)
        target.write_bytes((changed.replace('\n', '\r\n') if crlf else changed).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:60], flush=True)
        survived += [] if code else [name]
        target.write_bytes(raw.encode('utf-8'))
    print('sobreviven:', survived)
finally:
    shutil.rmtree(folder, ignore_errors=True)
