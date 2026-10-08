from unittest.mock import MagicMock

from backend.app.models.planner_models import (
    QueryPlan,
    PlanStep,
)
from backend.app.services.orchestrator_service import (
    OrchestratorService,
)


def main():

    orchestrator = OrchestratorService()

    catalog = {
        "delta": {
            "project_id": "delta",
            "name": "Transformación Digital 2027",
            "confluence": {
                "detected": False,
                "page_id": None,
                "space_id": None,
            },
            "monday": {
                "detected": True,
                "board_id": "test-board",
                "state": "active",
            },
            "sql": {
                "configured": False,
                "tables": [],
            },
        },
    }

    orchestrator.project_catalog_service = MagicMock()
    orchestrator.project_catalog_service.get_catalog.return_value = catalog

    orchestrator.planner = MagicMock()
    orchestrator.plan_validator = MagicMock()

    # ---------------------------------------------------------
    # Caso 1: plan ejecutable
    # ---------------------------------------------------------

    ready_plan = QueryPlan(
        reasoning="Delta tiene Monday disponible.",
        status="ready",
        message=None,
        steps=[
            PlanStep(
                step_id="step_1",
                tool="monday_search",
                domain="delta",
                query=None,
                status="En curso",
                depends_on=[],
            )
        ],
    )

    orchestrator.planner.plan.return_value = ready_plan

    # No queremos ejecutar herramientas externas ni Synthesis.
    # Comprobamos solamente Planner + Validator.
    orchestrator.plan_validator.validate.return_value = {
        "valid": False,
        "issues": [
            {
                "step_id": "step_1",
                "domain": "delta",
                "tool": "monday_search",
                "type": "missing_capability",
                "capability": "monday",
                "message": "Rechazo simulado para finalizar la prueba.",
            }
        ],
    }

    result = orchestrator.ask(
        "¿Qué tareas del proyecto Delta están en curso?"
    )

    assert result["status"] == "missing_capability"

    orchestrator.project_catalog_service.get_catalog.assert_called_once_with()

    orchestrator.planner.plan.assert_called_once_with(
        "¿Qué tareas del proyecto Delta están en curso?",
        catalog=catalog,
    )

    orchestrator.plan_validator.validate.assert_called_once_with(
        ready_plan,
        catalog=catalog,
    )

    print("PASS: Planner y Validator comparten un único catálogo.")

    # ---------------------------------------------------------
    # Caso 2: Planner detecta missing_capability
    # ---------------------------------------------------------

    orchestrator.project_catalog_service.reset_mock()
    orchestrator.planner.reset_mock()
    orchestrator.plan_validator.reset_mock()

    missing_plan = QueryPlan(
        reasoning="Delta no tiene Confluence.",
        status="missing_capability",
        message="No hay documentación disponible para Delta.",
        steps=[],
    )

    orchestrator.planner.plan.return_value = missing_plan

    result = orchestrator.ask(
        "¿Qué documentación existe para Delta?"
    )

    assert result["status"] == "missing_capability"
    assert result["steps"] == {}
    assert result["sources"] == []

    orchestrator.project_catalog_service.get_catalog.assert_called_once_with()

    orchestrator.plan_validator.validate.assert_not_called()

    print("PASS: missing_capability mantiene el cortocircuito.")
    print("PASS")


if __name__ == "__main__":
    main()