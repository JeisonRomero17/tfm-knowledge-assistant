
from backend.app.repositories.monday_pending_queries_repository import (
    get_pending_query,
    confirm_pending_query,
)
from backend.app.services.monday_semantic_context_service import (
    MondaySemanticContextService,
)
from backend.app.services.monday_confirmation_service import (
    confirm_monday_selection,
)


def confirm_pending_monday_query(
    request_id: str,
    conversation_id: str,
    label_ids: list[str],
) -> dict:
    """
    Confirma una selección para una consulta pendiente.

    1. Recupera la consulta original.
    2. Obtiene metadata actualizada de Monday.
    3. Comprueba el tablero y la columna.
    4. Valida las etiquetas seleccionadas.
    5. Confirma la solicitud transaccionalmente.

    No ejecuta la búsqueda ni modifica reglas de negocio.
    """

    # Recuperar la solicitud desde PostgreSQL.
    pending = get_pending_query(
        request_id=request_id,
        conversation_id=conversation_id,
    )

    if pending is None:
        return {
            "status": "not_found_or_unavailable",
        }

    stored_plan = pending["proposed_selection"]
    proposal = stored_plan.get("proposal")

    if not isinstance(proposal, dict):
        return {
            "status": "invalid_pending_query",
            "reason": "missing_proposal",
        }

    column_id = proposal.get("column_id")

    if not isinstance(column_id, str) or not column_id:
        return {
            "status": "invalid_pending_query",
            "reason": "invalid_column_id",
        }

    # Verificamos que la propuesta corresponde a una
    # condición pendiente del plan original.
    query_plan = stored_plan.get("query_plan", {})
    unresolved = query_plan.get("unresolved_filters", [])

    if not isinstance(unresolved, list):
        return {
            "status": "invalid_pending_query",
            "reason": "invalid_unresolved_filters",
        }

    matching_filters = [
        item
        for item in unresolved
        if isinstance(item, dict)
        and item.get("column_id") == column_id
    ]

    # Por ahora confirmamos una condición por solicitud.
    if len(matching_filters) != 1:
        return {
            "status": "invalid_pending_query",
            "reason": "unresolved_filter_mismatch",
        }

    requested_term = matching_filters[0].get("term")

    if not isinstance(requested_term, str) or not requested_term:
        return {
            "status": "invalid_pending_query",
            "reason": "invalid_requested_term",
        }

    # Obtener metadata actualizada de Monday.
    context = MondaySemanticContextService().get_project_context(
        pending["project_domain"]
    )

    # Impedir que la confirmación se aplique
    # a otro tablero del proyecto.
    if str(context["board_id"]) != str(pending["board_id"]):
        return {
            "status": "invalid_selection",
            "reason": "board_changed",
        }

    # Validar las etiquetas contra Monday.
    validation = confirm_monday_selection(
        context=context,
        requested_term=requested_term,
        column_id=column_id,
        label_ids=label_ids,
        user_confirmed=True,
    )

    if validation["status"] != "confirmed":
        return validation

    # Solo guardamos una selección validada.
    confirmed = confirm_pending_query(
        request_id=request_id,
        conversation_id=conversation_id,
        confirmed_selection=validation,
    )

    if confirmed is None:
        return {
            "status": "not_found_or_unavailable",
        }

    return {
        "status": "confirmed",
        "request_id": request_id,
        "project": pending["project_domain"],
        "board_id": str(pending["board_id"]),
        "original_question": pending["original_question"],
        "confirmed_selection": validation,
        "query_plan": confirmed["proposed_selection"]["query_plan"],
    }
