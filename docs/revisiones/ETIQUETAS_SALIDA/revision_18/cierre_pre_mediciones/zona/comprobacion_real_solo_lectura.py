"""Solo lectura sobre la base activa, sin LLM: el ejecutor real con una sesión iniciada en America/Lima (PGTZ)."""
import os
import sys

sys.path.insert(0, '.')
os.environ['PGTZ'] = 'America/Lima'
from backend.app.repositories.vector_repository import get_connection
from backend.app.services.sql_executor import execute_read_only_sql

connection = get_connection()
try:
    with connection.cursor() as cursor:
        cursor.execute('SET TRANSACTION READ ONLY')
        cursor.execute('SHOW TimeZone')
        print('sesion sin ejecutor', cursor.fetchone()[0])
        BOUNDARY = "SELECT TIMESTAMP '2026-09-01 12:00:00' = TIMESTAMPTZ '2026-09-01 12:00:00+00' FROM support.cases c LIMIT 1"
        cursor.execute(BOUNDARY)
        print('frontera en sesion Lima, sin ejecutor', cursor.fetchone()[0])
finally:
    connection.rollback()
    connection.close()

result = execute_read_only_sql(
    "SELECT TIMESTAMP '2026-09-01 12:00:00' = TIMESTAMPTZ '2026-09-01 12:00:00+00' AS iguales FROM support.cases c LIMIT 1", 'cobalto')
print('frontera con ejecutor', result['rows'], 'instante' if 'transaction_instant' in result else 'sin instante')
result = execute_read_only_sql(
    "SELECT to_char(CURRENT_TIMESTAMP AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"') AS instante_consulta, "
    "current_setting('TimeZone') AS zona, CURRENT_DATE AS hoy, CURRENT_TIMESTAMP::timestamp AS sin_zona FROM support.cases c LIMIT 1",
    'cobalto')
row = result['rows'][0]
print('zona', row['zona'], 'hoy', row['hoy'], 'sin_zona', row['sin_zona'])
print('instante capturado', result['transaction_instant'])
print('instante en la consulta', row['instante_consulta'])
print('misma transaccion', result['transaction_instant'] == row['instante_consulta'])
