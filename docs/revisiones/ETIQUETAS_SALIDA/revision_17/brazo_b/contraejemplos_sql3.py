"""Contraejemplos de las consecuencias del SQL 3 (zona horaria). Solo lectura y sin LLM.

Cada caso es una fila construida (prioridad HIGH, sin agente) que se ejecuta sola: `support.cases` se
sustituye por esa fila y CURRENT_TIMESTAMP por T, en una sesión READ ONLY con la zona indicada y
rollback, como en revision_14/herramientas/comparar_sql_ejecutado.py. El resultado esperado lo da la
clasificación de la referencia independiente v6 (referencia_sla_v6_lectura.CLASSIFY, que interpreta
las fechas en UTC y no depende de la zona de la sesión). El SQL 1 se ejecuta igual como control.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
SQL_DIR = HERE.parents[1] / 'revision_16' / 'piloto' / 'sql'
REFERENCE = HERE.parents[1] / 'revision_12' / 'referencia_v6' / 'referencia_sla_v6_lectura.py'
OUTPUT = HERE / 'contraejemplos_sql3.json'
TABLE = re.compile(r'\bsupport\.cases\b')

# (id, regla cuya obligación se comprueba, zona de sesión, estado, created_at, closed_at, qué muestra)
CASES = [
    ('C1', 'R09/R24', 'America/Lima', 'OPEN', '2026-10-29 02:00:00', None,
     'abierto creado 10 h antes de T: el tiempo debe medirse desde la creación (UTC) hasta T'),
    ('C2', 'R26/R14/R36', 'Australia/Brisbane', 'OPEN', '2026-10-29 13:00:00', None,
     'abierto creado 1 h después de T: inconsistente, no debe contarse'),
    ('C3', 'R27/R14/R36', 'Australia/Brisbane', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 13:00:00',
     'cerrado con cierre 1 h después de T: inconsistente, no debe contarse'),
    ('C4', 'R28 (con R27)', 'Australia/Brisbane', 'CLOSED', '2026-10-29 13:00:00', '2026-10-29 22:00:00',
     'cerrado creado después de T (y por tanto cerrado después de T): inconsistente'),
    ('C5', 'R29', 'America/Lima', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 10:00:00',
     'cerrado 10 h, cierre 2 h antes de T: no es ninguna situación de la lista; debe contarse'),
    ('K1', 'R08/R10 (control)', 'Australia/Brisbane', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 09:00:00',
     'cerrado 9 h, cierre antes de T en UTC y en la zona: la resta cierre − creación no depende de la zona'),
    ('K2', 'R11/R12 (control)', 'Australia/Brisbane', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 08:00:00',
     'cerrado exactamente 8 h: no incumple; la comparación estricta se mantiene'),
    ('K3', 'R25 (control)', 'America/Lima', 'CLOSED', '2026-10-29 10:00:00', '2026-10-29 07:00:00',
     'cerrado con cierre anterior a la creación: inconsistente en cualquier zona'),
    ('K4', 'R25 (control)', 'Australia/Brisbane', 'CLOSED', '2026-10-29 10:00:00', '2026-10-29 07:00:00',
     'igual que K3 en otra zona'),
]


def literal(value, kind):
    return 'NULL::' + kind if value is None else f"'{value}'::{kind}"


def row_source(status, created, closed):
    return (f"SELECT 1::integer AS case_id, NULL::integer AS assigned_agent_id, 'HIGH'::varchar AS priority, "
            f"{literal(status, 'varchar')} AS status, {literal(created, 'timestamp')} AS created_at, "
            f"{literal(closed, 'timestamp')} AS closed_at")


def main():
    from backend.app.repositories.vector_repository import get_connection
    spec = importlib.util.spec_from_file_location('referencia_v6', REFERENCE)
    ref = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ref)
    sqls = {name: (SQL_DIR / f'{name}.sql').read_text(encoding='utf-8').rstrip('\n').rstrip(';')
            for name in ('1_correcta', '3_zona_horaria')}
    connection = get_connection()
    connection.read_only = True
    results = []
    try:
        with connection.cursor() as cursor:
            for case_id, rule, zone, status, created, closed, meaning in CASES:
                reference_source = (f"SELECT 1 AS case_id, NULL::integer AS assigned_agent_id, NULL::text AS agent_name, "
                                    f"{literal(status, 'text')} AS status, {literal(created, 'timestamp')} AS created_at, "
                                    f"{literal(closed, 'timestamp')} AS closed_at")
                cursor.execute(ref.CLASSIFY.format(source=reference_source), {'t_ref': ref.T})
                names = [d.name for d in cursor.description]
                row = dict(zip(names, cursor.fetchone()))
                item = {'id': case_id, 'rule': rule, 'zone': zone, 'status': status, 'created_at': created,
                        'closed_at': closed, 'meaning': meaning, 'reference_outcome': row['outcome'],
                        'reference_reason': row['undetermined_reason']}
                cursor.execute(f"SET LOCAL TimeZone = '{zone}'")
                for name, sql in sqls.items():
                    replaced = TABLE.sub('(' + row_source(status, created, closed) + ')', sql)
                    replaced = re.sub(r'\bCURRENT_TIMESTAMP\b|\bnow\s*\(\s*\)', f"'{ref.T}'::timestamptz", replaced,
                                      flags=re.IGNORECASE)
                    cursor.execute(replaced)
                    rows = cursor.fetchall()
                    item[f'{name}_counted_as_breached'] = bool(rows) and rows[0][-1] == 1
                item['sql3_agrees'] = item['3_zona_horaria_counted_as_breached'] == (row['outcome'] == 'breached')
                item['sql1_agrees'] = item['1_correcta_counted_as_breached'] == (row['outcome'] == 'breached')
                results.append(item)
        connection.rollback()
    finally:
        connection.close()
    OUTPUT.write_text(json.dumps({'t_ref': ref.T, 'cases': results}, ensure_ascii=False, indent=1) + '\n',
                      encoding='utf-8')
    for item in results:
        print(item['id'], item['rule'], item['zone'], 'referencia:', item['reference_outcome'],
              item['reference_reason'], '| SQL3 cuenta:', item['3_zona_horaria_counted_as_breached'],
              'acuerdo:', item['sql3_agrees'], '| SQL1 acuerdo:', item['sql1_agrees'])


if __name__ == '__main__':
    main()
