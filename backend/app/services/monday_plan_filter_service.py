
from backend.app.services.monday_hybrid_resolver import (
    resolve_hybrid_concept,
)


def resolve_monday_plan_filters(
    context: dict,
    filters: list,
) -> dict:
    """
    Evalúa todos los filtros estructurados de un paso Monday.

    No ejecuta búsquedas.
    No modifica reglas empresariales.
    No descarta filtros sin resolver.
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

        if "invalid_configuration" in statuses:
            status = "invalid_configuration"
        elif "clarification_required" in statuses:
            status = "clarification_required"
        elif "confirmation_required" in statuses:
            status = "confirmation_required"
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
