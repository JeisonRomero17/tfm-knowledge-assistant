"""Compara un SQL ejecutado por el sistema con la referencia independiente v6.

Solo lectura y sin LLM. El SQL se pasa en un fichero, copiado tal cual del
registro `[SQL DIAGNOSTICO]`/`generated_sql` de la ejecución real.

1. Datos actuales: ejecuta el SQL con execute_read_only_sql (validación,
   READ ONLY, statement_timeout y rollback) y, a continuación, la referencia
   v6. Compara el total y el recuento por etiqueta.
2. Matriz aprobada (30 casos): sustituye cada `support.cases` del SQL por una
   relación VALUES con esos casos y CURRENT_TIMESTAMP/now() por T, en sesiones
   UTC y America/Lima. Los casos de la matriz no tienen agente, así que el
   resultado esperado es una única fila «Sin asignar» con tantos casos como
   incumplidos dé la referencia (o ninguna fila si son 0). Ejercita también la
   etiqueta de ausencia. La sustitución es textual sobre el nombre cualificado;
   si el SQL usa otra forma de referirse a la tabla, la herramienta lo indica.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> <sql.sql> <salida.json>
"""
import contextlib
import importlib.util
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, '.')
from backend.app.repositories.vector_repository import get_connection  # noqa: E402
from backend.app.services.sql_executor import execute_read_only_sql  # noqa: E402

spec = importlib.util.spec_from_file_location(
    'referencia_v6', 'docs/revisiones/ETIQUETAS_SALIDA/revision_12/referencia_v6/referencia_sla_v6_lectura.py')
ref = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ref)

SQL = Path(sys.argv[1]).read_text(encoding='utf-8').strip().rstrip(';')
TABLE = re.compile(r'\bsupport\s*\.\s*(?:cases|"cases")(?![\w"])', re.IGNORECASE)


def case_columns(cursor):
    cursor.execute("""SELECT column_name, data_type FROM information_schema.columns
                      WHERE table_schema = 'support' AND table_name = 'cases' ORDER BY ordinal_position""")
    return cursor.fetchall()


def matrix_relation(columns, only=None):
    rows = []
    for index, (_, status, created, closed, _) in enumerate(ref.MATRIX):
        if only is not None and index != only:
            continue
        given = {'case_id': str(index), 'assigned_agent_id': 'NULL', 'priority': "'HIGH'",
                 'status': 'NULL' if status is None else f"'{status}'",
                 'created_at': 'NULL' if created is None else f"'{created}'",
                 'closed_at': 'NULL' if closed is None else f"'{closed}'",
                 'updated_at': 'NULL' if created is None else f"'{created}'"}
        rows.append('(' + ', '.join(f"{given.get(name, 'NULL')}::{kind}" for name, kind in columns) + ')')
    names = ', '.join(name for name, _ in columns)
    return f"(SELECT * FROM (VALUES {', '.join(rows)}) AS matriz({names}))"


def current_data():
    with contextlib.redirect_stdout(io.StringIO()):
        result = execute_read_only_sql(sql=SQL, domain='cobalto')
    connection = get_connection()
    connection.read_only = True
    try:
        with connection.cursor() as cursor:
            reference = ref.run_data(cursor, 120)
        connection.rollback()
    finally:
        connection.close()
    rows = result['rows']
    count_column = next((c for c in result['columns'] if isinstance(rows[0].get(c), int)), None) if rows else None
    label_column = next((c for c in result['columns'] if c != count_column), None) if rows else None
    executed = {row[label_column]: row[count_column] for row in rows} if rows else {}
    expected = {item['label']: item['breached'] for item in reference['breached_by_agent'] if item['breached']}
    return {'executed_rows': rows, 'executed_by_label': executed, 'reference_by_label': expected,
            'equal': executed == expected, 'reference_t_ref': reference['t_ref'],
            'open_cases_near_threshold': reference['open_cases_near_threshold'],
            'high_without_agent': reference['high_without_agent']}


def matrix():
    if not TABLE.search(SQL):
        return {'status': 'not_run', 'reason': 'el SQL no referencia support.cases de forma reconocible'}
    connection = get_connection()
    connection.read_only = True
    out = {}
    try:
        with connection.cursor() as cursor:
            columns = case_columns(cursor)
            cursor.execute(ref.CLASSIFY.format(source=ref.matrix_source()), {'t_ref': ref.T})
            names = [d.name for d in cursor.description]
            reference = {row[names.index('case_id')]: row[names.index('outcome')] for row in cursor.fetchall()}
            for zone in ('UTC', 'America/Lima'):
                cursor.execute(f"SET LOCAL TimeZone = '{zone}'")
                cases = []
                # Un caso por ejecución: la decisión de cada caso no se compensa con otra.
                for index, (name, *_rest) in enumerate(ref.MATRIX):
                    replaced = TABLE.sub(matrix_relation(columns, index), SQL)
                    replaced = re.sub(r'\bCURRENT_TIMESTAMP\b|\bnow\s*\(\s*\)', f"'{ref.T}'::timestamptz",
                                      replaced, flags=re.IGNORECASE)
                    cursor.execute(replaced)
                    rows = cursor.fetchall()
                    counted = len(rows) == 1 and 'Sin asignar' in rows[0] and 1 in rows[0]
                    if rows and not counted:
                        counted = None  # forma de salida no reconocida
                    cases.append({'id': name, 'reference': reference[index], 'counted_as_breached': counted,
                                  'rows': [list(map(str, row)) for row in rows],
                                  'agrees': counted is not None and counted == (reference[index] == 'breached')})
                out[zone] = {'agree': sum(case['agrees'] for case in cases), 'cases': len(cases),
                             'disagreements': [case for case in cases if not case['agrees']]}
        connection.rollback()
    finally:
        connection.close()
    return {'t_ref': ref.T, **out}


report = {'sql': SQL, 'current_data': current_data(), 'matrix': matrix()}
Path(sys.argv[2]).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
print(json.dumps({k: v for k, v in report.items() if k != 'sql'}, ensure_ascii=False, indent=1, default=str))
