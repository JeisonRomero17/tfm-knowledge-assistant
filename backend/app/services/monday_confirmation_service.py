
def confirm_monday_selection(
    context: dict,
    requested_term: str,
    column_id: str,
    label_ids: list[str],
    user_confirmed: bool,
) -> dict:
    """
    Valida una selección de etiquetas confirmada
    explícitamente por el usuario.

    No consulta elementos de Monday.
    No modifica PostgreSQL.
    No registra reglas empresariales permanentes.

    El contexto debe contener metadata técnica
    actualizada del tablero.
    """

    # Sin confirmación explícita no autorizamos
    # la ejecución de la consulta.
    if user_confirmed is not True:
        return {
            "status": "confirmation_required",
            "requested_term": requested_term,
        }

    metadata = context["technical_metadata"]

    # Buscamos la columna utilizando su ID real.
    matching_columns = [
        column
        for column in metadata.get("columns", [])
        if column.get("id") == column_id
    ]

    if len(matching_columns) != 1:
        return {
            "status": "invalid_selection",
            "reason": "column_not_found",
        }

    column = matching_columns[0]

    # Admitimos columnas de opciones compatibles,
    # independientemente de su nombre.
    if column.get("type") not in {"status", "dropdown"}:
        return {
            "status": "invalid_selection",
            "reason": "unsupported_column_type",
        }

    # No aceptamos selecciones vacías, duplicadas
    # ni identificadores de tipos incorrectos.
    if (
        not isinstance(label_ids, list)
        or not label_ids
        or any(not isinstance(item, str) for item in label_ids)
        or len(label_ids) != len(set(label_ids))
    ):
        return {
            "status": "invalid_selection",
            "reason": "invalid_label_ids",
        }

    labels_by_id = {
        str(label["id"]): label
        for label in column.get("labels", [])
    }

    # Todos los IDs deben seguir existiendo.
    invalid_ids = [
        label_id
        for label_id in label_ids
        if label_id not in labels_by_id
    ]

    if invalid_ids:
        return {
            "status": "invalid_selection",
            "reason": "labels_not_found",
            "invalid_label_ids": invalid_ids,
        }

    # La selección es válida para esta consulta.
    # No implica que TI haya aprobado una nueva
    # equivalencia empresarial permanente.
    return {
        "status": "confirmed",
        "source": "user_confirmation",
        "requested_term": requested_term,
        "project": context["project"],
        "board_id": context["board_id"],
        "column_id": column_id,
        "column_name": column["name"],
        "label_ids": label_ids,
        "label_names": [
            labels_by_id[label_id]["name"]
            for label_id in label_ids
        ],
        "persist_as_business_rule": False,
    }
