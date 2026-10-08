from unittest.mock import MagicMock

from backend.app.models.planner_models import (
    QueryPlan,
)

from backend.app.services.orchestrator_service import (
    OrchestratorService,
)


def main():

    orchestrator = OrchestratorService()

    # ==========================================================
    # Plan controlado: la capacidad requerida no está disponible
    # ==========================================================

    missing_plan = QueryPlan(
        reasoning=(
            "El proyecto Delta existe, pero no dispone "
            "de una fuente documental de Confluence."
        ),
        status="missing_capability",
        message=(
            "No puedo consultar documentación de arquitectura "
            "para Delta porque el proyecto no tiene Confluence "
            "disponible."
        ),
        steps=[],
    )

    # ==========================================================
    # Sustituir dependencias por mocks
    # ==========================================================

    orchestrator.planner = MagicMock()
    orchestrator.plan_validator = MagicMock()
    orchestrator.rag_service = MagicMock()
    orchestrator.monday_service = MagicMock()
    orchestrator.sql_service = MagicMock()
    orchestrator.synthesis_service = MagicMock()

    orchestrator.planner.plan.return_value = missing_plan

    # ==========================================================
    # Ejecutar
    # ==========================================================

    question = (
        "¿Qué documentación de arquitectura "
        "existe para el proyecto Delta?"
    )

    result = orchestrator.ask(question)

    # ==========================================================
    # Mostrar resultado
    # ==========================================================

    print("=" * 80)
    print("MISSING CAPABILITY SHORT-CIRCUIT TEST")
    print("=" * 80)

    print()
    print("STATUS:")
    print(result.get("status"))

    print()
    print("ANSWER:")
    print(result.get("answer"))

    print()
    print("STEPS:")
    print(result.get("steps"))

    print()
    print("SOURCES:")
    print(result.get("sources"))

    print()
    print("=" * 80)
    print("CALL COUNTS")
    print("=" * 80)

    print(
        "Planner:",
        orchestrator.planner.plan.call_count,
    )

    print(
        "Validator:",
        orchestrator.plan_validator.validate.call_count,
    )

    print(
        "RAG:",
        orchestrator.rag_service.search.call_count,
    )

    print(
        "Monday:",
        orchestrator.monday_service.search.call_count,
    )

    print(
        "SQL:",
        orchestrator.sql_service.ask.call_count,
    )

    print(
        "Synthesis:",
        orchestrator.synthesis_service.synthesize.call_count,
    )

    # ==========================================================
    # Assertions
    # ==========================================================

    assert result["status"] == "missing_capability"
    assert result["steps"] == {}
    assert result["sources"] == []
    assert result["error"] is None

    assert result["answer"] == missing_plan.message

    assert orchestrator.planner.plan.call_count == 1

    assert (
        orchestrator.plan_validator.validate.call_count
        == 0
    )

    assert (
        orchestrator.rag_service.search.call_count
        == 0
    )

    assert (
        orchestrator.monday_service.search.call_count
        == 0
    )

    assert (
        orchestrator.sql_service.ask.call_count
        == 0
    )

    assert (
        orchestrator.synthesis_service.synthesize.call_count
        == 0
    )

    print()
    print("=" * 80)
    print("RESULT")
    print("=" * 80)
    print("PASS")


if __name__ == "__main__":
    main()