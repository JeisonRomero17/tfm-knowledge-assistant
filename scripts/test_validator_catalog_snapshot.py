from unittest.mock import MagicMock

from backend.app.models.planner_models import (
    QueryPlan,
    PlanStep,
)
from backend.app.services.plan_validator_service import (
    PlanValidatorService,
)


def main():

    catalog_service = MagicMock()

    validator = PlanValidatorService(
        project_catalog_service=catalog_service
    )

    catalog = {
        "delta": {
            "name": "Transformación Digital 2027",
            "confluence": {"detected": False},
            "monday": {"detected": True},
            "sql": {"configured": False},
        }
    }

    plan = QueryPlan(
        reasoning="Consulta de tareas de Delta.",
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

    valid_result = validator.validate(
        plan,
        catalog=catalog,
    )

    assert valid_result == {
        "valid": True,
        "issues": [],
    }

    catalog_service.get_catalog.assert_not_called()
    catalog_service.get_project.assert_not_called()
    catalog_service.has_capability.assert_not_called()

    print("PASS: Monday disponible y sin descubrimiento adicional.")

    missing_plan = QueryPlan(
        reasoning="Se requiere documentación.",
        status="ready",
        message=None,
        steps=[
            PlanStep(
                step_id="step_1",
                tool="rag_search",
                domain="delta",
                query="arquitectura",
                depends_on=[],
            )
        ],
    )

    missing_result = validator.validate(
        missing_plan,
        catalog=catalog,
    )

    assert missing_result["valid"] is False
    assert missing_result["issues"][0]["type"] == "missing_capability"

    catalog_service.get_catalog.assert_not_called()

    print("PASS: Capacidad ausente detectada correctamente.")
    print("PASS: Sin nuevas consultas al catálogo.")
    print("PASS")


if __name__ == "__main__":
    main()