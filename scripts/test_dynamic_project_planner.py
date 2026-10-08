from backend.app.services.planner_service import (
    PlannerService,
)


def main():

    service = PlannerService()

    questions = [
        "¿Qué tareas de Delta están en curso?",
        "¿Qué documentación de arquitectura existe para Delta?",
        "¿Cuántos registros operacionales tiene Delta?",
    ]

    print("=" * 80)
    print("DYNAMIC PROJECT PLANNER")
    print("=" * 80)

    for question in questions:

        print()
        print("-" * 80)
        print("QUESTION:", question)

        plan = service.plan(
            question
        )

        print(
            plan.model_dump_json(
                indent=2
            )
        )


if __name__ == "__main__":
    main()