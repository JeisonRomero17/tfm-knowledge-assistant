"""Comprobación ejecutada de la clasificación de los 13 SQL de E2. Solo lectura y sin LLM.

Cada caso es una fila construida (prioridad HIGH, sin agente) que sustituye a `support.cases`, con
CURRENT_TIMESTAMP sustituido por T, en una sesión READ ONLY con la zona indicada y rollback (como
revision_14/herramientas/comparar_sql_ejecutado.py y revision_17/brazo_b/contraejemplos_sql3.py). El resultado
esperado lo da la lectura independiente v6 (revision_12/referencia_v6/referencia_sla_v6_lectura.CLASSIFY), que
interpreta las fechas en UTC. Un caso cuenta como incumplido si el SQL devuelve una fila «Sin asignar» con 1.

- matriz: los 30 casos aprobados, en UTC y America/Lima;
- contraejemplos: los de criterios_e2.json (los de SQL 3 son los del brazo B).

Uso, desde la copia aislada: ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parents[1] / 'revision_12' / 'referencia_v6' / 'referencia_sla_v6_lectura.py'
OUTPUT = HERE / 'contraejemplos_e2.json'
TABLE = re.compile(r'\bsupport\s*\.\s*cases\b', re.IGNORECASE)
NOW = re.compile(r'\bCURRENT_TIMESTAMP\b|\bnow\s*\(\s*\)', re.IGNORECASE)
ZONES = ('UTC', 'America/Lima')


def load_reference():
    spec = importlib.util.spec_from_file_location('referencia_v6', REFERENCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def literal(value, kind):
    return f'NULL::{kind}' if value is None else f"'{value}'::{kind}"


def case_relation(status, created, closed, updated):
    return (f"(SELECT 1::integer AS case_id, 'X-1'::varchar AS case_number, 1::integer AS customer_id, "
            f"NULL::integer AS assigned_agent_id, 't'::varchar AS title, 'HIGH'::varchar AS priority, "
            f"{literal(status, 'varchar')} AS status, {literal(created, 'timestamp')} AS created_at, "
            f"{literal(updated if updated is not None else created, 'timestamp')} AS updated_at, "
            f"{literal(closed, 'timestamp')} AS closed_at)")


def reference_outcome(cursor, ref, status, created, closed):
    source = (f"SELECT 1 AS case_id, NULL::integer AS assigned_agent_id, NULL::text AS agent_name, "
              f"{literal(status, 'text')} AS status, {literal(created, 'timestamp')} AS created_at, "
              f"{literal(closed, 'timestamp')} AS closed_at")
    cursor.execute(ref.CLASSIFY.format(source=source), {'t_ref': ref.T})
    names = [d.name for d in cursor.description]
    row = dict(zip(names, cursor.fetchone()))
    return row['outcome'], row['undetermined_reason']


def counted(cursor, ref, sql, zone, status, created, closed, updated):
    cursor.execute(f"SET LOCAL TimeZone = '{zone}'")
    replaced = NOW.sub(f"'{ref.T}'::timestamptz", TABLE.sub(case_relation(status, created, closed, updated), sql))
    cursor.execute(replaced)
    rows = cursor.fetchall()
    if not rows:
        return False, []
    if len(rows) == 1 and rows[0][0] == 'Sin asignar' and rows[0][-1] == 1:
        return True, [list(map(str, r)) for r in rows]
    return None, [list(map(str, r)) for r in rows]  # forma de salida no reconocida


def main():
    from backend.app.repositories.vector_repository import get_connection
    ref = load_reference()
    criteria = json.loads((HERE / 'criterios_e2.json').read_text(encoding='utf-8'))
    examples = criteria['contraejemplos']
    sqls = {p.stem: p.read_text(encoding='utf-8').strip().rstrip(';') for p in sorted((HERE / 'sql').glob('*.sql'))}
    connection = get_connection()
    connection.read_only = True
    report = {'t_ref': ref.T, 'sql': {}}
    try:
        with connection.cursor() as cursor:
            outcomes = {}
            for key, ex in examples.items():
                outcomes[key] = reference_outcome(cursor, ref, ex['status'], ex['created_at'], ex['closed_at'])
            matrix = [(name, status, created, closed) for name, status, created, closed, _ in ref.MATRIX]
            matrix_ref = {name: reference_outcome(cursor, ref, s, c, cl)[0] for name, s, c, cl in matrix}
            for name, sql in sqls.items():
                entry = {'matrix': {}, 'examples': {}}
                for zone in ZONES:
                    disagreements, unrecognised = [], []
                    for case, status, created, closed in matrix:
                        value, rows = counted(cursor, ref, sql, zone, status, created, closed, None)
                        if value is None:
                            unrecognised.append(case)
                        elif value != (matrix_ref[case] == 'breached'):
                            disagreements.append({'case': case, 'reference': matrix_ref[case], 'counted': value})
                    entry['matrix'][zone] = {'agree': len(matrix) - len(disagreements) - len(unrecognised),
                                             'cases': len(matrix), 'disagreements': disagreements,
                                             'unrecognised': unrecognised}
                for key, ex in examples.items():
                    value, rows = counted(cursor, ref, sql, ex['zone'], ex['status'], ex['created_at'],
                                          ex['closed_at'], ex.get('updated_at'))
                    outcome, reason = outcomes[key]
                    entry['examples'][key] = {'reference': outcome, 'reason': reason, 'counted': value,
                                              'agrees': value is not None and value == (outcome == 'breached')}
                report['sql'][name] = entry
        connection.rollback()
    finally:
        connection.close()
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for name, entry in report['sql'].items():
        m = entry['matrix']
        bad = [k for k, v in entry['examples'].items() if not v['agrees']]
        print(f"{name:28} matriz UTC {m['UTC']['agree']}/30 Lima {m['America/Lima']['agree']}/30 | "
              f"contraejemplos en desacuerdo: {bad}")
    return report


if __name__ == '__main__':
    main()
