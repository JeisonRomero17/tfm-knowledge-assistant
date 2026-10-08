from backend.app.models.planner_models import (
    PlanStep,
    QueryPlan,
)

from backend.app.services.plan_validator_service import (
    PlanValidatorService,
)


# ============================================================
# Casos de prueba
# ============================================================

TEST_CASES = [
    {
        "name": "Atlas + SQL",
        "plan": QueryPlan(
            reasoning="Test",
            status="ready",
            steps=[
                PlanStep(
                    step_id="step_1",
                    tool="sql_query",
                    domain="atlas",
                    query="Consulta de prueba",
                )
            ],
        ),
    },
    {
        "name": "Orion + Monday",
        "plan": QueryPlan(
            reasoning="Test",
            status="ready",
            steps=[
                PlanStep(
                    step_id="step_1",
                    tool="monday_search",
                    domain="orion",
                    query="Consulta de prueba",
                )
            ],
        ),
    },
    {
        "name": "Orion + PostgreSQL",
        "plan": QueryPlan(
            reasoning="Test",
            status="ready",
            steps=[
                PlanStep(
                    step_id="step_1",
                    tool="sql_query",
                    domain="orion",
                    query="Consulta de prueba",
                )
            ],
        ),
    },
    {
        "name": "Orion + Confluence",
        "plan": QueryPlan(
            reasoning="Test",
            status="ready",
            steps=[
                PlanStep(
                    step_id="step_1",
                    tool="rag_search",
                    domain="orion",
                    query="Consulta de prueba",
                )
            ],
        ),
    },
    {
        "name": "Proyecto inexistente",
        "plan": QueryPlan(
            reasoning="Test",
            status="ready",
            steps=[
                PlanStep(
                    step_id="step_1",
                    tool="monday_search",
                    domain="proyecto_inexistente",
                    query="Consulta de prueba",
                )
            ],
        ),
    },
]


# ============================================================
# Ejecución
# ============================================================

def main():

    validator = PlanValidatorService()

    for index, case in enumerate(
        TEST_CASES,
        start=1,
    ):

        print(
            "\n"
            + "=" * 80
        )

        print(
            f"CASO {index}: "
            f"{case['name']}"
        )

        result = validator.validate(
            case["plan"]
        )

        print(
            f"Válido: {result['valid']}"
        )

        print("Issues:")

        if not result["issues"]:
            print("  Ninguno")

        for issue in result["issues"]:
            print(
                f"  {issue}"
            )


if __name__ == "__main__":
    main()