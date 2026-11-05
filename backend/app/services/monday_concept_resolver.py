
import unicodedata


def normalize_label(value: str) -> str:
    """
    Normaliza mayúsculas, acentos y espacios.
    No elimina símbolos ni emojis, para evitar
    equivalencias que no han sido confirmadas.
    """
    normalized = unicodedata.normalize(
        "NFKC", value
    )
    return " ".join(normalized.casefold().split())


# Tipos de columna que el backend sabe filtrar por etiquetas. Cualquier otro
# tipo es una capacidad no implementada, no una ambigüedad.
OPTION_COLUMN_TYPES = frozenset({"status", "dropdown"})


def resolve_requested_column(
    metadata: dict,
    column_name: str,
) -> dict:
    """
    Identifica la columna solicitada con la misma normalización en todo el
    flujo de filtros (resolutor, reglas empresariales y confirmación).

    Exige una coincidencia única; nunca elige la primera. Devuelve status:
    - option_column: única y de un tipo filtrable por etiquetas;
    - unsupported_column_type: única, pero de otro tipo;
    - column_not_found: ninguna columna con ese nombre;
    - ambiguous_column: varias columnas coinciden tras normalizar.
    """

    requested = normalize_label(column_name or "")

    matches = [
        column
        for column in metadata.get("columns", [])
        if normalize_label(column.get("name") or "") == requested
    ]

    if not matches:
        return {"status": "column_not_found", "column": None, "candidates": []}

    if len(matches) > 1:
        return {"status": "ambiguous_column", "column": None, "candidates": matches}

    column = matches[0]

    if column.get("type") not in OPTION_COLUMN_TYPES:
        return {"status": "unsupported_column_type", "column": column, "candidates": matches}

    return {"status": "option_column", "column": column, "candidates": matches}


def resolve_literal_label(
    metadata: dict,
    column_name: str,
    label_name: str,
) -> dict | None:
    """
    Busca una etiqueta literal dentro de una columna.

    No interpreta conceptos empresariales.
    No usa nombres ni IDs hardcodeados.
    """

    requested_label = normalize_label(label_name)

    # Solo una columna única y filtrable por etiquetas; nunca se elige
    # arbitrariamente entre varias coincidencias.
    requested_column = resolve_requested_column(metadata, column_name)

    if requested_column["status"] != "option_column":
        return None

    column = requested_column["column"]

    matching_labels = [
        label
        for label in column.get("labels", [])
        if normalize_label(label.get("name") or "")
        == requested_label
    ]

    if len(matching_labels) != 1:
        return None

    label = matching_labels[0]

    return {
        "resolution_type": "literal",
        "column_id": column["id"],
        "column_name": column["name"],
        "label_ids": [label["id"]],
        "label_names": [label["name"]],
    }


def resolve_business_concept(
    context: dict,
    concept_name: str,
) -> dict:
    """
    Resuelve un concepto empresarial utilizando
    únicamente las reglas registradas por TI.

    Recibe el contexto generado por
    MondaySemanticContextService.

    No deduce reglas a partir de is_done,
    nombres de etiquetas ni otras heurísticas.
    """

    semantic_status = context["semantic_status"]

    # Si las reglas guardadas son inválidas,
    # no permitimos utilizarlas.
    if semantic_status == "invalid":
        return {
            "resolution_type": "business",
            "status": "invalid_configuration",
            "concept": concept_name,
            "validation_errors": context["validation_errors"],
        }

    # El proyecto todavía no tiene configuración.
    if semantic_status == "not_configured":
        return {
            "resolution_type": "business",
            "status": "not_configured",
            "concept": concept_name,
        }

    rules = context["business_rules"] or {}
    concepts = rules.get("concepts", {})

    # Buscamos el concepto sin distinguir
    # mayúsculas, minúsculas ni espacios.
    requested_name = normalize_label(concept_name)

    matches = [
        (name, definition)
        for name, definition in concepts.items()
        if normalize_label(name) == requested_name
    ]

    # Si el concepto no está registrado,
    # no intentamos adivinar su significado.
    if not matches:
        return {
            "resolution_type": "business",
            "status": "undefined",
            "concept": concept_name,
        }

    # Evitamos elegir arbitrariamente entre
    # conceptos que se normalizan igual.
    if len(matches) > 1:
        return {
            "resolution_type": "business",
            "status": "ambiguous",
            "concept": concept_name,
        }

    registered_name, definition = matches[0]

    return {
        "resolution_type": "business",
        "status": "resolved",
        "concept": registered_name,
        "column_id": definition["column_id"],
        "label_ids": definition["label_ids"],
    }
