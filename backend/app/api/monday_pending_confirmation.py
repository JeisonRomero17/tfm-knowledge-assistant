from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend.app.services.monday_pending_confirmation_service import (
    confirm_pending_monday_query,
)

from fastapi import Query

from backend.app.repositories.monday_pending_queries_repository import (
    get_pending_query,
)
from backend.app.services.monday_semantic_context_service import (
    MondaySemanticContextService,
)

from backend.app.repositories.monday_pending_queries_repository import (
    get_confirmed_query,
)

router = APIRouter(
    prefix="/api/monday",
    tags=["Monday Confirmations"],
)

class ColumnSelection(BaseModel):
    column_id: str = Field(min_length=1)
    label_ids: list[str] = Field(min_length=1)

class ConfirmPendingRequest(BaseModel):
    conversation_id: str = Field(min_length=1)
    selections: list[ColumnSelection] = Field(min_length=1)

@router.post("/pending/{request_id}/confirm")
def confirm_pending_request(
    request_id: str,
    body: ConfirmPendingRequest,
):
    """
    Recibe una confirmación explícita del usuario.

    El servicio:
    - Recupera la consulta pendiente.
    - Consulta la metadata actual de Monday.
    - Valida los estados seleccionados.
    - Confirma transaccionalmente la solicitud.

    No ejecuta todavía la consulta original.
    """

    result = confirm_pending_monday_query(
        request_id=request_id,
        conversation_id=body.conversation_id,
        selections=[
            item.model_dump()
            for item in body.selections
        ],
    )

    if result["status"] == "not_found_or_unavailable":
        raise HTTPException(
            status_code=404,
            detail="La consulta pendiente no existe, expiró o ya fue confirmada.",
        )

    if result["status"] in {
        "invalid_selection",
        "invalid_pending_query",
    }:
        raise HTTPException(
            status_code=422,
            detail=result,
        )

    return result


@router.get("/pending/{request_id}")
def get_pending_request(
    request_id: str,
    conversation_id: str = Query(min_length=1),
):
    pending = get_pending_query(
        request_id=request_id,
        conversation_id=conversation_id,
    )

    if pending is None:
        raise HTTPException(
            status_code=404,
            detail="La consulta no existe, expiró o ya fue confirmada.",
        )

    query_plan = pending["proposed_selection"].get(
        "query_plan", {}
    )
    unresolved = query_plan.get("unresolved_filters", [])

    if (
        not isinstance(unresolved, list)
        or not unresolved
        or any(
            not isinstance(item, dict)
            or not isinstance(item.get("column_id"), str)
            or not item["column_id"]
            or not isinstance(item.get("term"), str)
            or not item["term"]
            for item in unresolved
        )
    ):
        raise HTTPException(
            status_code=409,
            detail="Las condiciones pendientes son inválidas.",
        )

    column_ids = [
        item["column_id"]
        for item in unresolved
    ]

    if len(column_ids) != len(set(column_ids)):
        raise HTTPException(
            status_code=409,
            detail="Hay condiciones pendientes duplicadas.",
        )

    context = MondaySemanticContextService().get_project_context(
        pending["project_domain"]
    )

    if str(context["board_id"]) != str(pending["board_id"]):
        raise HTTPException(
            status_code=409,
            detail="El tablero del proyecto cambió.",
        )

    columns = context["technical_metadata"]["columns"]
    conditions = []

    for condition in unresolved:
        matches = [
            column
            for column in columns
            if column.get("id") == condition["column_id"]
        ]

        if (
            len(matches) != 1
            or matches[0].get("type") not in {"status", "dropdown"}
        ):
            raise HTTPException(
                status_code=409,
                detail="Una columna ya no es compatible.",
            )

        column = matches[0]

        options = [
            {
                "id": str(label["id"]),
                "name": label["name"],
                "suggested": False,
            }
            for label in column.get("labels", [])
        ]

        if not options:
            raise HTTPException(
                status_code=409,
                detail="Una columna no tiene opciones disponibles.",
            )

        conditions.append({
            "requested_term": condition["term"],
            "column": {
                "id": column["id"],
                "name": column["name"],
                "type": column["type"],
            },
            "options": options,
        })

    return {
        "request_id": pending["request_id"],
        "status": "confirmation_required",
        "project": pending["project_domain"],
        "original_question": pending["original_question"],
        "conditions": conditions,
        "expires_at": pending["expires_at"],
    }

class ExecuteConfirmedRequest(BaseModel):
    conversation_id: str = Field(min_length=1)


@router.post("/pending/{request_id}/execute")
def execute_pending_request(
    request_id: str,
    body: ExecuteConfirmedRequest,
    request: Request,
):
    """
    Recupera la confirmación y reanuda el plan original,
    incluyendo las demás herramientas y la síntesis.
    """
    stored = get_confirmed_query(
        request_id=request_id,
        conversation_id=body.conversation_id,
    )

    if stored is None:
        raise HTTPException(
            status_code=404,
            detail="La consulta confirmada no existe.",
        )

    data = stored["proposed_selection"]

    confirmation = {
        "status": stored["status"],
        "request_id": stored["request_id"],
        "project": stored["project_domain"],
        "board_id": stored["board_id"],
        "original_question": stored["original_question"],
        "query_plan": data["query_plan"],
        "confirmed_selection": data["confirmed_selection"],
    }

    try:
        # Reutilizar el orquestador inicializado al arrancar.
        return request.app.state.orchestrator.resume_confirmed_query(
            confirmation=confirmation,
            conversation_id=body.conversation_id,
        )

    except ValueError as error:
        raise HTTPException(
            status_code=409,
            detail=str(error),
        ) from error