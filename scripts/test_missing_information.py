from backend.app.services.orchestrator_service import (
    OrchestratorService,
)


TEST_CASES = [
    # Información documental inexistente
    (
        "¿Cuál es el protocolo de recuperación ante "
        "desastres documentado para Atlas?"
    ),

    # Tareas que no deberían existir
    (
        "¿Qué tareas bloqueadas existen actualmente "
        "en Boreal?"
    ),

    # Datos operacionales sin coincidencias
    (
        "¿Qué facturas de Atlas tienen un importe "
        "mayor a 1000000?"
    ),
]


def main():

    orchestrator = OrchestratorService()

    for index, question in enumerate(
        TEST_CASES,
        start=1,
    ):

        print(
            "\n"
            + "=" * 90
        )

        print(
            f"CASO {index}"
        )

        print(
            f"Pregunta: {question}"
        )

        try:

            result = orchestrator.ask(
                question
            )

            print(
                "\nPLAN:"
            )

            for step in result[
                "plan"
            ][
                "steps"
            ]:

                print(step)

            print(
                "\nRESULTADOS:"
            )

            for step_id, step_data in (
                result["steps"].items()
            ):

                print(
                    f"\n{step_id} "
                    f"({step_data['tool']})"
                )

                print(
                    step_data["result"]
                )

            print(
                "\nRESPUESTA FINAL:"
            )

            print(
                result["answer"]
            )

            print(
                "\nFUENTES:"
            )

            for source in result[
                "sources"
            ]:

                print(source)

        except Exception as error:

            print(
                "\nERROR:"
            )

            print(
                type(error).__name__
            )

            print(
                str(error)
            )


if __name__ == "__main__":
    main()