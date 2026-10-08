from backend.app.services.sql_service import (
    SQLService,
)


TEST_CASES = [
    {
        "domain": "atlas",
        "question": (
            "¿Cuántas facturas rechazadas existen?"
        ),
    },
    {
        "domain": "atlas",
        "question": (
            "¿Qué facturas tienen más de tres "
            "intentos funcionales?"
        ),
    },
    {
        "domain": "boreal",
        "question": (
            "¿Cuántos movimientos tienen "
            "estado de error?"
        ),
    },
    {
        "domain": "cobalto",
        "question": (
            "¿Cuántos casos críticos "
            "no están cerrados?"
        ),
    },
    {
        "domain": "cobalto",
        "question": (
            "¿Cuántos casos han sido reabiertos?"
        ),
    },
]


def main():

    service = SQLService()

    for index, test in enumerate(
        TEST_CASES,
        start=1,
    ):

        print(
            "\n"
            + "=" * 80
        )

        print(f"CASO {index}")
        print(
            f"Pregunta: {test['question']}"
        )

        result = service.ask(
            question=test["question"],
            domain=test["domain"],
        )

        print("\nSQL generado:")
        print(
            result["generated_sql"]
        )

        print(
            "\nTablas declaradas:",
            result["declared_tables"],
        )

        print(
            "Tablas validadas:",
            result["validated_tables"],
        )

        print(
            "\nResultado:"
        )

        for row in result["rows"]:
            print(row)


if __name__ == "__main__":
    main()