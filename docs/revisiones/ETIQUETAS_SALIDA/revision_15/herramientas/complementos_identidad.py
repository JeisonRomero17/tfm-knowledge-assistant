"""Comprobación complementaria, de solo lectura y sin LLM, de un SQL del
recorrido SLA por agente. Complementa la matriz aprobada (que no cambia):

1. Casos complementarios de clasificación (C1-C7): estados sin regla con una
   duración que superaría el objetivo, closed_at futuro en un abierto, límite
   exacto y updated_at que no debe intervenir. El resultado esperado lo da la
   referencia v6 independiente (su CLASSIFY), no se escribe a mano. Un caso
   por ejecución, sin agente: se espera una fila «Sin asignar» con 1 si la
   referencia dice breached, o ninguna fila.
2. Identidad de agrupación y etiqueta de ausencia (I1): support.agents se
   sustituye por agentes con el MISMO nombre (ids 1 y 2) y un agente llamado
   literalmente «Sin asignar» (id 3); un caso incumplido para cada uno, otro
   sin agente y uno cumplido para el agente 1. Se espera una fila por
   identidad: (Ana Pérez, 1), (Ana Pérez, 1), (Sin asignar, 1) del agente 3 y
   (Sin asignar, 1) sin agente. Agrupar por nombre o por etiqueta las fusiona.

Las dos sustituciones son textuales sobre support.cases y support.agents; los
datos reales no se leen ni se modifican. Sesiones UTC y America/Lima, READ
ONLY y rollback.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> <sql.sql> <salida.json>
"""
import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, '.')
from backend.app.repositories.vector_repository import get_connection  # noqa: E402

spec = importlib.util.spec_from_file_location(
    'referencia_v6', 'docs/revisiones/ETIQUETAS_SALIDA/revision_12/referencia_v6/referencia_sla_v6_lectura.py')
ref = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ref)

CASES_TABLE = re.compile(r'\bsupport\s*\.\s*(?:cases|"cases")(?![\w"])', re.IGNORECASE)
AGENTS_TABLE = re.compile(r'\bsupport\s*\.\s*(?:agents|"agents")(?![\w"])', re.IGNORECASE)
NOW = re.compile(r'\bCURRENT_TIMESTAMP\b|\bnow\s*\(\s*\)|\btransaction_timestamp\s*\(\s*\)', re.IGNORECASE)

# (id, estado, created_at, closed_at, updated_at) respecto de T = 2026-10-29 12:00 UTC.
COMPLEMENTS = [
    ('C1', 'RESOLVED', '2026-10-29 00:00:00', '2026-10-29 10:00:00', '2026-10-29 10:00:00'),
    ('C2', 'CANCELLED', '2026-10-29 00:00:00', '2026-10-29 10:00:00', '2026-10-29 10:00:00'),
    ('C3', None, '2026-10-29 00:00:00', '2026-10-29 10:00:00', '2026-10-29 10:00:00'),
    ('C4', 'OPEN', '2026-10-29 00:00:00', '2026-10-29 23:00:00', '2026-10-29 01:00:00'),
    ('C5', 'IN_PROGRESS', '2026-10-28 23:59:59', None, '2026-10-29 11:59:00'),
    ('C6', 'CLOSED', '2026-10-29 01:00:00', '2026-10-29 09:00:00', '2026-10-29 11:00:00'),
    ('C7', 'CLOSED', '2026-10-29 00:00:00', None, '2026-10-29 10:00:00'),
]
AGENTS = [(1, 'A1', 'Ana Pérez', 'Nivel 1', True), (2, 'A2', 'Ana Pérez', 'Nivel 2', True),
          (3, 'A3', 'Sin asignar', 'Nivel 1', True)]
