"""Solo lectura: semántica observable de las columnas temporales por dominio. Nunca muestra credenciales ni filas de negocio."""
import sys
sys.path.insert(0, '.')
from backend.app.repositories.vector_repository import get_connection
from backend.app.core.schema_registry import SCHEMA_REGISTRY

connection = get_connection()
try:
    with connection.cursor() as cursor:
        cursor.execute('SET TRANSACTION READ ONLY')
        cursor.execute("SET LOCAL statement_timeout = 10000")
        cursor.execute("""SELECT table_schema, table_name, column_name, data_type FROM information_schema.columns
                          WHERE table_schema IN ('public','support') AND data_type IN
                          ('timestamp with time zone','timestamp without time zone','date')
                          ORDER BY 1,2,3""")
        columns = cursor.fetchall()
        authorized = {}
        for domain, entry in SCHEMA_REGISTRY.items():
            tables = entry.get('tables', entry) if isinstance(entry, dict) else {}
            for table in tables:
                authorized.setdefault(table, []).append(domain)
        for schema, table, column, kind in columns:
            name = f'{schema}.{table}'
            cursor.execute(f'SELECT min("{column}"), max("{column}"), count("{column}"), count(*) FROM {schema}."{table}"')
            low, high, filled, total = cursor.fetchone()
            print(name, column, kind, 'dominios=' + ','.join(authorized.get(name, ['no_registrada'])), low, high, f'{filled}/{total}')
finally:
    connection.rollback()
    connection.close()
