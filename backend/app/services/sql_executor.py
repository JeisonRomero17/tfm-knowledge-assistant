from backend.app.repositories.vector_repository import (
    get_connection,
)

from backend.app.services.sql_validator import (
    validate_sql,
)
from backend.app.services.performance_service import measure_stage
from backend.app.services.sql_operation_facts_service import uses_current_time

DEFAULT_MAX_ROWS = 100
STATEMENT_TIMEOUT_MS = 5000
# El instante actual de una consulta se expresa siempre en esta zona, con cualquier configuración del servidor.
SESSION_TIME_ZONE = "UTC"
# Inicio de la transacción: el mismo valor que devuelven CURRENT_TIMESTAMP y now() en la consulta.
TRANSACTION_INSTANT_SQL = (
    "SELECT to_char(CURRENT_TIMESTAMP AT TIME ZONE 'UTC', "
    "'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"'), CURRENT_DATE::text;"
)

@measure_stage("sql.database_total")
def execute_read_only_sql(
    sql: str,
    domain: str,
    max_rows: int = DEFAULT_MAX_ROWS,
    relative_bounds: tuple | list = (),
) -> dict:

    # Un límite no positivo devolvería un resultado vacío o parcial
    # indistinguible de uno completo. Se rechaza antes de ejecutar.
    if (
        not isinstance(max_rows, int)
        or isinstance(max_rows, bool)
        or max_rows < 1
    ):
        raise ValueError(
            "max_rows debe ser un entero positivo."
        )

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

            cursor.execute(
                f"SET LOCAL TIME ZONE '{SESSION_TIME_ZONE}';"
            )

            # Solo si la consulta usa el instante actual, y en su misma transacción.
            transaction_instant = transaction_current_date = None
            evaluated_bounds = []
            if uses_current_time(sql):
                cursor.execute(TRANSACTION_INSTANT_SQL)
                transaction_instant, transaction_current_date = cursor.fetchone()

            # Límites de los periodos, con las mismas expresiones que usa la consulta y en su transacción.
            if relative_bounds:
                expressions = [item for bound in relative_bounds for item in (bound["lower"], bound["upper"]) if item]
                cursor.execute("SELECT " + ", ".join(f"({item})::date::text" for item in expressions) + ";")
                values = iter(cursor.fetchone())
                evaluated_bounds = [
                    {**bound, "from": next(values) if bound["lower"] else None, "to": next(values)}
                    for bound in relative_bounds
                ]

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
                # row_count conserva su significado: filas devueltas.
                "row_count": len(
                    serialized_rows
                ),
                "returned_row_count": len(
                    serialized_rows
                ),
                # Con truncamiento el total no se calculó;
                # no se deduce de las filas devueltas.
                "total_row_count": (
                    None
                    if truncated
                    else len(serialized_rows)
                ),
                "truncated": truncated,
                **(
                    {"transaction_instant": transaction_instant, "transaction_current_date": transaction_current_date,
                     "transaction_relative_bounds": evaluated_bounds}
                    if transaction_instant
                    else {}
                ),
            }

    finally:

        # No necesitamos conservar ninguna
        # transacción abierta.
        connection.rollback()
        connection.close()