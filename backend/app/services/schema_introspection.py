from backend.app.repositories.vector_repository import (
    get_connection,
)


EXCLUDED_TABLES = {
    "public.knowledge_chunks",
}


def get_tables() -> list[dict]:

    connection = get_connection()

    try:

        with connection.cursor() as cursor:

            cursor.execute(
                """
                SELECT
                    table_schema,
                    table_name
                FROM information_schema.tables
                WHERE table_type = 'BASE TABLE'
                  AND table_schema NOT IN (
                    'pg_catalog',
                    'information_schema',
                    'assistant_config'
                  )
                ORDER BY table_schema, table_name;
                """
            )

            tables = []

            for schema_name, table_name in cursor.fetchall():

                qualified_name = (
                    f"{schema_name}.{table_name}"
                )

                if qualified_name in EXCLUDED_TABLES:
                    continue

                tables.append(
                    {
                        "schema": schema_name,
                        "table": table_name,
                        "qualified_name": qualified_name,
                    }
                )

            return tables

    finally:
        connection.close()


def get_columns(
    schema_name: str,
    table_name: str,
) -> list[dict]:

    connection = get_connection()

    try:

        with connection.cursor() as cursor:

            cursor.execute(
                """
                SELECT
                    column_name,
                    data_type,
                    is_nullable
                FROM information_schema.columns
                WHERE table_schema = %s
                  AND table_name = %s
                ORDER BY ordinal_position;
                """,
                (
                    schema_name,
                    table_name,
                ),
            )

            return [
                {
                    "name": column_name,
                    "type": data_type,
                    "nullable": (
                        is_nullable == "YES"
                    ),
                }
                for (
                    column_name,
                    data_type,
                    is_nullable,
                )
                in cursor.fetchall()
            ]

    finally:
        connection.close()


def get_foreign_keys(
    schema_name: str,
    table_name: str,
) -> list[dict]:

    connection = get_connection()

    try:

        with connection.cursor() as cursor:

            cursor.execute(
                """
                SELECT
                    kcu.column_name,
                    ccu.table_schema,
                    ccu.table_name,
                    ccu.column_name
                FROM information_schema.table_constraints tc

                JOIN information_schema.key_column_usage kcu
                    ON tc.constraint_name = kcu.constraint_name
                    AND tc.constraint_schema = kcu.constraint_schema

                JOIN information_schema.constraint_column_usage ccu
                    ON ccu.constraint_name = tc.constraint_name
                    AND ccu.constraint_schema = tc.constraint_schema

                WHERE tc.constraint_type = 'FOREIGN KEY'
                  AND tc.table_schema = %s
                  AND tc.table_name = %s

                ORDER BY kcu.column_name;
                """,
                (
                    schema_name,
                    table_name,
                ),
            )

            return [
                {
                    "column": column_name,
                    "references": (
                        f"{reference_schema}."
                        f"{reference_table}."
                        f"{reference_column}"
                    ),
                }
                for (
                    column_name,
                    reference_schema,
                    reference_table,
                    reference_column,
                )
                in cursor.fetchall()
            ]

    finally:
        connection.close()


def introspect_database() -> list[dict]:

    result = []

    for table in get_tables():

        result.append(
            {
                **table,

                "columns": get_columns(
                    table["schema"],
                    table["table"],
                ),

                "foreign_keys": get_foreign_keys(
                    table["schema"],
                    table["table"],
                ),
            }
        )

    return result