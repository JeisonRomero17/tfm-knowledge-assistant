"""Comprobación de solo lectura: tipos de las fechas de support.cases y
convención documentada de almacenamiento.

Sesión READ ONLY con rollback; sin LLM. Solo imprime metadatos (tipos,
comentarios, zona de sesión) y los títulos de los fragmentos documentales que
mencionan una zona horaria; nunca host, usuario, base, contraseña ni filas.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_12\\propuesta_documentacion_sla\\herramientas\\metadatos_fechas_lectura.py <salida.json>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from backend.app.repositories.vector_repository import get_connection

connection = get_connection()
connection.read_only = True
try:
    with connection.cursor() as cursor:
        cursor.execute("SHOW transaction_read_only")
        read_only = cursor.fetchone()[0]
        cursor.execute("""
            SELECT c.column_name, c.data_type, c.datetime_precision, c.is_nullable,
                   col_description((quote_ident(c.table_schema) || '.' || quote_ident(c.table_name))::regclass,
                                   c.ordinal_position)
            FROM information_schema.columns c
            WHERE c.table_schema = 'support' AND c.table_name = 'cases'
              AND c.column_name IN ('created_at', 'closed_at', 'updated_at')
            ORDER BY c.ordinal_position""")
        columns = [{"column": n, "data_type": t, "precision": p, "nullable": nl, "comment": cm}
                   for n, t, p, nl, cm in cursor.fetchall()]
        cursor.execute("SELECT obj_description('support.cases'::regclass, 'pg_class')")
        table_comment = cursor.fetchone()[0]
        cursor.execute("SELECT current_setting('TimeZone'), "
                       "(SELECT setting FROM pg_settings WHERE name = 'TimeZone'), "
                       "(SELECT boot_val FROM pg_settings WHERE name = 'TimeZone')")
        session_tz, setting_tz, boot_tz = cursor.fetchone()
        cursor.execute("""
            SELECT d.datname, s.setconfig
            FROM pg_db_role_setting s LEFT JOIN pg_database d ON d.oid = s.setdatabase""")
        role_db_settings = [{"database": d is not None, "config": [c for c in (cfg or []) if 'timezone' in c.lower()]}
                            for d, cfg in cursor.fetchall()]
        cursor.execute("""
            SELECT DISTINCT page_title, domain
            FROM knowledge_chunks
            WHERE text ~* '(\\mUTC\\M|zona horaria|huso horario|hora local|time ?zone|GMT)'
            ORDER BY 1""")
        documented = [{"page_title": title, "domain": domain} for title, domain in cursor.fetchall()]
    connection.rollback()
finally:
    connection.close()

report = {
    "session_read_only": read_only,
    "support_cases_columns": columns,
    "support_cases_table_comment": table_comment,
    "session_timezone": session_tz,
    "server_timezone_setting": setting_tz,
    "server_timezone_boot_value": boot_tz,
    "role_or_database_timezone_overrides": [item for item in role_db_settings if item["config"]],
    "documentation_pages_mentioning_a_timezone": documented,
}
Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1))
