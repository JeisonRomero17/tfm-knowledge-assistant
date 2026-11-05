"""
Crea de forma idempotente las tablas de la revisión 18:
- assistant_config.confluence_page_structure: estructura de cada página sincronizada
  (confluence_structure_service), guardada por la sincronización junto con sus fragmentos;
- assistant_config.documentary_rules: caché de reglas extraídas automáticamente
  (documentary_rule_service), con clave de página, versión, hash del HTML, contrato y modelo.

Si una tabla ya existe, primero comprueba que sea compatible con las lecturas y escrituras de
backend/app/repositories/documentary_rules_repository.py. Si no lo es, informa y termina con código 2
sin ejecutar ningún DDL: no borra, no altera columnas ni modifica datos.

Uso, desde prototype/ (NO ejecutado en la revisión 18 sin autorización):
    python -m scripts.create_documentary_rules_tables
"""

import sys

SCHEMA = "assistant_config"
TABLES = {
    "confluence_page_structure": {
        "ddl": f"""
            CREATE TABLE IF NOT EXISTS {SCHEMA}.confluence_page_structure (
                page_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                storage_sha256 TEXT NOT NULL,
                structure JSONB NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (page_id, version, storage_sha256),
                CONSTRAINT confluence_page_structure_object_check CHECK (jsonb_typeof(structure) = 'object')
            );
        """,
        "columns": {"page_id": {"text", "character varying"}, "version": {"integer", "bigint"},
                    "storage_sha256": {"text", "character varying"}, "structure": {"jsonb"}},
    },
    "documentary_rules": {
        "ddl": f"""
            CREATE TABLE IF NOT EXISTS {SCHEMA}.documentary_rules (
                page_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                storage_sha256 TEXT NOT NULL,
                contract_sha256 TEXT NOT NULL,
                model TEXT NOT NULL,
                rules JSONB NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (page_id, version, storage_sha256, contract_sha256, model),
                CONSTRAINT documentary_rules_object_check CHECK (jsonb_typeof(rules) = 'object')
            );
        """,
        "columns": {"page_id": {"text", "character varying"}, "version": {"integer", "bigint"},
                    "storage_sha256": {"text", "character varying"}, "contract_sha256": {"text", "character varying"},
                    "model": {"text", "character varying"}, "rules": {"jsonb"}},
    },
}
PRIMARY_KEYS = {
    "confluence_page_structure": ["page_id", "version", "storage_sha256"],
    "documentary_rules": ["page_id", "version", "storage_sha256", "contract_sha256", "model"],
}


def _table_kind(cursor, table):
    cursor.execute("SELECT table_type FROM information_schema.tables WHERE table_schema = %s AND table_name = %s",
                   (SCHEMA, table))
    row = cursor.fetchone()
    return row[0] if row else None


def _columns(cursor, table):
    cursor.execute("SELECT column_name, data_type FROM information_schema.columns "
                   "WHERE table_schema = %s AND table_name = %s", (SCHEMA, table))
    return dict(cursor.fetchall())


def _primary_key(cursor, table):
    cursor.execute(
        """
        SELECT a.attname FROM pg_index i
        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
        WHERE i.indrelid = %s::regclass AND i.indisprimary
        ORDER BY array_position(i.indkey, a.attnum)
        """, (f"{SCHEMA}.{table}",))
    return [row[0] for row in cursor.fetchall()]


def compatibility_problems(table, kind, columns, primary_key):
    """Problemas que impedirían las lecturas y escrituras del repositorio. Lista vacía: compatible."""
    if kind != "BASE TABLE":
        return [f"{SCHEMA}.{table} existe, pero no es una tabla ({kind})."]
    problems = []
    for name, types in TABLES[table]["columns"].items():
        if name not in columns:
            problems.append(f"{SCHEMA}.{table}: falta la columna {name}.")
        elif columns[name] not in types:
            problems.append(f"{SCHEMA}.{table}: la columna {name} es {columns[name]}; se esperaba "
                            f"{' o '.join(sorted(types))}.")
    if primary_key != PRIMARY_KEYS[table]:
        problems.append(f"{SCHEMA}.{table}: la clave primaria es {primary_key}; se esperaba {PRIMARY_KEYS[table]} "
                        "(ON CONFLICT la necesita).")
    return problems


def main():
    from backend.app.repositories.vector_repository import get_connection
    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            problems = []
            for table in TABLES:
                kind = _table_kind(cursor, table)
                if kind is not None:
                    problems += compatibility_problems(table, kind, _columns(cursor, table), _primary_key(cursor, table))
            if problems:
                for problem in problems:
                    print("[INCOMPATIBLE]", problem)
                connection.rollback()
                return 2
            cursor.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA};")
            for table, spec in TABLES.items():
                cursor.execute(spec["ddl"])
        connection.commit()
        print("Tablas de la revisión 18 listas:", ", ".join(f"{SCHEMA}.{t}" for t in TABLES))
        return 0
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    sys.exit(main())
