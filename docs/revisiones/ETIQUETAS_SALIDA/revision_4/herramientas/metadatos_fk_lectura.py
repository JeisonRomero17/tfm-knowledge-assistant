"""Metadatos reales de la relación support.cases.assigned_agent_id → support.agents.

Comprobación de solo lectura en la base activa (E6 I3):
- Sesión READ ONLY; consultas al catálogo (pg_constraint, pg_attribute,
  information_schema) y un recuento agregado. No lee ni imprime filas, no
  ejecuta DDL ni DML.
- Usa la conexión configurada del backend (get_connection); no imprime host,
  usuario, base ni contraseña.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_4\\herramientas\\metadatos_fk_lectura.py <salida.json>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from backend.app.repositories.vector_repository import get_connection

connection = get_connection()
connection.read_only = True  # psycopg: toda transacción de esta conexión es READ ONLY

try:
    with connection.cursor() as cursor:
        cursor.execute("SHOW transaction_read_only")
        read_only = cursor.fetchone()[0]
        cursor.execute("SELECT current_setting('server_version')")
        version = cursor.fetchone()[0]

        # Restricciones de support.cases que afectan a assigned_agent_id.
        cursor.execute("""
            SELECT c.conname, c.contype, c.convalidated, c.condeferrable, c.condeferred,
                   c.confdeltype, c.confupdtype, c.confmatchtype,
                   c.confrelid::regclass::text, pg_get_constraintdef(c.oid)
            FROM pg_constraint c
            WHERE c.conrelid = 'support.cases'::regclass
              AND c.contype = 'f'
              AND (SELECT array_agg(a.attname::text ORDER BY a.attname)
                   FROM pg_attribute a
                   WHERE a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey))
                  = ARRAY['assigned_agent_id']
            ORDER BY c.conname
        """)
        foreign_keys = [dict(zip(
            ["name", "type", "validated", "deferrable", "initially_deferred",
             "on_delete", "on_update", "match", "referenced_table", "definition"], row))
            for row in cursor.fetchall()]

        # Clave referenciada: PRIMARY KEY o UNIQUE de support.agents.
        cursor.execute("""
            SELECT conname, contype, pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = 'support.agents'::regclass AND contype IN ('p', 'u')
            ORDER BY conname
        """)
        referenced_keys = [list(row) for row in cursor.fetchall()]

        cursor.execute("""
            SELECT table_schema || '.' || table_name, column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE (table_schema, table_name, column_name) IN (
                ('support', 'cases', 'assigned_agent_id'),
                ('support', 'agents', 'agent_id'),
                ('support', 'agents', 'agent_name'))
            ORDER BY 1, 2
        """)
        columns = {f"{table}.{column}": {"data_type": data_type, "nullable": nullable == "YES"}
                   for table, column, data_type, nullable in cursor.fetchall()}

        # Disparadores de sistema de la FK habilitados (una FK con disparadores
        # deshabilitados no impide filas huérfanas).
        cursor.execute("""
            SELECT t.tgname, t.tgenabled
            FROM pg_trigger t
            JOIN pg_constraint c ON c.oid = t.tgconstraint
            WHERE c.conrelid = 'support.cases'::regclass AND c.contype = 'f'
              AND t.tgrelid = 'support.cases'::regclass
            ORDER BY t.tgname
        """)
        fk_triggers = [list(row) for row in cursor.fetchall()]

        # Observación complementaria (no sustituye a la restricción): recuentos
        # agregados de los cuatro casos de la expresión.
        cursor.execute("""
            SELECT
              COUNT(*) FILTER (WHERE c.assigned_agent_id IS NULL),
              COUNT(*) FILTER (WHERE c.assigned_agent_id IS NOT NULL AND a.agent_id IS NOT NULL
                               AND a.agent_name IS NOT NULL),
              COUNT(*) FILTER (WHERE c.assigned_agent_id IS NOT NULL AND a.agent_id IS NOT NULL
                               AND a.agent_name IS NULL),
              COUNT(*) FILTER (WHERE c.assigned_agent_id IS NOT NULL AND a.agent_id IS NULL)
            FROM support.cases c
            LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id
        """)
        counts = dict(zip(["1_clave_nula", "2_relacion_con_nombre", "3_relacion_nombre_nulo",
                           "4_clave_sin_fila"], cursor.fetchone()))
    connection.rollback()
finally:
    connection.close()

report = {
    "server_version": version,
    "session_read_only": read_only,
    "foreign_keys_on_assigned_agent_id": foreign_keys,
    "referenced_keys_support_agents": referenced_keys,
    "columns": columns,
    "fk_triggers": fk_triggers,
    "observed_counts": counts,
}
Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1))
