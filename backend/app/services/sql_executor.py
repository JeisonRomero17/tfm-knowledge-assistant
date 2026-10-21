from backend.app.repositories.vector_repository import (
    get_connection,
)

from backend.app.services.sql_validator import (
    validate_sql,
)
from backend.app.services.performance_service import measure_stage

DEFAULT_MAX_ROWS = 100
STATEMENT_TIMEOUT_MS = 5000

@measure_stage("sql.database_total")
def execute_read_only_sql(
    sql: str,
    domain: str,
    max_rows: int = DEFAULT_MAX_ROWS,
) -> dict:

    # Primero validamos el SQL a nivel aplicación.
    validation = validate_sql(
        sql=sql,
        domain=domain,
    )

    connection = get_connection()

    try:

        with connection.cursor() as cursor:
            #print("\n[SQL EXECUTOR] SQL REAL RECIBIDO:")
            #print(sql)
            #print("[SQL EXECUTOR] FIN SQL\n")
            # Defensa adicional a nivel PostgreSQL.
            cursor.execute(
                "SET TRANSACTION READ ONLY;"
            )

            cursor.execute(
                f"SET LOCAL statement_timeout = "
                f"{STATEMENT_TIMEOUT_MS};"
            )

            cursor.execute(sql)

            # Una consulta SELECT debería devolver
            # descripción de columnas.
            if cursor.description is None:

                raise ValueError(
                    "La consulta no produjo "
                    "un conjunto de resultados."
                )

            columns = [
                column.name
                for column in cursor.description
            ]

            # Traemos una fila adicional para saber
            # si hubo truncamiento.
            rows = cursor.fetchmany(
                max_rows + 1
            )

            truncated = (
                len(rows) > max_rows
            )

            if truncated:
                rows = rows[:max_rows]

            serialized_rows = [
                {
                    column: value
                    for column, value in zip(
                        columns,
                        row,
                    )
                }
                for row in rows
            ]

            return {
                "domain": domain,
                "sql": sql,
                "tables_used": validation[
                    "tables_used"
                ],
                "columns": columns,
                "rows": serialized_rows,
                "row_count": len(
                    serialized_rows
                ),
                "truncated": truncated,
            }

    finally:

        # No necesitamos conservar ninguna
        # transacción abierta.
        connection.rollback()
        connection.close()