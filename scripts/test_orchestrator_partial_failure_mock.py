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
    depends_on=None,
):

    return SimpleNamespace(
        step_id=step_id,
        tool=tool,
        domain="atlas",
        query=f"Consulta {step_id}",
        status=None,
        priority=None,
        group=None,
        depends_on=depends_on or [],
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
                    "depends_on":
                        step.depends_on,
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
        "TEST FALLO PARCIAL ORCHESTRATOR - MOCK"
    )

    print(
        "=" * 80
    )

    # Evitamos __init__ para no cargar
    # modelos reales.
    orchestrator = (
        OrchestratorService.__new__(
            OrchestratorService
        )
    )

    # ========================================================
    # PLAN
    # ========================================================

    monday_step = make_step(
        "step_1",
        "monday_search",
    )

    rag_step = make_step(
        "step_2",
        "rag_search",
    )

    sql_step = make_step(
        "step_3",
        "sql_query",
        depends_on=[
            "step_1",
            "step_2",
        ],
    )

    plan = make_plan(
        [
            monday_step,
            rag_step,
            sql_step,
        ]
    )

    # ========================================================
    # MOCKS DE SERVICIOS
    # ========================================================

    orchestrator.planner = MagicMock()

    orchestrator.planner.plan.return_value = (
        plan
    )

    orchestrator.plan_validator = MagicMock()

    orchestrator.plan_validator.validate.return_value = {
        "valid": True,
        "issues": [],
    }

    # Monday falla.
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

    # RAG funciona.
    orchestrator._execute_rag = MagicMock(
        return_value=[
            {
                "source": "confluence",
                "text":
                    "Regla documental válida.",
            }
        ]
    )

    # SQL también funciona.
    orchestrator._execute_sql = MagicMock(
        return_value={
            "rows": [
                {
                    "invoice_id": "F001",
                    "status": "PENDING",
                }
            ]
        }
    )

    # ========================================================
    # SYNTHESIS
    # ========================================================

    synthesis = SimpleNamespace(
        answer=(
            "Respuesta generada con las "
            "fuentes disponibles."
        ),
        sources=[
            SimpleNamespace(
                model_dump=lambda: {
                    "type": "confluence",
                    "reference":
                        "Regla documental válida",
                }
            )
        ],
    )

    orchestrator.synthesis_service = (
        MagicMock()
    )

    orchestrator.synthesis_service.synthesize.return_value = (
        synthesis
    )

    # ========================================================
    # EJECUCIÓN
    # ========================================================

    response = orchestrator.ask(
        "Consulta multifuente de Atlas"
    )

    steps = response["steps"]

    # ========================================================
    # VALIDACIONES
    # ========================================================

    assert (
        steps["step_1"]["status"]
        == "failed"
    )

    assert (
        steps["step_1"]["error"]["type"]
        == "external_service_error"
    )

    assert (
        steps["step_1"]["error"]["service"]
        == "monday"
    )

    assert (
        steps["step_2"]["status"]
        == "success"
    )

    assert (
        steps["step_3"]["status"]
        == "success"
    )

    # SQL debe haberse ejecutado aunque
    # Monday haya fallado.
    assert (
        orchestrator._execute_sql.call_count
        == 1
    )

    # ========================================================
    # Revisar contexto recibido por SQL
    # ========================================================

    dependency_context = (
        orchestrator
        ._execute_sql
        .call_args
        .kwargs[
            "dependency_context"
        ]
    )

    assert (
        '"status": "failed"'
        in dependency_context
    )

    assert (
        '"external_service_error"'
        in dependency_context
    )

    assert (
        '"status": "success"'
        in dependency_context
    )

    # ========================================================
    # SYNTHESIS debe ejecutarse
    # ========================================================

    assert (
        orchestrator
        .synthesis_service
        .synthesize
        .call_count
        == 1
    )

    print(
        "\nSTEP 1 - MONDAY"
    )

    print(
        steps["step_1"]
    )

    print(
        "\nSTEP 2 - RAG"
    )

    print(
        steps["step_2"]
    )

    print(
        "\nSTEP 3 - SQL"
    )

    print(
        steps["step_3"]
    )

    print(
        "\nCONTEXTO DE DEPENDENCIAS "
        "RECIBIDO POR SQL:"
    )

    print(
        dependency_context
    )

    print(
        "\nRESPUESTA:"
    )

    print(
        response["answer"]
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
        "\nEl fallo de Monday no elimina "
        "la evidencia disponible en otras fuentes "
        "ni interrumpe la consulta completa."
    )


if __name__ == "__main__":
    main()