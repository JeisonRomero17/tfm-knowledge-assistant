def build_confirmed_monday_filters(
    query_plan: dict,
    confirmed_selection: dict,
) -> list[dict]:
    resolved = query_plan.get("resolved_filters", [])
    unresolved = query_plan.get("unresolved_filters", [])

    if not isinstance(unresolved, list) or not unresolved:
        raise ValueError("No hay condiciones pendientes válidas.")

    pending_ids = [
        item["column_id"]
        for item in unresolved
    ]

    if len(pending_ids) != len(set(pending_ids)):
        raise ValueError("Hay condiciones pendientes duplicadas.")

    if confirmed_selection.get("status") != "confirmed":
        raise ValueError("La selección todavía no está confirmada.")

    selections = confirmed_selection.get("selections")

    # Compatibilidad con confirmaciones anteriores de una columna.
    if selections is None and "column_id" in confirmed_selection:
        selections = [confirmed_selection]

    if not isinstance(selections, list) or not selections:
        raise ValueError("No hay selecciones confirmadas.")

    if any(
        not isinstance(item, dict)
        or not isinstance(item.get("column_id"), str)
        for item in selections
    ):
        raise ValueError(
            "La estructura de las selecciones es inválida."
        )

    selected_ids = [
        item["column_id"]
        for item in selections
    ]

    if (
        len(selected_ids) != len(set(selected_ids))
        or set(selected_ids) != set(pending_ids)
    ):
        raise ValueError(
            "Debes confirmar exactamente todas las columnas pendientes."
        )

    filters = []

    # Conservar los filtros que ya estaban resueltos.
    for item in resolved:
        resolution = item["resolution"]

        if resolution["status"] != "resolved":
            raise ValueError("Se encontró un filtro sin resolver.")

        filters.append({
            "column_id": resolution["column_id"],
            "label_ids": resolution["label_ids"],
        })

    by_column = {
        item["column_id"]: item
        for item in selections
    }

    # Incorporar todas las selecciones confirmadas.
    for column_id in pending_ids:
        filters.append({
            "column_id": column_id,
            "label_ids": by_column[column_id].get("label_ids"),
        })

    for item in filters:
        label_ids = item["label_ids"]

        if (
            not isinstance(label_ids, list)
            or not label_ids
            or any(
                not isinstance(value, str) or not value
                for value in label_ids
            )
            or len(label_ids) != len(set(label_ids))
        ):
            raise ValueError(
                "Cada columna requiere IDs de opciones válidos y únicos."
            )

    column_ids = [
        item["column_id"]
        for item in filters
    ]

    if len(column_ids) != len(set(column_ids)):
        raise ValueError(
            "Hay filtros duplicados sobre una misma columna."
        )

    return filters