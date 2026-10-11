from backend.app.models.planner_models import (
    QueryPlan,
)

from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
    normalize_project_key,
)


# ============================================================
# Capacidades requeridas por herramienta
# ============================================================

TOOL_CAPABILITIES = {
    "rag_search": "confluence",
    "monday_search": "monday",
    "sql_query": "postgresql",
}


# ============================================================
# Plan Validator
# ============================================================

class PlanValidatorService:

    def __init__(
        self,
        project_catalog_service: ProjectCatalogService | None = None,
    ):

        self.project_catalog_service = (
            project_catalog_service
            if project_catalog_service is not None
            else ProjectCatalogService()
        )

    def validate(
        self,
        plan: QueryPlan,
        catalog: dict[str, dict] | None = None,
    ) -> dict:
        """
        Valida determinísticamente que los pasos propuestos
        por el Planner puedan ejecutarse según las
        capacidades disponibles en el catálogo.

        Si se recibe un catálogo, no se realizan nuevos
        descubrimientos externos durante la validación.
        """

        if catalog is None:
            catalog = self.project_catalog_service.get_catalog()

        issues = []

        for step in plan.steps:

            # Las consultas documentales generales pueden
            # ejecutarse sin un dominio de proyecto.
            if step.domain is None:

                if step.tool == "rag_search":
                    continue

                issues.append({
                    "step_id": step.step_id,
                    "domain": None,
                    "tool": step.tool,
                    "type": "missing_domain",
                    "capability": TOOL_CAPABILITIES.get(step.tool),
                    "message": (
                        f"La herramienta '{step.tool}' requiere "
                        "un dominio de proyecto válido."
                    ),
                })

                continue

            project_key = normalize_project_key(
                step.domain
            )

            project = catalog.get(
                project_key
            )

            # ------------------------------------------------
            # Proyecto desconocido
            # ------------------------------------------------

            if project is None:

                issues.append({
                    "step_id": step.step_id,
                    "domain": step.domain,
                    "tool": step.tool,
                    "type": "unknown_project",
                    "capability": None,
                    "message": (
                        f"El proyecto '{step.domain}' "
                        "no fue encontrado en el catálogo."
                    ),
                })

                continue

            # ------------------------------------------------
            # Herramienta y capacidad requerida
            # ------------------------------------------------

            capability = TOOL_CAPABILITIES.get(
                step.tool
            )

            if capability is None:

                issues.append({
                    "step_id": step.step_id,
                    "domain": step.domain,
                    "tool": step.tool,
                    "type": "unknown_tool",
                    "capability": None,
                    "message": (
                        f"La herramienta '{step.tool}' "
                        "no tiene una capacidad asociada."
                    ),
                })

                continue

            # ------------------------------------------------
            # Capacidad no disponible
            # ------------------------------------------------

            if capability == "confluence":
                has_capability = project["confluence"]["detected"]

            elif capability == "monday":
                has_capability = project["monday"]["detected"]

            elif capability == "postgresql":
                has_capability = project["sql"]["configured"]

            else:
                has_capability = False

            if not has_capability:

                issues.append({
                    "step_id": step.step_id,
                    "domain": step.domain,
                    "tool": step.tool,
                    "type": "missing_capability",
                    "capability": capability,
                    "message": (
                        f"El proyecto "
                        f"'{project['name']}' "
                        f"no tiene disponible la "
                        f"capacidad '{capability}'."
                    ),
                })

        return {
            "valid": len(issues) == 0,
            "issues": issues,
        }