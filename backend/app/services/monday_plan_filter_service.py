
from backend.app.services.monday_hybrid_resolver import (
    resolve_hybrid_concept,
)


# Estados que impiden ejecutar el paso y que una aclaración de etiquetas no
# puede resolver. Orden de precedencia al agregar varios filtros.
NON_EXECUTABLE_STATUSES = (
    "invalid_configuration",
    "unsupported_filter",
    "ambiguous_column",
)


class MondayFilterNotExecutable(ValueError):
    """
    Filtro de Monday que no puede ejecutarse por una causa del propio filtro:
    columna inexistente, de un tipo no implementado o ambigua, o reglas
    empresariales inválidas. No representa fallos externos de Monday.
    """

    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


def describe_unresolved_filters(unresolved_filters: list) -> str:
    """Mensaje público con el filtro afectado y su causa, sin datos internos."""

    parts = []

    for item in unresolved_filters:
        resolution = item["resolution"]
        status = resolution["status"]
        column = resolution.get("column_name") or item.get("column_name")

        if status == "ambiguous_column":
            candidates = ", ".join(
                f"'{name}'" for name in resolution.get("candidate_columns", [])
            )
            parts.append(
                f"La columna '{item.get('column_name')}' coincide con varias "
                f"columnas del tablero ({candidates}); no se elige ninguna "
                "automáticamente."
            )
        elif status == "unsupported_filter" and resolution.get("reason") == "column_not_found":
            parts.append(f"El tablero no tiene una columna '{column}'.")
        elif status == "unsupported_filter":
            parts.append(
                f"El filtro sobre la columna '{column}' (tipo "
                f"{resolution.get('column_type')}) no está soportado: solo se "
                "pueden filtrar columnas de estado o desplegable."
            )
        elif status == "invalid_configuration":
            parts.append(
                "Las reglas registradas para este tablero no son válidas "
                "con su configuración actual."
            )

    return " ".join(parts) or "Hay filtros de Monday que no pueden ejecutarse."


def resolve_monday_plan_filters(
    context: dict,
    filters: list,
) -> dict:
    """
    Evalúa todos los filtros estructurados de un paso Monday.

    No ejecuta búsquedas.
    No modifica reglas empresariales.
    No descarta filtros sin resolver: los resueltos se conservan aunque el
    paso no pueda ejecutarse.
    """

    resolved_filters = []
    unresolved_filters = []

    for index, filter_item in enumerate(filters):

        # Compatible con los modelos Pydantic del Planner.
        column_name = filter_item.column_name
        requested_term = filter_item.requested_term

        resolution = resolve_hybrid_concept(
            context=context,
            requested_term=requested_term,
            column_name=column_name,
        )

        filter_result = {
            "filter_index": index,
            "column_name": column_name,
            "requested_term": requested_term,
            "resolution": resolution,
        }

        if resolution["status"] == "resolved":
            resolved_filters.append(filter_result)
        else:
            unresolved_filters.append(filter_result)

    # Ninguna consulta puede ejecutarse parcialmente.
    if unresolved_filters:

        statuses = {
            item["resolution"]["status"]
            for item in unresolved_filters
        }

        # Un filtro no ejecutable prevalece sobre una aclaración: pedir al
        # usuario que elija etiquetas no permitiría ejecutar el paso.
        status = next(
            (candidate for candidate in NON_EXECUTABLE_STATUSES if candidate in statuses),
            None,
        )

        if status is None:
            if "clarification_required" in statuses:
                status = "clarification_required"
            else:
                status = "unresolved"

        return {
            "status": status,
            "can_execute": False,
            "resolved_filters": resolved_filters,
            "unresolved_filters": unresolved_filters,
        }

    return {
        "status": "resolved",
        "can_execute": True,
        "resolved_filters": resolved_filters,
        "unresolved_filters": [],
    }
