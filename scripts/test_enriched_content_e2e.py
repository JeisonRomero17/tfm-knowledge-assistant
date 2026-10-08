import json

from backend.app.services.orchestrator_service import (
    OrchestratorService,
)


def main():

    question = (
        "Según el diagrama de arquitectura de la diapositiva 2 "
        "del archivo prueba_presentacion.pptx relacionado con Atlas, "
        "¿cómo se conecta MongoDB con la VPC?"
    )

    service = OrchestratorService()

    result = service.ask(question)

    print("=" * 80)
    print("ENRICHED CONTENT E2E")
    print("=" * 80)

    print()
    print("QUESTION:")
    print(question)

    print()
    print("STATUS:")
    print(result.get("status"))

    print()
    print("PLAN:")
    print(
        json.dumps(
            result.get("plan"),
            indent=2,
            ensure_ascii=False,
            default=str,
        )
    )

    print()
    print("STEPS:")
    print(
        json.dumps(
            result.get("steps"),
            indent=2,
            ensure_ascii=False,
            default=str,
        )
    )

    print()
    print("ANSWER:")
    print(result.get("answer"))

    print()
    print("SOURCES:")
    print(
        json.dumps(
            result.get("sources"),
            indent=2,
            ensure_ascii=False,
            default=str,
        )
    )


if __name__ == "__main__":
    main()