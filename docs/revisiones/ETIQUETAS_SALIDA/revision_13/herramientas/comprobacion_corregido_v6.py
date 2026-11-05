"""Comprobación en PostgreSQL (solo lectura) del SQL corregido de la revisión 13.

1. Predicado WHERE literal de `corregido_v6.sql` sobre los 30 casos de la
   matriz aprobada (filas VALUES, sin tablas ni escrituras), con
   CURRENT_TIMESTAMP sustituido por T, en sesiones UTC y America/Lima,
   comparado con la referencia independiente v6.
2. El SQL corregido completo sobre los datos actuales (execute_read_only_sql)
   frente a la referencia v6 ejecutada a continuación en solo lectura.

Sin LLM. Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> <salida.json>
"""
import contextlib
import importlib.util
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
from backend.app.repositories.vector_repository import get_connection  # noqa: E402
from backend.app.services.sql_executor import execute_read_only_sql  # noqa: E402

HERE = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_13/herramientas')
CORRECTED = (HERE / 'corregido_v6.sql').read_text(encoding='utf-8').rstrip('\n')
spec = importlib.util.spec_from_file_location(
    'referencia_v6', 'docs/revisiones/ETIQUETAS_SALIDA/revision_12/referencia_v6/referencia_sla_v6_lectura.py')
ref = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ref)


def predicate(sql, t_ref):
    where = sql.split('\nWHERE ', 1)[1].split('\nGROUP BY', 1)[0]
    return where.replace('CURRENT_TIMESTAMP', f"'{t_ref}'::timestamptz")


def matrix():
    source = "SELECT m.*, 'HIGH'::text AS priority FROM (" + ref.matrix_source() + ") AS m"
    out = {}
    connection = get_connection()
    connection.read_only = True
    try:
        with connection.cursor() as cursor:
            for zone in ('UTC', 'America/Lima'):
                cursor.execute(f"SET LOCAL TimeZone = '{zone}'")
                cursor.execute(f"SELECT c.case_id, ({predicate(CORRECTED, ref.T)}) FROM ({source}) AS c")
                candidate = dict(cursor.fetchall())
                cursor.execute(ref.CLASSIFY.format(source=ref.matrix_source()), {'t_ref': ref.T})
                columns = [d.name for d in cursor.description]
                reference = {row[columns.index('case_id')]: row[columns.index('outcome')] for row in cursor.fetchall()}
                rows = [{'id': name, 'reference': reference[index],
                         'corrected_counts_as_breached': candidate[index] is True,
                         'agrees': (candidate[index] is True) == (reference[index] == 'breached')}
                        for index, (name, *_rest) in enumerate(ref.MATRIX)]
                out[zone] = {'cases': len(rows), 'agree': sum(r['agrees'] for r in rows),
                             'disagreements': [r for r in rows if not r['agrees']], 'rows': rows}
        connection.rollback()
    finally:
        connection.close()
    return out


def current_data():
    with contextlib.redirect_stdout(io.StringIO()):
        result = execute_read_only_sql(sql=CORRECTED, domain='cobalto')
    connection = get_connection()
    connection.read_only = True
    try:
        with connection.cursor() as cursor:
            reference = ref.run_data(cursor, 120)
        connection.rollback()
    finally:
        connection.close()
    return {'corrected_rows': result['rows'],
            'corrected_total': sum(row['case_count'] for row in result['rows']),
            'reference_total': reference['breached_total'],
            'reference_by_agent': [(i['label'], i['breached']) for i in reference['breached_by_agent']],
            'reference_t_ref': reference['t_ref'],
            'open_cases_near_threshold': reference['open_cases_near_threshold']}


report = {'t_ref_matrix': ref.T, 'matrix': matrix(), 'current_data': current_data()}
Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
print(json.dumps({'matrix': {zone: {k: v for k, v in data.items() if k != 'rows'}
                             for zone, data in report['matrix'].items()},
                  'current_data': report['current_data']}, ensure_ascii=False, indent=1, default=str))
