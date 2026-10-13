
from backend.app.services.monday_service import MondayService
from backend.app.services.monday_semantics_validator import (
    validate_board_semantics,
)
from backend.app.repositories.monday_semantics_repository import (
    get_board_semantics,
)


class MondaySemanticContextService:
    """
    Combina la metadata técnica actual de Monday
    con las reglas de negocio registradas en PostgreSQL.

    Las reglas inválidas nunca se entregan como
    reglas utilizables por el planner.
    """

    def __init__(self):
        self.monday_service = MondayService()

    def get_project_context(
        self,
        project: str,
        technical_metadata: dict | None = None,
    ) -> dict:
        # 1. Consultamos la metadata técnica directamente
        # desde Monday. No usamos columnas hardcodeadas.
        # Reutilizar la metadata obtenida durante esta solicitud.
        # Si no se proporciona, consultar Monday como antes.
        if technical_metadata is None:
            metadata = self.monday_service.get_project_metadata(project)
        else:
            metadata = {
                **technical_metadata,
                "project": project,
            }

        board_id = metadata["board_id"]

        # 2. Recuperamos las reglas empresariales
        # previamente registradas por TI.
        stored = get_board_semantics(board_id)

        # 3. Si no hay configuración, la metadata técnica
        # sigue disponible para consultas literales.
        if stored is None:
            return {
                "project": metadata["project"],
                "board_id": board_id,
                "technical_metadata": metadata,
                "semantic_status": "not_configured",
                "business_rules": None,
                "validation_errors": [],
            }

        # 4. Validamos las reglas contra la metadata
        # ACTUAL del tablero de Monday.
        errors = validate_board_semantics(
            metadata,
            stored["business_rules"],
        )

        # 5. Si hay referencias inválidas, no exponemos
        # las reglas al consumidor del contexto.
        if errors:
            return {
                "project": metadata["project"],
                "board_id": board_id,
                "technical_metadata": metadata,
                "semantic_status": "invalid",
                "business_rules": None,
                "validation_errors": errors,
            }

        # 6. Solo las reglas válidas quedan disponibles.
        return {
            "project": metadata["project"],
            "board_id": board_id,
            "technical_metadata": metadata,
            "semantic_status": "valid",
            "business_rules": stored["business_rules"],
            "validation_errors": [],
        }
