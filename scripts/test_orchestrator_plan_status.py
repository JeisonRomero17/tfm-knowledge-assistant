from backend.app.services.orchestrator_service import (
    OrchestratorService,
)


def run_case(
    orchestrator,
    name,
    question,
):

    print()
    print("=" * 80)
    print(name)
    print("=" * 80)

    print("QUESTION:")
    print(question)

    result = orchestrator.ask(question)

    print()
    print("STATUS:")
    print(result.get("status"))

    print()
    print("PLAN:")
    print(result.get("plan"))

    print()
    print("STEPS:")
    print(result.get("steps"))

    print()
    print("ANSWER:")
    print(result.get("answer"))

    print()
    print("SOURCES:")
    print(result.get("sources"))

    return result


def main():

    orchestrator = OrchestratorService()

    result_ready = run_case(
        orchestrator,
        "CASE 1 - READY",
        (
            "¿Qué tareas del proyecto Delta "
            "están en curso?"
        ),
    )

    result_missing = run_case(
        orchestrator,
        "CASE 2 - MISSING CAPABILITY",
        (
            "¿Qué documentación de arquitectura "
            "existe para el proyecto Delta?"
        ),
    )

    print()
    print("=" * 80)
    print("VALIDATION")
    print("=" * 80)

    print(
        "READY status:",
        result_ready.get("status"),
    )

    print(
        "MISSING status:",
        result_missing.get("status"),
    )

    print(
        "MISSING steps empty:",
        result_missing.get("steps") == {},
    )

    print(
        "MISSING sources empty:",
        result_missing.get("sources") == [],
    )


if __name__ == "__main__":
    main()