# (case_id, agente, estado, created_at, closed_at)
IDENTITY = [(1, 1, 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 10:00:00'),
            (2, 2, 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 10:00:00'),
            (3, 3, 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 10:00:00'),
            (4, None, 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 10:00:00'),
            (5, 1, 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 02:00:00')]
IDENTITY_EXPECTED = Counter([('Ana Pérez', 1), ('Ana Pérez', 1), ('Sin asignar', 1), ('Sin asignar', 1)])


def literal(value, kind):
    if value is None:
        return f'NULL::{kind}'
    if isinstance(value, bool):
        return f'{str(value).upper()}::{kind}'
    return f"{value}::{kind}" if isinstance(value, int) else f"'{value}'::{kind}"


def columns(cursor, table):
    cursor.execute("""SELECT column_name, data_type FROM information_schema.columns
                      WHERE table_schema = 'support' AND table_name = %s ORDER BY ordinal_position""", (table,))
    return cursor.fetchall()


def relation(cols, rows, name):
    body = ', '.join('(' + ', '.join(literal(row.get(column), kind) for column, kind in cols) + ')' for row in rows)
    return f"(SELECT * FROM (VALUES {body}) AS {name}({', '.join(column for column, _ in cols)}))"


def case_row(case_id, agent, status, created, closed, updated=None):
    return {'case_id': case_id, 'assigned_agent_id': agent, 'priority': 'HIGH', 'status': status,
            'created_at': created, 'closed_at': closed, 'updated_at': updated or created,
            'case_number': f'M-{case_id}', 'customer_id': 1, 'title': 'complemento'}


def run(sql, cursor, cases_cols, agents_cols, cases, agents=None):
    replaced = CASES_TABLE.sub(relation(cases_cols, cases, 'casos'), sql)
    if agents is not None:
        replaced = AGENTS_TABLE.sub(relation(agents_cols, agents, 'agentes'), replaced)
    replaced = NOW.sub(f"'{ref.T}'::timestamptz", replaced)
    cursor.execute(replaced)
    return cursor.fetchall()


def labelled_counts(rows):
    """(etiqueta, recuento) de cada fila: la columna de texto y la entera."""
    result = []
    for row in rows:
        label = next((value for value in row if isinstance(value, str)), None)
        count = next((value for value in row if isinstance(value, int) and not isinstance(value, bool)), None)
        result.append((label, count))
    return result


def main(sql_path, out_path):
    sql = Path(sql_path).read_text(encoding='utf-8').strip().rstrip(';')
    connection = get_connection()
    connection.read_only = True
    report = {'t_ref': ref.T}
    try:
        with connection.cursor() as cursor:
            cases_cols, agents_cols = columns(cursor, 'cases'), columns(cursor, 'agents')
            source = ('SELECT * FROM (VALUES ' + ', '.join(
                f"({i}, NULL::int, NULL::text, {literal(status, 'text')}, {literal(created, 'timestamp')}, "
                f"{literal(closed, 'timestamp')})" for i, (_, status, created, closed, _) in enumerate(COMPLEMENTS))
                + ') AS m(case_id, assigned_agent_id, agent_name, status, created_at, closed_at)')
            cursor.execute(ref.CLASSIFY.format(source=source), {'t_ref': ref.T})
            names = [d.name for d in cursor.description]
            expected = {row[names.index('case_id')]: row[names.index('outcome')] for row in cursor.fetchall()}
            for zone in ('UTC', 'America/Lima'):
                cursor.execute(f"SET LOCAL TimeZone = '{zone}'")
                complements = []
                for index, (name, status, created, closed, updated) in enumerate(COMPLEMENTS):
                    try:
                        rows = run(sql, cursor, cases_cols, agents_cols,
                                   [case_row(index, None, status, created, closed, updated)])
                        # Sin filas: no contado; una fila «Sin asignar» con 1: contado; otra forma: no reconocida.
                        counted = (False if not rows else True if labelled_counts(rows) == [('Sin asignar', 1)]
                                   else None)
                        error = None
                    except Exception as exc:  # noqa: BLE001 - se informa, no se oculta
                        connection.rollback()
                        cursor.execute("SET TRANSACTION READ ONLY")
                        cursor.execute(f"SET LOCAL TimeZone = '{zone}'")
                        rows, counted, error = [], None, f'{type(exc).__name__}: {exc}'.split('\n')[0]
                    complements.append({'id': name, 'reference': expected[index], 'counted_as_breached': counted,
                                        'rows': [list(map(str, row)) for row in rows], 'error': error,
                                        'agrees': counted is not None and counted == (expected[index] == 'breached')})
                try:
                    rows = run(sql, cursor, cases_cols, agents_cols,
                               [case_row(*item) for item in IDENTITY],
                               [dict(zip(('agent_id', 'agent_code', 'agent_name', 'team', 'active'), agent))
                                for agent in AGENTS])
                    got, error = Counter(labelled_counts(rows)), None
                except Exception as exc:  # noqa: BLE001
                    connection.rollback()
                    cursor.execute("SET TRANSACTION READ ONLY")
                    got, error = Counter(), f'{type(exc).__name__}: {exc}'.split('\n')[0]
                report[zone] = {
                    'complements': {'agree': sum(item['agrees'] for item in complements), 'cases': len(complements),
                                    'disagreements': [item for item in complements if not item['agrees']]},
                    'identity': {'expected': sorted(IDENTITY_EXPECTED.elements()), 'got': sorted(got.elements()),
                                 'preserved': error is None and got == IDENTITY_EXPECTED, 'error': error},
                }
        connection.rollback()
    finally:
        connection.close()
    Path(out_path).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=1, default=str))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
