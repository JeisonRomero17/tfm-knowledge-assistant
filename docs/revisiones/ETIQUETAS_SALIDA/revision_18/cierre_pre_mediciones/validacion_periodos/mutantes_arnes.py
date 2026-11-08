"""Mutantes del arnés de periodos, uno a uno, sobre una copia exportada de HEAD. Sin red, LLM ni base."""
import io
import subprocess
import tarfile
import tempfile
from pathlib import Path

REPO = Path('.').resolve()
PY = REPO.parent / '.venv/Scripts/python.exe'
BASE = 'docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos/'
TARGET = BASE + 'validacion_periodos.py'
TEST = BASE + 'prueba_validacion_periodos_offline.py'
MUTANTS = [
    ('no se detiene al primer fallo', "    _case_item['requires_passed'] = _previous['id']\n", '    pass\n'),
    ('no exige la forma del SQL', "'sql_forma_exacta': shape_matches(case, shape),", "'sql_forma_exacta': True,"),
    ('admite cualquier periodo', "        if conjunct not in remaining:\n            return False\n        remaining.remove(conjunct)\n", ''),
    ('admite conjuntos extra', "    if len(shape['conjuncts']) != expected:\n        return False\n", ''),
    ('no exige el periodo tipado', "checks['periodo_tipado_en_la_seleccion'] = any(", "checks['periodo_tipado_en_la_seleccion'] = True or any("),
    ('no compara los límites', "and bound.get('to') == end.isoformat() and bound.get('from') == (start.isoformat() if start else None)", ''),
    ('no comprueba el día', "checks['dia_utc_comprobado'] = temporal.get('day_basis') == 'utc_transaction_day' and temporal.get('day_verified') is True", "checks['dia_utc_comprobado'] = True"),
    ('no exige verlos', "checks['limites_visibles_en_la_respuesta'] = bool(day) and bound_line(case, start, end) in answer", "checks['limites_visibles_en_la_respuesta'] = True"),
    ('no exige el aviso', "(undocumented == [NOTICE] and 'Sin zona documentada' in answer and NOTICE in answer) if case['notice'] else undocumented == []", 'True'),
    ('no comprueba el control', "checks['sin_filtro_temporal'] = not re.search(r'CURRENT_DATE|CURRENT_TIMESTAMP|now\\(\\)|created_at|updated_at|closed_at', sql, re.IGNORECASE) and not temporal.get('relative_bounds')", "checks['sin_filtro_temporal'] = True"),
    ('no exige nueva transacción', "checks['limites_de_una_nueva_transaccion'] = bool(previous_instant) and instant > previous_instant", "checks['limites_de_una_nueva_transaccion'] = True"),
    ('el cero de una fecha cuenta', "return bool(re.search(r'(?<![\\d:-])0(?![\\d:-])|\\b(?:ningun[oa]?|ningún|no hay|no se|cero)\\b', body, re.IGNORECASE))", "return '0' in (answer or '')"),
    ('responde a cualquier aclaración', "        if not all(checks.values()):\n            return\n        reply =", '        reply ='),
    ('la respuesta no lleva el identificador', ", 'clarification_id': exchange['body']['clarification']['id']}", '}'),
    ('sin comprobación de fronteras', "CHECKS = [rv.DAY_CHECK, rv.CIERRE / 'zona' / 'comprobar_antes_de_hoy.py', rv.CIERRE / 'zona' / 'comprobar_periodos.py']", "CHECKS = [rv.DAY_CHECK, rv.CIERRE / 'zona' / 'comprobar_antes_de_hoy.py']"),
]


def run(folder):
    done = subprocess.run([str(PY), '-X', 'utf8', '-I', 'docs/revisiones/E5_R1/herramientas/run_offline.py', '.', TEST], cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=200)
    return done.returncode, ' '.join(l for l in (done.stdout + done.stderr).splitlines() if l.startswith(('OK', 'FAILED', 'Ran ')))


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
    folder = Path(temp) / 'copia'
    folder.mkdir()
    tarfile.open(fileobj=io.BytesIO(subprocess.run(['git', 'archive', 'HEAD'], cwd=REPO, capture_output=True, check=True).stdout)).extractall(folder, filter='data')
    code, text = run(folder)
    print('BASE', code, text, flush=True)
    assert code == 0
    target = folder / TARGET
    original = target.read_bytes().decode('utf-8').replace('\r\n', '\n')
    survived = []
    import sys
    for name, old, new in [m for m in MUTANTS if not sys.argv[1:] or m[0] in sys.argv[1:]]:
        assert original.count(old) == 1, (name, original.count(old))
        target.write_bytes(original.replace(old, new).encode('utf-8'))
        code, text = run(folder)
        print('DETECTADO' if code else 'SOBREVIVE', '|', name, '|', text[:60], flush=True)
        survived += [] if code else [name]
    print('sobreviven:', survived)
