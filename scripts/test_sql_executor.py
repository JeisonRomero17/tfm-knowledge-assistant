from backend.app.services.sql_executor import (
    execute_read_only_sql,
)


TEST_CASES = [
    {
        "domain": "atlas",
        "sql": """
            SELECT COUNT(*) AS rejected_invoices
            FROM public.invoices
            WHERE status = 'REJECTED';
        """,
    },

    {
        "domain": "boreal",
        "sql": """
            SELECT COUNT(*) AS error_movements
            FROM public.movements
            WHERE status = 'ERROR';
        """,
    },

    {
        "domain": "cobalto",
        "sql": """
            SELECT COUNT(*) AS critical_open_cases
            FROM support.cases
            WHERE priority = 'CRITICAL'
              AND status <> 'CLOSED';
        """,
    },

    {
        "domain": "cobalto",
        "sql": """
            SELECT COUNT(DISTINCT case_id)
                AS reopened_cases
            FROM support.case_reopenings;
        """,
    },
]


def main():

    for index, test in enumerate(
        TEST_CASES,
        start=1,
    ):

        print(
            "\n"
            + "=" * 70
        )

        print(f"CASO {index}")

        result = execute_read_only_sql(
            sql=test["sql"],
            domain=test["domain"],
        )

        print(
            f"Dominio: {result['domain']}"
        )

        print(
            f"Tablas: {result['tables_used']}"
        )

        print(
            f"Columnas: {result['columns']}"
        )

        print(
            f"Filas: {result['rows']}"
        )

        print(
            f"Truncado: {result['truncated']}"
        )


if __name__ == "__main__":
    main()