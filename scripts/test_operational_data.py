from backend.app.repositories.vector_repository import (
    get_connection,
)


EXPECTED_COUNTS = {
    # Atlas
    "public.customers": 12,
    "public.invoices": 30,
    "public.invoice_items": 90,
    "public.manual_reviews": 10,

    # Boreal
    "public.warehouses": 5,
    "public.products": 20,
    "public.inventory": 60,
    "public.movements": 50,

    # Cobalto
    "support.customers": 15,
    "support.agents": 6,
    "support.cases": 40,
    "support.case_events": 88,
    "support.case_reopenings": 10,
}


def get_count(cursor, table_name: str) -> int:

    cursor.execute(
        f"SELECT COUNT(*) FROM {table_name};"
    )

    return cursor.fetchone()[0]


def print_check(
    description: str,
    actual,
    expected,
):

    status = (
        "OK"
        if actual == expected
        else "ERROR"
    )

    print(
        f"[{status}] "
        f"{description}: "
        f"{actual} "
        f"(esperado: {expected})"
    )


def main():

    connection = get_connection()

    try:

        with connection.cursor() as cursor:

            print("\n" + "=" * 70)
            print("VALIDACIÓN DE TABLAS")
            print("=" * 70)

            for table_name, expected in EXPECTED_COUNTS.items():

                actual = get_count(
                    cursor,
                    table_name,
                )

                print_check(
                    table_name,
                    actual,
                    expected,
                )

            # ====================================================
            # ATLAS
            # ====================================================

            print("\n" + "=" * 70)
            print("VALIDACIÓN ATLAS")
            print("=" * 70)

            cursor.execute(
                """
                SELECT COUNT(*)
                FROM public.invoices
                WHERE status = 'REJECTED';
                """
            )

            rejected = cursor.fetchone()[0]

            print(
                f"Facturas rechazadas: {rejected}"
            )

            cursor.execute(
                """
                SELECT COUNT(*)
                FROM (
                    SELECT
                        invoice_id
                    FROM public.processing_attempts
                    WHERE attempt_type = 'FUNCTIONAL'
                    GROUP BY invoice_id
                    HAVING COUNT(*) > 3
                ) AS result;
                """
            )

            over_three_attempts = (
                cursor.fetchone()[0]
            )

            print(
                "Facturas con más de "
                f"3 intentos funcionales: "
                f"{over_three_attempts}"
            )

            cursor.execute(
                """
                SELECT COUNT(*)
                FROM public.manual_reviews
                WHERE review_status = 'PENDING';
                """
            )

            pending_reviews = (
                cursor.fetchone()[0]
            )

            print(
                "Revisiones manuales pendientes: "
                f"{pending_reviews}"
            )

            # ====================================================
            # BOREAL
            # ====================================================

            print("\n" + "=" * 70)
            print("VALIDACIÓN BOREAL")
            print("=" * 70)

            cursor.execute(
                """
                SELECT COUNT(*)
                FROM public.movements
                WHERE status = 'ERROR';
                """
            )

            error_movements = (
                cursor.fetchone()[0]
            )

            print(
                "Movimientos con error: "
                f"{error_movements}"
            )

            cursor.execute(
                """
                SELECT COUNT(*)
                FROM public.inventory
                WHERE quantity < 20;
                """
            )

            low_stock = cursor.fetchone()[0]

            print(
                "Registros de inventario "
                f"con stock < 20: {low_stock}"
            )

            # ====================================================
            # COBALTO
            # ====================================================

            print("\n" + "=" * 70)
            print("VALIDACIÓN COBALTO")
            print("=" * 70)

            cursor.execute(
                """
                SELECT COUNT(*)
                FROM support.cases
                WHERE priority = 'CRITICAL'
                  AND status <> 'CLOSED';
                """
            )

            critical_open = (
                cursor.fetchone()[0]
            )

            print(
                "Casos críticos no cerrados: "
                f"{critical_open}"
            )

            cursor.execute(
                """
                SELECT COUNT(DISTINCT case_id)
                FROM support.case_reopenings;
                """
            )

            reopened = cursor.fetchone()[0]

            print(
                f"Casos reabiertos: {reopened}"
            )

            # ====================================================
            # VALIDACIÓN DE FK / HUÉRFANOS
            # ====================================================

            print("\n" + "=" * 70)
            print("VALIDACIÓN DE RELACIONES")
            print("=" * 70)

            relationship_checks = {
                "Facturas sin cliente": """
                    SELECT COUNT(*)
                    FROM public.invoices i
                    LEFT JOIN public.customers c
                        ON c.customer_id = i.customer_id
                    WHERE c.customer_id IS NULL;
                """,

                "Items sin factura": """
                    SELECT COUNT(*)
                    FROM public.invoice_items ii
                    LEFT JOIN public.invoices i
                        ON i.invoice_id = ii.invoice_id
                    WHERE i.invoice_id IS NULL;
                """,

                "Movimientos sin almacén": """
                    SELECT COUNT(*)
                    FROM public.movements m
                    LEFT JOIN public.warehouses w
                        ON w.warehouse_id = m.warehouse_id
                    WHERE w.warehouse_id IS NULL;
                """,

                "Movimientos sin producto": """
                    SELECT COUNT(*)
                    FROM public.movements m
                    LEFT JOIN public.products p
                        ON p.product_id = m.product_id
                    WHERE p.product_id IS NULL;
                """,

                "Casos sin cliente": """
                    SELECT COUNT(*)
                    FROM support.cases sc
                    LEFT JOIN support.customers c
                        ON c.customer_id = sc.customer_id
                    WHERE c.customer_id IS NULL;
                """,

                "Casos con agente inexistente": """
                    SELECT COUNT(*)
                    FROM support.cases sc
                    LEFT JOIN support.agents a
                        ON a.agent_id = sc.assigned_agent_id
                    WHERE sc.assigned_agent_id IS NOT NULL
                      AND a.agent_id IS NULL;
                """,
            }

            for description, query in relationship_checks.items():

                cursor.execute(query)

                count = cursor.fetchone()[0]

                print_check(
                    description,
                    count,
                    0,
                )

    finally:

        connection.close()


if __name__ == "__main__":
    main()