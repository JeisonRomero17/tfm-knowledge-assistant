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
from backend.app.services.monday_confirmation_scope_service import (
    build_step_confirmations,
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

    envelope = {
        "project": pending["project_domain"],
        "board_id": str(pending["board_id"]),
        "original_question": pending["original_question"],
        "query_plan": pending["proposed_selection"].get(
            "query_plan", {}
        ),
    }

    try:
        steps = build_step_confirmations(
            envelope,
            selections=selections,
        )
    except (ValueError, KeyError, TypeError) as error:
        return {
            "status": "invalid_selection",
            "reason": str(error),
        }

    validated = []
    contexts = {}

    for step_id, step in steps.items():
        project = step["project"]

        # Reutilización únicamente dentro de esta confirmación.
        if project not in contexts:
            contexts[project] = (
                MondaySemanticContextService()
                .get_project_context(project)
            )

        context = contexts[project]

        if str(context["board_id"]) != step["board_id"]:
            return {
                "status": "invalid_selection",
                "reason": "board_changed",
                "step_id": step_id,
            }

        by_column = {
            item["column_id"]: item
            for item in step["confirmed_selection"]["selections"]
        }

        for condition in step["query_plan"]["unresolved_filters"]:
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
                    "step_id": step_id,
                    "column_id": column_id,
                }

            validated.append({
                **validation,
                "step_id": step_id,
            })

    confirmed_selection = {
        "status": "confirmed",
        "source": "user_confirmation",
        "selections": validated,
        "persist_as_business_rule": False,
    }

    # Una sola escritura tras validar todos los pasos.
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
        "projects": list(dict.fromkeys(
            step["project"]
            for step in steps.values()
        )),
        "board_id": str(pending["board_id"]),
        "original_question": pending["original_question"],
        "confirmed_selection": confirmed_selection,
        "query_plan": confirmed["proposed_selection"]["query_plan"],
    }