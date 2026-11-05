"""Comprobación de solo lectura: qué instante representa CURRENT_TIMESTAMP en
el recorrido actual (execute_read_only_sql).

Sin LLM. La consulta va por el ejecutor real (SET TRANSACTION READ ONLY,
statement_timeout, rollback) y solo devuelve marcas de tiempo, nunca datos de
casos. Además indica si la conexión ya tiene una transacción abierta antes del
primer comando del ejecutor (por ejemplo, por register_vector).

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_12\\propuesta_documentacion_sla\\herramientas\\instante_referencia_lectura.py <salida.json>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from backend.app.repositories.vector_repository import get_connection
from backend.app.services.sql_executor import execute_read_only_sql

connection = get_connection()
try:
    status_after_connect = connection.info.transaction_status.name
    autocommit = connection.autocommit
finally:
    connection.close()

PROBE = """
SELECT CURRENT_TIMESTAMP::text AS current_ts,
       transaction_timestamp()::text AS transaction_ts,
       statement_timestamp()::text AS statement_ts,
       clock_timestamp()::text AS clock_ts,
       (CURRENT_TIMESTAMP = transaction_timestamp()) AS current_equals_transaction,
       (CURRENT_TIMESTAMP <= statement_timestamp()) AS current_not_after_statement,
       pg_typeof(CURRENT_TIMESTAMP)::text AS current_type,
       current_setting('TimeZone') AS session_timezone,
       current_setting('transaction_read_only') AS read_only
FROM support.cases
LIMIT 1
"""
result = execute_read_only_sql(sql=PROBE, domain='cobalto')
first = result['rows'][0] if result['rows'] else {}
row = dict(first) if isinstance(first, dict) else dict(zip(result['columns'], first))
report = {
    "connection_autocommit": autocommit,
    "transaction_status_after_get_connection": status_after_connect,
    "probe": row,
}
Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
