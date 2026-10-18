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
from backend.app.services.monday_confirmed_filters_service import (
    build_confirmed_monday_filters,
)


def confirm_pending_monday_query(
    request_id: str,
    conversation_id: str,
    selections: list[dict],
) -> dict:
    pending = get_pending_query(
        request_id=request_id,
        conversation_id=conversation_id,
    )

    if pending is None:
        return {"status": "not_found_or_unavailable"}

    query_plan = pending["proposed_selection"].get(
        "query_plan", {}
    )

    selection_group = {
        "status": "confirmed",
        "selections": selections,
    }

    # Comprobar que estén todas las columnas, sin duplicados.
    # Todavía no se guarda ninguna selección.
    try:
        build_confirmed_monday_filters(
            query_plan,
            selection_group,
        )
    except (ValueError, KeyError, TypeError) as error:
        return {
            "status": "invalid_selection",
            "reason": str(error),
        }

    context = MondaySemanticContextService().get_project_context(
        pending["project_domain"]
    )

    if str(context["board_id"]) != str(pending["board_id"]):
        return {
            "status": "invalid_selection",
            "reason": "board_changed",
        }

    by_column = {
        item["column_id"]: item
        for item in selections
    }

    validated = []

    # Validar cada selección contra la metadata actual.
    for condition in query_plan["unresolved_filters"]:
        column_id = condition["column_id"]

        validation = confirm_monday_selection(
            context=context,
            requested_term=condition["term"],
            column_id=column_id,
            label_ids=by_column[column_id]["label_ids"],
            user_confirmed=True,
        )

        if validation["status"] != "confirmed":
            return {
                **validation,
                "column_id": column_id,
            }

        validated.append(validation)

    confirmed_selection = {
        "status": "confirmed",
        "source": "user_confirmation",
        "selections": validated,
        "persist_as_business_rule": False,
    }

    # Una sola escritura, después de validar todas las columnas.
    confirmed = confirm_pending_query(
        request_id=request_id,
        conversation_id=conversation_id,
        confirmed_selection=confirmed_selection,
    )

    if confirmed is None:
        return {"status": "not_found_or_unavailable"}

    return {
        "status": "confirmed",
        "request_id": request_id,
        "project": pending["project_domain"],
        "board_id": str(pending["board_id"]),
        "original_question": pending["original_question"],
        "confirmed_selection": confirmed_selection,
        "query_plan": confirmed["proposed_selection"]["query_plan"],
    }