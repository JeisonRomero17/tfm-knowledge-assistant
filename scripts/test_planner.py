from backend.app.services.planner_service import (
    PlannerService,
)


TEST_CASES = [

    # PostgreSQL
    "¿Cuántas facturas rechazadas existen en Atlas?",

    # RAG
    (
        "¿Cuántos reintentos automáticos están "
        "permitidos para una factura rechazada "
        "de Atlas?"
    ),

    # Monday
    (
        "¿Qué tareas de Boreal están actualmente "
        "en curso?"
    ),

    # RAG + PostgreSQL
    (
        "¿Qué facturas de Atlas tienen más "
        "intentos funcionales que el máximo "
        "permitido?"
    ),

    # Monday + RAG
    (
        "¿Qué tarea de Cobalto está relacionada "
        "con la gestión de SLA y cuál es el "
        "tiempo máximo documentado para una "
        "solicitud crítica?"
    ),

    # Monday + PostgreSQL
    (
        "¿Qué tareas relacionadas con la "
        "integración WMS de Boreal están en curso "
        "y cuántos movimientos presentan error?"
    ),

    # Tres fuentes
    (
        "En Atlas, ¿cuál es el máximo de intentos "
        "funcionales permitido, qué facturas "
        "superan ese máximo y qué tarea relacionada "
        "con facturas rechazadas está en curso?"
    ),
    # Casos para nueva identificación de proyectos dinámica
    (
    "¿Qué tareas de Orion están actualmente en curso?"
    ),
    (
        "¿Cuántas órdenes rechazadas existen en Orion?"
    ),
]


def main():

    planner = PlannerService()

    for index, question in enumerate(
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
            f"Pregunta: {question}"
        )

        plan = planner.plan(
            question
        )

        print(
            "\nReasoning:"
        )

        print(
            plan.reasoning
        )

        print("\nSteps:")

        for step in plan.steps:
            print(
                f"\n{step.step_id}"
            )
            print(
                f"Tool: {step.tool}"
            )
            print(
                f"Domain: {step.domain}"
            )
            print(
                f"Depends on: {step.depends_on}"
            )
            print(
                f"Query: {step.query}"
            )


if __name__ == "__main__":
    main()