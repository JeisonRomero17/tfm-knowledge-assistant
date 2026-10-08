from types import SimpleNamespace
from unittest.mock import MagicMock

from backend.app.services.orchestrator_service import (
    OrchestratorService,
)


def make_step(
    step_id,
    tool,
    domain="atlas",
    query="consulta",
    depends_on=None,
):
    return SimpleNamespace(
        step_id=step_id,
        tool=tool,
        domain=domain,
        query=query,
        status=None,
        priority=None,
        group=None,
        depends_on=depends_on or [],
    )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST MANEJO DE ERRORES ORCHESTRATOR - MOCK"
    )

    print(
        "=" * 80
    )

    orchestrator = OrchestratorService()

    # ========================================================
    # CASO 1 - Un step falla y otro independiente continúa
    # ========================================================

    print(
        "\nCASO 1 - AISLAMIENTO DE FALLOS"
    )

    step_1 = make_step(
        step_id="step_1",
        tool="monday_search",
    )

    step_2 = make_step(
        step_id="step_2",
        tool="rag_search",
    )

    orchestrator._execute_monday = MagicMock(
        side_effect=RuntimeError(
            "Fallo simulado Monday"
        )
    )

    orchestrator._execute_rag = MagicMock(
        return_value=[
            {
                "source": "confluence",
                "text": "Evidencia válida",
            }
        ]
    )

    results = {}

    for step in [
        step_1,
        step_2,
    ]:

        try:

            result = orchestrator._execute_step(
                step=step,
                dependency_context=None,
            )

            results[step.step_id] = {
                "status": "success",
                "result": result,
            }

        except Exception as error:

            results[step.step_id] = {
                "status": "failed",
                "error": str(error),
            }

    print(
        "step_1:",
        results["step_1"],
    )

    print(
        "step_2:",
        results["step_2"],
    )

    assert (
        results["step_1"]["status"]
        == "failed"
    )

    assert (
        results["step_2"]["status"]
        == "success"
    )

    # ========================================================
    # CASO 2 - Resultado vacío NO es una excepción
    # ========================================================

    print(
        "\nCASO 2 - RESULTADO VACÍO"
    )

    orchestrator._execute_rag = MagicMock(
        return_value=[]
    )

    result = orchestrator._execute_step(
        step=step_2,
        dependency_context=None,
    )

    print(
        "Resultado:",
        result,
    )

    assert result == []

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
        "\nEl Orchestrator puede distinguir "
        "conceptualmente un fallo de herramienta "
        "de un resultado vacío."
    )


if __name__ == "__main__":
    main()