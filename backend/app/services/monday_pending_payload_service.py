
def build_monday_pending_payload(
    original_plan: dict,
    filter_result: dict,
    context: dict,
) -> dict:
    """
    Prepara una consulta pendiente para PostgreSQL.

    Conserva el plan original y los filtros resueltos.
    No selecciona etiquetas automáticamente.
    No escribe en la base de datos.
    """

    if filter_result.get("can_execute") is not False:
        raise ValueError("La consulta no requiere aclaración.")

    unresolved = filter_result.get("unresolved_filters", [])

    # El mecanismo actual admite una condición
    # pendiente por solicitud.
    if len(unresolved) != 1:
        raise ValueError(
            "Se requiere exactamente un filtro pendiente."
        )

    pending_filter = unresolved[0]
    resolution = pending_filter["resolution"]

    if resolution["status"] != "clarification_required":
        raise ValueError(
            "Este adaptador requiere una aclaración."
        )

    column_name = pending_filter["column_name"]
    requested_term = pending_filter["requested_term"]

    # La columna debe existir en la metadata real.
    columns = context["technical_metadata"]["columns"]

    matching_columns = [
        column
        for column in columns
        if column["name"] == column_name
        and column["type"] == "status"
    ]

    if len(matching_columns) != 1:
        raise ValueError(
            "No se identificó una columna status válida."
        )

    column_id = str(matching_columns[0]["id"])

    return {
        "proposal": {
            "column_id": column_id,

            # No hay sugerencia aprobada.
            # React mostrará todas las opciones sin marcar.
            "label_ids": [],
        },
        "query_plan": {
            # Conservamos todos los pasos del Planner.
            "original_plan": original_plan,

            # Conservamos los filtros ya resueltos.
            "resolved_filters": filter_result[
                "resolved_filters"
            ],

            # Formato esperado por los endpoints.
            "unresolved_filters": [
                {
                    "filter_index": pending_filter[
                        "filter_index"
                    ],
                    "column_id": column_id,
                    "column_name": column_name,
                    "term": requested_term,
                }
            ],
        },
    }
