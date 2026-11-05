from backend.app.services.monday_concept_resolver import (
    resolve_requested_column,
)


class MondayFilterPreparationError(ValueError):
    """
    La confirmación de filtros no puede prepararse con la metadata actual.
    Es un fallo controlado del filtro, no un fallo externo de Monday.
    """


def build_monday_pending_payload(
    original_plan: dict,
    filter_result: dict,
    context: dict,
) -> dict:
    if filter_result.get("can_execute") is not False:
        raise MondayFilterPreparationError("La consulta no requiere aclaración.")

    unresolved = filter_result.get("unresolved_filters", [])

    if not isinstance(unresolved, list) or not unresolved:
        raise MondayFilterPreparationError("Se requiere al menos un filtro pendiente.")

    metadata = context["technical_metadata"]
    pending_filters = []
    seen = set()

    for item in unresolved:
        if item["resolution"]["status"] != "clarification_required":
            raise MondayFilterPreparationError(
                "La condición pendiente no admite este flujo."
            )

        # Misma normalización y exigencia de coincidencia única que el
        # resolutor: nunca se elige la primera columna que coincide.
        requested_column = resolve_requested_column(metadata, item["column_name"])

        if requested_column["status"] != "option_column":
            raise MondayFilterPreparationError(
                "No se identificó una columna de opciones válida."
            )

        column = requested_column["column"]
        column_id = str(column["id"])

        if column_id in seen:
            raise MondayFilterPreparationError(
                "Hay condiciones pendientes repetidas sobre una columna."
            )

        seen.add(column_id)

        pending_filters.append({
            "filter_index": item["filter_index"],
            "column_id": column_id,
            "column_name": column["name"],
            "term": item["requested_term"],
        })

    return {
        "query_plan": {
            "original_plan": original_plan,
            "resolved_filters": filter_result["resolved_filters"],
            "unresolved_filters": pending_filters,
        },
    }
