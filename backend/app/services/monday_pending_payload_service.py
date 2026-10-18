def build_monday_pending_payload(
    original_plan: dict,
    filter_result: dict,
    context: dict,
) -> dict:
    if filter_result.get("can_execute") is not False:
        raise ValueError("La consulta no requiere aclaración.")

    unresolved = filter_result.get("unresolved_filters", [])

    if not isinstance(unresolved, list) or not unresolved:
        raise ValueError("Se requiere al menos un filtro pendiente.")

    columns = context["technical_metadata"]["columns"]
    pending_filters = []
    seen = set()

    for item in unresolved:
        if item["resolution"]["status"] != "clarification_required":
            raise ValueError(
                "La condición pendiente no admite este flujo."
            )

        matches = [
            column
            for column in columns
            if column["name"] == item["column_name"]
            and column["type"] in {"status", "dropdown"}
        ]

        if len(matches) != 1:
            raise ValueError(
                "No se identificó una columna de opciones válida."
            )

        column_id = str(matches[0]["id"])

        if column_id in seen:
            raise ValueError(
                "Hay condiciones pendientes repetidas sobre una columna."
            )

        seen.add(column_id)

        pending_filters.append({
            "filter_index": item["filter_index"],
            "column_id": column_id,
            "column_name": matches[0]["name"],
            "term": item["requested_term"],
        })

    return {
        "query_plan": {
            "original_plan": original_plan,
            "resolved_filters": filter_result["resolved_filters"],
            "unresolved_filters": pending_filters,
        },
    }