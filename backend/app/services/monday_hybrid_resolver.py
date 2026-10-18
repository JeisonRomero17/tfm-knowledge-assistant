
from backend.app.services.monday_concept_resolver import (
    normalize_label,
    resolve_literal_label,
    resolve_business_concept,
)


def _get_labels(metadata: dict, column_id: str, label_ids: list[str]) -> list[dict]:
    """
    Recupera los nombres actuales de las etiquetas
    usando sus IDs técnicos.
    """

    for column in metadata.get("columns", []):
        if column.get("id") != column_id:
            continue

        labels_by_id = {
            str(label["id"]): label
            for label in column.get("labels", [])
        }

        return [
            {
                "id": label_id,
                "name": labels_by_id[label_id]["name"],
            }
            for label_id in label_ids
            if label_id in labels_by_id
        ]

    return []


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

    for column in metadata.get("columns", []):
        if (
            normalize_label(column.get("name", ""))
            == normalize_label(column_name)
        ):
            return (
                str(column.get("id"))
                == str(resolved_column_id)
            )

    return False

def resolve_hybrid_concept(
    context: dict,
    requested_term: str,
    column_name: str | None = None,
    proposed_concept: str | None = None,
) -> dict:
    """
    Resuelve una expresión utilizando:

    1. Metadata técnica de Monday.
    2. Reglas empresariales registradas.
    3. Propuestas semánticas del LLM.

    Una propuesta del LLM nunca se considera
    confirmada automáticamente.
    """

    metadata = context["technical_metadata"]
    semantic_status = context["semantic_status"]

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

    # 4. El LLM puede proponer utilizar otro
    # concepto empresarial ya registrado.
    #
    # IMPORTANTE:
    # proposed_concept es una propuesta, no una
    # autorización para ejecutar la consulta.
    if proposed_concept:
        candidate = resolve_business_concept(
            context,
            proposed_concept,
        )

        if candidate["status"] == "resolved":
            
            if not _matches_requested_column(
                metadata,
                column_name,
                candidate["column_id"],
            ):
                return {
                    "status": "clarification_required",
                    "requested_term": requested_term,
                    "reason": "proposed_concept_column_mismatch",
                }

            labels = _get_labels(
                metadata,
                candidate["column_id"],
                candidate["label_ids"],
            )

            # Defensa adicional: no proponemos
            # etiquetas que ya no existan.
            if len(labels) != len(candidate["label_ids"]):
                return {
                    "status": "invalid_configuration",
                    "requested_term": requested_term,
                    "validation_errors": [
                        "La propuesta contiene etiquetas inexistentes."
                    ],
                }

            return {
                "status": "confirmation_required",
                "source": "llm_proposal",
                "requested_term": requested_term,
                "proposed_concept": candidate["concept"],
                "column_id": candidate["column_id"],
                "label_ids": candidate["label_ids"],
                "labels": labels,
                "question": (
                    f"Para interpretar '{requested_term}', "
                    f"¿quieres utilizar los valores "
                    f"{', '.join(label['name'] for label in labels)}?"
                ),
            }

    # 5. Sin una interpretación confiable,
    # solicitamos aclaración al usuario.
    
    available_columns = []

    for column in metadata.get("columns", []):

        # Si el Planner identificó una columna,
        # mostrar únicamente sus etiquetas.
        if column_name:
            if (
                normalize_label(column.get("name", ""))
                != normalize_label(column_name)
            ):
                continue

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
