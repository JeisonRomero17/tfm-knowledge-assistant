"""Mutantes de los evaluadores por nombre de columna (E6 y E3b) y de su cableado, uno a uno, sobre una copia temporal. Sin red, LLM ni base.

Portado de mejora/m2-b (comparacion_m2/mutantes_evaluador_e6.py), con los mutantes del cableado sobre el arnés de la base y los de
evaluador_por_nombre.py (E3b por nombre y asociación agente-recuento de E6).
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
EV, PN, CAB = 'evaluador_e6.py', 'evaluador_por_nombre.py', 'cableado.py'
DEPENDENCIES = ("    rv.EVALUATION_DEPENDENCIES = {'evaluate_e3a': lambda result, out: por_nombre.evaluate_e3a_with_association(\n"
                "        rv.e3.evaluate_e3a, rv.ve.state_total_pairs_match, result, out)}\n")
CRITERIA = "    rv.CRITERIA = {**rv.CRITERIA, 'e6': [*rv.CRITERIA['e6'], CHECK], 'e3b': [*rv.CRITERIA['e3b'], CHECK]}\n"
FILES = "[*base_files(), HERE / 'evaluador_e6.py', HERE / 'evaluador_por_nombre.py', Path(__file__)]"
MUTANTS = [
    (EV, 'el identificador puede contar', "    candidates = [name for name in names if not IDENTIFIER_NAME.search(name)]\n", '    candidates = list(names)\n'),
    (EV, 'recuento ambiguo: toma el primero', "    if len(names) > 1:\n        raise E6ColumnError(f'Columna de {role} ambigua: {sorted(names)}.')\n", ''),
    (EV, 'recuento ausente: sin error', "    if not names:\n        raise E6ColumnError(f'Falta la columna de {role}.')\n", "    if not names:\n        return None\n"),
    (EV, 'booleano admitido como recuento', 'if not isinstance(value, int) or isinstance(value, bool):', 'if not isinstance(value, int):'),
    (EV, 'recuento no entero admitido', "        if not isinstance(value, int) or isinstance(value, bool):\n            raise E6ColumnError(f'El recuento «{count}» no es entero: {value!r}.')\n", ''),
    (EV, 'etiqueta repetida admitida', "        if row[label] in result:\n            raise E6ColumnError(f'Etiqueta repetida en el resultado: {row[label]!r}.')\n", ''),
    (EV, 'proyección invertida', "f'SELECT {_identifier(label)} AS {NORMALIZED_LABEL}, {_identifier(count)} AS {NORMALIZED_COUNT}\\n'", "f'SELECT {_identifier(count)} AS {NORMALIZED_COUNT}, {_identifier(label)} AS {NORMALIZED_LABEL}\\n'"),
    (EV, 'comillas sin escapar', """return '"' + name.replace('"', '""') + '"'""", """return '"' + name + '"'"""),
    (EV, 'el error de columnas no falla', "        checks['columnas_identificadas_por_nombre'] = False\n", "        checks['columnas_identificadas_por_nombre'] = True\n"),
    (EV, 'sin filas no es error', "        if not rows:\n            raise E6ColumnError('El resultado no tiene filas: no se pueden identificar sus columnas.')\n        label, count = resolve_columns(list(rows[0]))\n", "        label, count = resolve_columns(list(rows[0])) if rows else ('a', 'b')\n"),
    (EV, 'modifica el resultado grabado', "    copied = copy.deepcopy(result)\n", "    copied = result\n"),
    (EV, 'no se normaliza el SQL', "    target['result']['generated_sql'] = normalized_sql(data['generated_sql'], label, count)\n", ''),
    (EV, 'no conserva el SQL original', "    (out / 'sql_original.sql').write_text(data['generated_sql'], encoding='utf-8')\n", ''),
    (EV, 'el contraste se ejecuta sin columnas', "            target['result']['generated_sql'] = None\n", '            pass\n'),
    (PN, 'E3b: el identificador puede contar', "    candidates = [name for name in names if not ev.IDENTIFIER_NAME.search(name)]\n", '    candidates = list(names)\n'),
    (PN, 'E3b: recuento no entero admitido', "        if not isinstance(value, int) or isinstance(value, bool):\n            raise ColumnError(f'El recuento «{count}» no es entero: {value!r}.')\n", ''),
    (PN, 'E3b: sin filas no es error', "    if not rows:\n        raise ColumnError('El resultado no tiene filas: no se pueden identificar sus columnas.')\n", ''),
    (PN, 'E3b: se conserva la lectura posicional', "    checks['resultado_igual_referencia'] = executed == sorted([str(state), total] for state, total in reference_rows)\n", ''),
    (PN, 'E3b: columnas no identificables no fallan', "        checks[CHECK] = False\n        checks['resultado_igual_referencia'] = False\n", "        checks[CHECK] = False\n"),
    (PN, 'E6: asociación sustituida por presencia', "    return bool(pairs_match((response or {}).get('answer') or '', pairs))",
     "    return all(str(count) in ((response or {}).get('answer') or '') for _, count in pairs)"),
    (PN, 'E6: etiquetas vacías admitidas', "    if not pairs or any(not isinstance(label, str) or not label.strip() for label, _ in pairs):\n", "    if not pairs:\n"),
    (PN, 'E6: columnas no identificables asocian', "    except ColumnError:\n        return False\n", "    except ColumnError:\n        return True\n"),
    (PN, 'E6: la asociación no sustituye la presencia', "    checks['respuesta_contiene_cada_fila'] = answer_associates_rows(result.get('response'), pairs_match)\n", ''),
    (CAB, 'cableado: by_label posicional', '    rv.by_label = evaluador.by_label\n', ''),
    (CAB, 'cableado: E3b posicional', "    rv.e3.evaluate_e3b = lambda result, reference_rows, guard: por_nombre.evaluate_e3b_by_name(base_e3b, result, reference_rows, guard)\n", ''),
    (CAB, 'cableado: sin el criterio nuevo en E6', CRITERIA, "    rv.CRITERIA = {**rv.CRITERIA, 'e3b': [*rv.CRITERIA['e3b'], CHECK]}\n"),
    (CAB, 'cableado: sin el criterio nuevo en E3b', CRITERIA, "    rv.CRITERIA = {**rv.CRITERIA, 'e6': [*rv.CRITERIA['e6'], CHECK]}\n"),
    (CAB, 'cableado: evaluador de E6 fuera de la congelación', FILES, "[*base_files(), HERE / 'evaluador_por_nombre.py', Path(__file__)]"),
    (CAB, 'cableado: evaluador por nombre fuera de la congelación', FILES, "[*base_files(), HERE / 'evaluador_e6.py', Path(__file__)]"),
    (CAB, 'cableado: contraste sin normalizar', DEPENDENCIES, "    rv.EVALUATION_DEPENDENCIES = {'evaluate_e3a': lambda result, out: rv.e3.evaluate_e3a(result, out)}\n"),
    (CAB, 'cableado: E6 sin asociación', DEPENDENCIES, "    rv.EVALUATION_DEPENDENCIES = {'evaluate_e3a': lambda result, out: evaluador.evaluate_e3a_by_name(rv.e3.evaluate_e3a, result, out)}\n"),
]


def run(folder):
    args = [str(PY), '-X', 'utf8', '-I', RUN, '.', str((folder / 'prueba_evaluador_e6_offline.py').relative_to(REPO))]
    done = subprocess.run(args, cwd=REPO, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
    return done.returncode, ' '.join(line for line in (done.stdout + done.stderr).splitlines() if line.startswith(('OK', 'FAILED', 'Ran ')))


folder = HERE.parent / '_mutantes_ev'
shutil.rmtree(folder, ignore_errors=True)
shutil.copytree(HERE, folder, ignore=shutil.ignore_patterns('__pycache__', 'reevaluacion', '*.txt'))
try:
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    sources = {}
    for name in (EV, PN, CAB):
        raw = (folder / name).read_bytes().decode('utf-8')
        sources[name] = (raw, '\r\n' in raw, raw.replace('\r\n', '\n'))
    for target, name, old, new in MUTANTS:
        assert sources[target][2].count(old) == 1, (name, sources[target][2].count(old))
    survived = []
    for target, name, old, new in [m for m in MUTANTS if not sys.argv[1:] or m[1] in sys.argv[1:]]:
        raw, crlf, source = sources[target]
        changed = source.replace(old, new)
        (folder / target).write_bytes((changed.replace('\n', '\r\n') if crlf else changed).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:60], flush=True)
        survived += [] if code else [name]
        (folder / target).write_bytes(raw.encode('utf-8'))
    print('sobreviven:', survived)
finally:
    shutil.rmtree(folder, ignore_errors=True)
