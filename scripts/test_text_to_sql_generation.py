from backend.app.services.text_to_sql_service import (
    TextToSQLService,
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
            "¿Qué clientes tienen facturas rechazadas?"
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
            "¿Cuántos movimientos tienen estado de error?"
        ),
    },
    {
        "domain": "boreal",
        "question": (
            "¿Qué productos tienen menos de 20 unidades "
            "en algún almacén?"
        ),
    },
    {
        "domain": "cobalto",
        "question": (
            "¿Cuántos casos críticos no están cerrados?"
        ),
    },
    {
        "domain": "cobalto",
        "question": (
            "¿Qué agentes tienen casos críticos asignados?"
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

    service = TextToSQLService()

    for index, test in enumerate(
        TEST_CASES,
        start=1,
    ):

        print(
            "\n"
            + "=" * 80
        )

        print(
            f"CASO {index}"
        )

        print(
            f"Dominio: {test['domain']}"
        )

        print(
            f"Pregunta: {test['question']}"
        )

        result = service.generate(
            question=test["question"],
            domain=test["domain"],
        )

        print("\nSQL:")
        print(result.sql)

        print("\nTablas declaradas:")
        for table in result.tables_used:
            print(f"  - {table}")

        print("\nExplicación:")
        print(result.explanation)


if __name__ == "__main__":
    main()