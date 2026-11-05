"""Comprobación de solo lectura de assistant_config.conversation_turns en la base activa.

- Sesión READ ONLY; solo consultas al catálogo (information_schema, pg_indexes,
  pg_constraint). No lee filas del historial ni ejecuta DDL.
- Usa la conexión configurada del backend (get_connection); no imprime host,
  usuario, base ni contraseña.
- Evalúa la compatibilidad con las mismas funciones del instalador.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from backend.app.repositories.vector_repository import get_connection
from scripts import create_conversation_turns_table as installer

connection = get_connection()
connection.read_only = True  # psycopg: toda transacción de esta conexión es READ ONLY

try:
    with connection.cursor() as cursor:
        cursor.execute("SHOW transaction_read_only")
        read_only = cursor.fetchone()[0]

        kind = installer._table_kind(cursor)
        columns = installer._columns(cursor) if kind else {}
        index_present = installer._index_exists(cursor) if kind else False

        indexes, constraints = [], []
        if kind:
            cursor.execute(
                "SELECT indexname, indexdef FROM pg_indexes "
                "WHERE schemaname = %s AND tablename = %s ORDER BY indexname",
                (installer.SCHEMA, installer.TABLE),
            )
            indexes = cursor.fetchall()
            cursor.execute(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conrelid = %s::regclass ORDER BY conname",
                (f"{installer.SCHEMA}.{installer.TABLE}",),
            )
            constraints = cursor.fetchall()
        cursor.execute("SELECT current_setting('server_version')")
        version = cursor.fetchone()[0]
    connection.rollback()
finally:
    connection.close()

problems = installer.compatibility_problems(kind, columns) if kind else []
if kind is None:
    would_do = ["Crear esquema (si falta), tabla e índice."]
elif problems:
    would_do = ["Nada: informaría incompatibilidad y terminaría con código 2."]
elif not index_present:
    would_do = [f"Crear el índice {installer.INDEX} (conversation_id, id DESC)."]
else:
    would_do = ["Nada: estado verified sin acciones."]

report = {
    "server_version": version,
    "session_read_only": read_only,
    "table_kind": kind,
    "columns": columns,
    "indexes": [list(item) for item in indexes],
    "constraints": [list(item) for item in constraints],
    "required_index_present": index_present,
    "compatibility_problems": problems,
    "installer_would_do": would_do,
}
Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1))
