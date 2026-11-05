
from backend.app.services.monday_concept_resolver import (
    resolve_literal_label,
    resolve_business_concept,
    resolve_requested_column,
)


def _non_executable_column(requested_column: dict, column_name: str, requested_term: str) -> dict | None:
    """
    Clasifica un filtro cuya columna no admite filtrado por etiquetas.

    - ambiguous_column: varias columnas coinciden tras normalizar.
    - unsupported_filter: la columna no existe o su tipo no está implementado.
    Devuelve None si la columna es única y de opciones.
    """

    status = requested_column["status"]

    if status == "option_column":
        return None

    if status == "ambiguous_column":
        return {
            "status": "ambiguous_column",
            "requested_term": requested_term,
            "column_name": column_name,
            "candidate_columns": [
                column.get("name") for column in requested_column["candidates"]
            ],
        }

    column = requested_column["column"] or {}

    return {
        "status": "unsupported_filter",
        "requested_term": requested_term,
        "column_name": column.get("name") or column_name,
        "column_type": column.get("type"),
        "reason": (
            "column_not_found" if status == "column_not_found"
            else "column_type_not_supported"
        ),
    }


def _matches_requested_column(
    metadata: dict,
    column_name: str | None,
    resolved_column_id: str,
) -> bool:
    """
    Comprueba que la columna de una regla empresarial
    coincida con la solicitada por el Planner.

    La comparación utiliza metadata real de Monday.
    """

    if not column_name:
        return True

    # Misma resolución única que el resto del flujo: nunca se compara
    # solo con la primera columna que coincide.
    requested_column = resolve_requested_column(metadata, column_name)

    if requested_column["status"] != "option_column":
        return False

    return str(requested_column["column"].get("id")) == str(resolved_column_id)

def resolve_hybrid_concept(
    context: dict,
    requested_term: str,
    column_name: str | None = None,
) -> dict:
    """
    Resuelve una expresión utilizando:

    1. Metadata técnica de Monday.
    2. Reglas empresariales registradas.

    Sin una interpretación confiable, pide aclaración al usuario; nunca
    sustituye el término por una interpretación no confirmada.
    """

    metadata = context["technical_metadata"]
    semantic_status = context["semantic_status"]

    # 0. La columna solicitada debe identificar una única columna de
    # opciones. Si no existe, no es de un tipo filtrable o hay varias
    # coincidencias, el filtro no puede ejecutarse ni aclararse con
    # etiquetas: se informa como no soportado o ambiguo.
    if column_name:
        non_executable = _non_executable_column(
            resolve_requested_column(metadata, column_name),
            column_name,
            requested_term,
        )

        if non_executable is not None:
            return non_executable

    # 1. Buscar una etiqueta literal de Monday.
    # Se requiere identificar la columna para
    # evitar coincidencias ambiguas.
    if column_name:
        literal = resolve_literal_label(
            metadata,
            column_name,
            requested_term,
        )

        if literal is not None:
            return {
                "status": "resolved",
                "source": "monday_metadata",
                "requested_term": requested_term,
                **literal,
            }

    # 2. No utilizamos reglas empresariales
    # cuya configuración sea inválida.
    if semantic_status == "invalid":
        return {
            "status": "invalid_configuration",
            "requested_term": requested_term,
            "validation_errors": context["validation_errors"],
        }

    # 3. Buscar una regla empresarial explícita.
    business = resolve_business_concept(
        context,
        requested_term,
    )

    if business["status"] == "resolved":
        
        if not _matches_requested_column(
            metadata,
            column_name,
            business["column_id"],
        ):
            return {
                "status": "clarification_required",
                "requested_term": requested_term,
                "reason": "business_concept_column_mismatch",
            }

        return {
            "status": "resolved",
            "source": "business_rules",
            "requested_term": requested_term,
            **business,
        }

    if business["status"] == "ambiguous":
        return {
            "status": "clarification_required",
            "requested_term": requested_term,
            "reason": "ambiguous_business_concept",
        }

    # 4. Sin una interpretación confiable,
    # solicitamos aclaración al usuario.
    
    available_columns = []

    # Si el Planner identificó una columna, ya se comprobó que es única y de
    # opciones: mostrar únicamente sus etiquetas.
    candidates = (
        [resolve_requested_column(metadata, column_name)["column"]]
        if column_name
        else metadata.get("columns", [])
    )

    for column in candidates:

        if (
            column.get("type") in {"status", "dropdown"}
            and column.get("labels")
        ):
            available_columns.append({
                "column_id": column["id"],
                "column_name": column["name"],
                "labels": column["labels"],
            })


    return {
        "status": "clarification_required",
        "requested_term": requested_term,
        "reason": "undefined_concept",
        "available_columns": available_columns,
        "question": (
            f"No tengo una definición confirmada para "
            f"'{requested_term}'. "
            "¿Qué valores de la columna deseas considerar?"
        ),
    }
