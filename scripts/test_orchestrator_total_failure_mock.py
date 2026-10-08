from types import SimpleNamespace
from unittest.mock import MagicMock

from backend.app.connectors.monday import (
    MondayExternalError,
)

from backend.app.services.orchestrator_service import (
    OrchestratorService,
)


def make_step(
    step_id,
    tool,
):

    return SimpleNamespace(
        step_id=step_id,
        tool=tool,
        domain="atlas",
        query=f"Consulta {step_id}",
        status=None,
        priority=None,
        group=None,
        depends_on=[],
    )


def make_plan(steps):

    return SimpleNamespace(
        steps=steps,
        model_dump=lambda: {
            "steps": [
                {
                    "step_id": step.step_id,
                    "tool": step.tool,
                    "domain": step.domain,
                    "query": step.query,
                    "depends_on": step.depends_on,
                }
                for step in steps
            ]
        },
    )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST FALLO TOTAL ORCHESTRATOR - MOCK"
    )

    print(
        "=" * 80
    )

    orchestrator = (
        OrchestratorService.__new__(
            OrchestratorService
        )
    )

    monday_step = make_step(
        "step_1",
        "monday_search",
    )

    rag_step = make_step(
        "step_2",
        "rag_search",
    )

    plan = make_plan(
        [
            monday_step,
            rag_step,
        ]
    )

    orchestrator.planner = MagicMock()

    orchestrator.planner.plan.return_value = (
        plan
    )

    orchestrator.plan_validator = MagicMock()

    orchestrator.plan_validator.validate.return_value = {
        "valid": True,
        "issues": [],
    }

    # ========================================================
    # Monday falla por servicio externo
    # ========================================================

    orchestrator._execute_monday = MagicMock(
        side_effect=MondayExternalError(
            message=(
                "Error HTTP de Monday (503)."
            ),
            retryable=True,
            status_code=503,
            error_type="http_error",
        )
    )

    # ========================================================
    # RAG falla internamente
    # ========================================================

    orchestrator._execute_rag = MagicMock(
        side_effect=RuntimeError(
            "Error interno RAG simulado."
        )
    )

    # Synthesis NO debe ejecutarse.
    orchestrator.synthesis_service = (
        MagicMock()
    )

    # ========================================================
    # EJECUCIÓN
    # ========================================================

    response = orchestrator.ask(
        "Consulta que requiere Monday y Confluence"
    )

    # ========================================================
    # VALIDACIONES
    # ========================================================

    assert (
        response["status"]
        == "failed"
    )

    assert response["answer"] is None

    assert response["sources"] == []

    assert (
        response["error"]["type"]
        == "external_service_error"
    )

    assert (
        response["steps"]["step_1"][
            "error"
        ]["type"]
        == "external_service_error"
    )

    assert (
        response["steps"]["step_2"][
            "error"
        ]["type"]
        == "tool_execution_error"
    )

    assert (
        orchestrator
        .synthesis_service
        .synthesize
        .call_count
        == 0
    )

    print(
        "\nSTEP 1 - MONDAY"
    )

    print(
        response["steps"]["step_1"]
    )

    print(
        "\nSTEP 2 - RAG"
    )

    print(
        response["steps"]["step_2"]
    )

    print(
        "\nESTADO GLOBAL:"
    )

    print(
        response["status"]
    )

    print(
        "\nERROR GLOBAL:"
    )

    print(
        response["error"]
    )

    print(
        "\nSYNTHESIS EJECUTADO:"
    )

    print(
        orchestrator
        .synthesis_service
        .synthesize
        .call_count
    )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "RESULTADO: OK"
    )

    print(
        "=" * 80
    )

    print(
        "\nCuando todas las herramientas fallan, "
        "el Orchestrator devuelve un error controlado "
        "y no intenta generar una respuesta."
    )


if __name__ == "__main__":
    main()