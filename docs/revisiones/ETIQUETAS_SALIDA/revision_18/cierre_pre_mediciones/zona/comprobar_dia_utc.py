"""Solo lectura, sin LLM: el día actual del ejecutor real frente al día UTC de su transacción, con la conexión iniciada en otras zonas.

Pacific/Kiritimati (UTC+14) y Etc/GMT+12 (UTC-12): a cualquier hora, en al menos una de ellas la fecha local no es la UTC, así que el control
sin ejecutor demuestra que la prueba distingue.
Uso, desde prototype/: python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script>
"""
import os
import sys

sys.path.insert(0, '.')
from backend.app.repositories.vector_repository import get_connection
from backend.app.services.sql_executor import execute_read_only_sql
from backend.app.services.sql_operation_facts_service import temporal_reference

FORMS = ["CURRENT_DATE", "CURRENT_TIMESTAMP::date", "now()::date", "CAST(CURRENT_TIMESTAMP AS date)", "date(now())",
         "date_trunc('day', CURRENT_TIMESTAMP)", "LOCALTIMESTAMP::date", "(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date"]
ZONES = ['Pacific/Kiritimati', 'Etc/GMT+12', 'America/Lima']
OTHER = "(CURRENT_TIMESTAMP AT TIME ZONE 'Pacific/Kiritimati')::date"
failures = 0
for zone in ZONES:
    os.environ['PGTZ'] = zone
    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute('SET TRANSACTION READ ONLY')
            cursor.execute("SELECT current_setting('TimeZone'), CURRENT_DATE::text, (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date::text")
            session, local_day, utc_day = cursor.fetchone()
    finally:
        connection.rollback()
        connection.close()
    print(f'conexion {session}: sin ejecutor CURRENT_DATE={local_day}, dia UTC={utc_day}, distintos={local_day != utc_day}')
    for expression in FORMS:
        sql = f"SELECT ({expression})::text AS dia FROM support.cases c LIMIT 1"
        result = execute_read_only_sql(sql, 'cobalto')
        reference = temporal_reference(sql, result['transaction_instant'], None, result['transaction_current_date'])
        day = result['rows'][0]['dia'][:10]
        good = day == result['transaction_instant'][:10] and reference['day_basis'] == 'utc_transaction_day' and reference['day_verified']
        failures += not good
        print('  ', 'OK' if good else 'FALLO', expression, day, reference['day_basis'], reference['day_verified'])
    sql = f"SELECT ({OTHER})::text AS dia FROM support.cases c LIMIT 1"
    result = execute_read_only_sql(sql, 'cobalto')
    reference = temporal_reference(sql, result['transaction_instant'], None, result['transaction_current_date'])
    good = reference['day_basis'] == 'other_zone' and not reference['day_verified']
    failures += not good
    print('  ', 'OK' if good else 'FALLO', 'control otra zona', result['rows'][0]['dia'][:10], reference['day_basis'], reference['day_verified'])

os.environ['PGTZ'] = 'Pacific/Kiritimati'
for name, sql in (
        ('timestamp < timestamptz', "SELECT TIMESTAMP '2026-09-01 12:00:00' < (TIMESTAMPTZ '2026-09-01 12:00:01+00') AS r FROM support.cases c LIMIT 1"),
        ('timestamp = timestamptz', "SELECT TIMESTAMP '2026-09-01 12:00:00' = (TIMESTAMPTZ '2026-09-01 12:00:00+00') AS r FROM support.cases c LIMIT 1"),
        ('timestamp::date = date', "SELECT (TIMESTAMP '2026-09-01 23:30:00')::date = DATE '2026-09-01' AS r FROM support.cases c LIMIT 1")):
    print('comparacion', name, execute_read_only_sql(sql, 'cobalto')['rows'][0]['r'])
print('RESULTADO:', 'CUMPLE' if not failures else f'NO CUMPLE ({failures})')
sys.exit(1 if failures else 0)
