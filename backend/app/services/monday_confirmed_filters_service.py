
def build_confirmed_monday_filters(
    query_plan: dict,
    confirmed_selection: dict,
) -> list[dict]:
    """
    Combina los filtros resueltos por el sistema
    con la selección confirmada por el usuario.

    No consulta Monday ni modifica PostgreSQL.
    """

    resolved = query_plan.get("resolved_filters", [])
    unresolved = query_plan.get("unresolved_filters", [])

    if len(unresolved) != 1:
        raise ValueError(
            "Se requiere exactamente un filtro pendiente."
        )

    pending_column_id = unresolved[0]["column_id"]

    if confirmed_selection.get("status") != "confirmed":
        raise ValueError(
            "La selección todavía no está confirmada."
        )

    if confirmed_selection.get("column_id") != pending_column_id:
        raise ValueError(
            "La selección no corresponde al filtro pendiente."
        )

    selected_ids = confirmed_selection.get("label_ids", [])

    if not selected_ids:
        raise ValueError(
            "La selección confirmada no contiene etiquetas."
        )

    filters = []

    # Incorporar todas las condiciones resueltas.
    for item in resolved:
        resolution = item["resolution"]

        if resolution["status"] != "resolved":
            raise ValueError(
                "Se encontró un filtro sin resolver."
            )

        filters.append({
            "column_id": resolution["column_id"],
            "label_ids": resolution["label_ids"],
        })

    # Incorporar la selección explícita del usuario.
    filters.append({
        "column_id": pending_column_id,
        "label_ids": selected_ids,
    })

    # Evitar condiciones duplicadas o contradictorias
    # sobre una misma columna.
    column_ids = [
        item["column_id"]
        for item in filters
    ]

    if len(column_ids) != len(set(column_ids)):
        raise ValueError(
            "Hay filtros duplicados sobre una misma columna."
        )

    return filters
