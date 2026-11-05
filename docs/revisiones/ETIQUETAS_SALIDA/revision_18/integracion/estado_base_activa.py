"""Lectura (transacción READ ONLY) del estado de la base activa relevante para la integración. Sin claves en la salida."""
import sys
from pathlib import Path
from dotenv import load_dotenv
sys.path.insert(0, '.')
load_dotenv(Path('../prototype/.env'), override=False)
from backend.app.repositories.vector_repository import get_connection
connection = get_connection()
connection.read_only = True
try:
    with connection.cursor() as cursor:
        print('destino:', connection.info.host, connection.info.port, connection.info.dbname)
        for name in ('assistant_config', ):
            cursor.execute("SELECT count(*) FROM information_schema.schemata WHERE schema_name = %s", (name,))
            print('esquema', name, 'existe:', cursor.fetchone()[0] == 1)
        for table in ('assistant_config.confluence_page_structure', 'assistant_config.documentary_rules',
                      'assistant_config.conversation_turns', 'assistant_config.monday_pending_queries',
                      'assistant_config.monday_board_semantics', 'public.knowledge_chunks', 'public.confluence_sync_pages'):
            cursor.execute("SELECT to_regclass(%s) IS NOT NULL", (table,))
            exists = cursor.fetchone()[0]
            count = None
            if exists:
                cursor.execute(f"SELECT count(*) FROM {table}")
                count = cursor.fetchone()[0]
            print(f'{table}: existe={exists} filas={count}')
        cursor.execute("SELECT count(*), count(*) FILTER (WHERE sync_status = 'synced') FROM confluence_sync_pages")
        print('confluence_sync_pages total/synced:', cursor.fetchone())
    connection.rollback()
finally:
    connection.close()
