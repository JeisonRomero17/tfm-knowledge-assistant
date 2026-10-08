from types import SimpleNamespace
from unittest.mock import MagicMock

from backend.app.connectors.monday import (
    MondayExternalError,
)

from backend.app.services.orchestrator_service import (
    OrchestratorService,
)


def make_orchestrator():

    # Evitamos __init__ para no cargar
    # BAAI/bge-m3 durante este test.
    orchestrator = (
        OrchestratorService.__new__(
            OrchestratorService
        )
    )

    return orchestrator


def make_step(
    tool="monday_search",
):

    return SimpleNamespace(
        step_id="step_1",
        tool=tool,
        domain="atlas",
        query="consulta",
        status=None,
        priority=None,
        group=None,
        depends_on=[],
    )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST ERRORES CONTROLADOS ORCHESTRATOR - MOCK"
    )

    print(
        "=" * 80
    )

    orchestrator = make_orchestrator()

    step = make_step()

    # ========================================================
    # CASO 1 - Timeout Monday
    # ========================================================

    orchestrator._execute_step = MagicMock(
        side_effect=MondayExternalError(
            message=(
                "Timeout al comunicarse con Monday."
            ),
            retryable=True,
            error_type="timeout",
        )
    )

    result = (
        orchestrator._execute_step_safely(
            step=step,
            dependency_context=None,
        )
    )

    assert result["status"] == "failed"
    assert result["result"] is None
    assert (
        result["error"]["type"]
        == "timeout"
    )
    assert (
        result["error"]["service"]
        == "monday"
    )
    assert (
        result["error"]["retryable"]
        is True
    )

    print(
        "\nCASO 1 - TIMEOUT"
    )

    print(result)

    # ========================================================
    # CASO 2 - Error externo 503 Monday
    # ========================================================

    orchestrator._execute_step = MagicMock(
        side_effect=MondayExternalError(
            message=(
                "Error HTTP de Monday (503)."
            ),
            retryable=True,
            status_code=503,
            error_type="http_error",
        )
    )

    result = (
        orchestrator._execute_step_safely(
            step=step,
            dependency_context=None,
        )
    )

    assert result["status"] == "failed"
    assert (
        result["error"]["type"]
        == "external_service_error"
    )
    assert (
        result["error"]["status_code"]
        == 503
    )

    print(
        "\nCASO 2 - EXTERNAL SERVICE ERROR"
    )

    print(result)

    # ========================================================
    # CASO 3 - Error interno
    # ========================================================

    orchestrator._execute_step = MagicMock(
        side_effect=RuntimeError(
            "Error interno simulado."
        )
    )

    result = (
        orchestrator._execute_step_safely(
            step=step,
            dependency_context=None,
        )
    )

    assert result["status"] == "failed"
    assert (
        result["error"]["type"]
        == "tool_execution_error"
    )
    assert (
        result["error"]["retryable"]
        is False
    )

    print(
        "\nCASO 3 - TOOL EXECUTION ERROR"
    )

    print(result)

    # ========================================================
    # CASO 4 - Resultado vacío correcto
    # ========================================================

    orchestrator._execute_step = MagicMock(
        return_value=[]
    )

    result = (
        orchestrator._execute_step_safely(
            step=step,
            dependency_context=None,
        )
    )

    assert result["status"] == "success"
    assert result["result"] == []
    assert result["error"] is None

    print(
        "\nCASO 4 - RESULTADO VACÍO"
    )

    print(result)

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
        "\nEl Orchestrator clasifica los fallos "
        "sin confundirlos con ausencia de evidencia."
    )


if __name__ == "__main__":
    main()