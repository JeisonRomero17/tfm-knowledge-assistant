
def validate_board_semantics(
    metadata: dict,
    business_rules: dict,
) -> list[str]:
    """
    Valida reglas semánticas contra la metadata
    técnica obtenida directamente de Monday.

    Devuelve una lista de errores.
    Si está vacía, las referencias técnicas son válidas.

    No decide si las equivalencias de negocio
    son correctas: eso lo confirma el equipo de TI.
    """

    errors = []

    if not isinstance(business_rules, dict):
        return ["business_rules debe ser un objeto JSON."]

    if set(business_rules) != {"concepts"}:
        return [
            "business_rules debe contener únicamente "
            "la propiedad 'concepts'."
        ]

    concepts = business_rules["concepts"]

    if not isinstance(concepts, dict):
        return ["concepts debe ser un objeto JSON."]

    # Indexamos las columnas reales del tablero.
    columns = {
        str(column["id"]): column
        for column in metadata.get("columns", [])
        if column.get("id") is not None
    }

    for concept_name, definition in concepts.items():

        if not isinstance(concept_name, str) or not concept_name.strip():
            errors.append("Cada concepto debe tener un nombre válido.")
            continue

        if not isinstance(definition, dict):
            errors.append(
                f"El concepto '{concept_name}' debe ser un objeto."
            )
            continue

        if set(definition) != {"column_id", "label_ids"}:
            errors.append(
                f"El concepto '{concept_name}' debe contener "
                "column_id y label_ids."
            )
            continue

        column_id = definition["column_id"]
        label_ids = definition["label_ids"]

        if not isinstance(column_id, str) or column_id not in columns:
            errors.append(
                f"Concepto '{concept_name}': "
                f"columna inexistente: {column_id}"
            )
            continue

        column = columns[column_id]

        if column.get("type") not in {"status", "dropdown"}:
            errors.append(
                f"Concepto '{concept_name}': "
                f"la columna '{column_id}' no es de un "
                "tipo de opciones compatible."
            )
            continue

        if (
            not isinstance(label_ids, list)
            or not label_ids
            or any(not isinstance(value, str) for value in label_ids)
        ):
            errors.append(
                f"Concepto '{concept_name}': "
                "label_ids debe ser una lista no vacía de strings."
            )
            continue

        if len(label_ids) != len(set(label_ids)):
            errors.append(
                f"Concepto '{concept_name}': "
                "hay etiquetas duplicadas."
            )

        valid_labels = {
            str(label["id"])
            for label in column.get("labels", [])
        }

        for label_id in label_ids:
            if label_id not in valid_labels:
                errors.append(
                    f"Concepto '{concept_name}': "
                    f"la etiqueta '{label_id}' no existe "
                    f"en la columna '{column_id}'."
                )

    return errors
