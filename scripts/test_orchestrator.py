from backend.app.services.orchestrator_service import (
    OrchestratorService,
)


TEST_CASES = [
    # ========================================================
    # CASO 1 - Solo RAG
    # ========================================================
    (
        "¿Cuántos intentos automáticos están permitidos "
        "para una factura rechazada de Atlas?"
    ),

    # ========================================================
    # CASO 2 - Solo Monday
    # ========================================================
    (
        "¿Qué tareas de Boreal están actualmente en curso?"
    ),

    # ========================================================
    # CASO 3 - Solo SQL
    # ========================================================
    (
        "¿Cuántas facturas rechazadas existen en Atlas?"
    ),

    # ========================================================
    # CASO 4 - RAG -> SQL
    # ========================================================
    (
        "¿Qué facturas de Atlas tienen más intentos "
        "funcionales que el máximo permitido?"
    ),

    # ========================================================
    # CASO 5 - Monday + RAG
    # ========================================================
    (
        "¿Qué tarea de Cobalto está relacionada con la "
        "gestión de SLA y cuál es el tiempo máximo "
        "documentado para una solicitud crítica?"
    ),

    # ========================================================
    # CASO 6 - Monday + SQL
    # ========================================================
    (
        "¿Qué tareas relacionadas con la integración WMS "
        "de Boreal están en curso y cuántos movimientos "
        "presentan error?"
    ),

    # ========================================================
    # CASO 7 - RAG -> SQL + Monday
    # ========================================================
    (
        "En Atlas, ¿cuál es el máximo de intentos "
        "funcionales permitido, qué facturas superan ese "
        "máximo y qué tarea relacionada con facturas "
        "rechazadas está en curso?"
    ),
     (
        "¿Cuántas facturas rechazadas existen en Atlas?"
    ),
    (
        "¿Qué tareas de Orion están actualmente en curso?"
    ),
    (
        "¿Cuántas órdenes rechazadas existen en Orion?"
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

        result = orchestrator.ask(
            question
        )

        # ====================================================
        # Plan
        # ====================================================

        print(
            "\nPLAN:"
        )

        for step in result[
            "plan"
        ][
            "steps"
        ]:

            print(
                {
                    "step_id": step[
                        "step_id"
                    ],
                    "tool": step[
                        "tool"
                    ],
                    "domain": step[
                        "domain"
                    ],
                    "query": step[
                        "query"
                    ],
                    "status": step[
                        "status"
                    ],
                    "priority": step[
                        "priority"
                    ],
                    "group": step[
                        "group"
                    ],
                    "depends_on": step[
                        "depends_on"
                    ],
                }
            )

        # ====================================================
        # Resultados de herramientas
        # ====================================================

        print(
            "\nRESULTADOS DE HERRAMIENTAS:"
        )

        for step_id, step_data in (
            result["steps"].items()
        ):

            print(
                "\n"
                + "-" * 70
            )

            print(
                f"{step_id} "
                f"({step_data['tool']})"
            )

            print(
                step_data["result"]
            )

        # ====================================================
        # Respuesta sintetizada
        # ====================================================

        print(
            "\n"
            + "-" * 70
        )

        print(
            "RESPUESTA FINAL:"
        )

        print(
            result["answer"]
        )

        # ====================================================
        # Fuentes
        # ====================================================

        print(
            "\nFUENTES:"
        )

        if not result["sources"]:
            print(
                "No se registraron fuentes."
            )

        for source in result[
            "sources"
        ]:

            print(
                source
            )


if __name__ == "__main__":
    main()