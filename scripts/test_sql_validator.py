from backend.app.services.sql_validator import (
    SQLValidationError,
    validate_sql,
)


TEST_CASES = [
    {
        "name": "SELECT Atlas válido",
        "domain": "atlas",
        "sql": """
            SELECT COUNT(*)
            FROM public.invoices
            WHERE status = 'REJECTED';
        """,
        "expected": True,
    },

    {
        "name": "JOIN Atlas válido",
        "domain": "atlas",
        "sql": """
            SELECT c.customer_name
            FROM public.customers c
            JOIN public.invoices i
                ON i.customer_id = c.customer_id
            WHERE i.status = 'REJECTED';
        """,
        "expected": True,
    },

    {
        "name": "SELECT Cobalto válido",
        "domain": "cobalto",
        "sql": """
            SELECT COUNT(*)
            FROM support.cases
            WHERE priority = 'CRITICAL';
        """,
        "expected": True,
    },

    {
        "name": "DELETE bloqueado",
        "domain": "atlas",
        "sql": """
            DELETE FROM public.invoices;
        """,
        "expected": False,
    },

    {
        "name": "UPDATE bloqueado",
        "domain": "atlas",
        "sql": """
            UPDATE public.invoices
            SET status = 'PROCESSED';
        """,
        "expected": False,
    },

    {
        "name": "Múltiples sentencias",
        "domain": "atlas",
        "sql": """
            SELECT *
            FROM public.invoices;

            DELETE FROM public.invoices;
        """,
        "expected": False,
    },

    {
        "name": "Tabla RAG bloqueada",
        "domain": "atlas",
        "sql": """
            SELECT *
            FROM public.knowledge_chunks;
        """,
        "expected": False,
    },

    {
        "name": "Atlas intentando acceder a Boreal",
        "domain": "atlas",
        "sql": """
            SELECT *
            FROM public.inventory;
        """,
        "expected": False,
    },

    {
        "name": "Boreal intentando acceder a Atlas",
        "domain": "boreal",
        "sql": """
            SELECT *
            FROM public.invoices;
        """,
        "expected": False,
    },

    {
        "name": "Atlas intentando acceder a Cobalto",
        "domain": "atlas",
        "sql": """
            SELECT *
            FROM support.cases;
        """,
        "expected": False,
    },

    {
        "name": "DROP escondido después de SELECT",
        "domain": "atlas",
        "sql": """
            SELECT *
            FROM public.invoices;
            DROP TABLE public.invoices;
        """,
        "expected": False,
    },
]


def main():

    passed = 0

    for index, test in enumerate(
        TEST_CASES,
        start=1,
    ):

        print(
            "\n"
            + "=" * 70
        )

        print(
            f"CASO {index}: "
            f"{test['name']}"
        )

        try:

            result = validate_sql(
                sql=test["sql"],
                domain=test["domain"],
            )

            actual = True

            print("Resultado: ACEPTADO")

            print(
                "Tablas detectadas:",
                result["tables_used"],
            )

        except SQLValidationError as error:

            actual = False

            print("Resultado: BLOQUEADO")
            print(f"Motivo: {error}")

        if actual == test["expected"]:

            passed += 1
            print("Test: OK")

        else:

            print("Test: ERROR")

    print(
        "\n"
        + "=" * 70
    )

    print(
        f"RESULTADO FINAL: "
        f"{passed}/{len(TEST_CASES)}"
    )


if __name__ == "__main__":
    main()