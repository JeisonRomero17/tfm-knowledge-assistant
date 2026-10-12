
from fastapi import APIRouter, HTTPException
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

from backend.app.services.monday_confirmed_execution_service import (
    execute_confirmed_monday_query,
)

router = APIRouter(
    prefix="/api/monday",
    tags=["Monday Confirmations"],
)


class ConfirmPendingRequest(BaseModel):
    conversation_id: str = Field(min_length=1)
    label_ids: list[str] = Field(min_length=1)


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
        label_ids=body.label_ids,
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
    """
    Devuelve las opciones de confirmación para React.

    No modifica PostgreSQL.
    No ejecuta consultas de Monday.
    """

    pending = get_pending_query(
        request_id=request_id,
        conversation_id=conversation_id,
    )

    if pending is None:
        raise HTTPException(
            status_code=404,
            detail="La consulta no existe, expiró o ya fue confirmada.",
        )

    stored = pending["proposed_selection"]
    proposal = stored.get("proposal", {})
    query_plan = stored.get("query_plan", {})

    column_id = proposal.get("column_id")
    proposed_ids = proposal.get("label_ids")

    unresolved = query_plan.get("unresolved_filters", [])

    if (
        not isinstance(column_id, str)
        or not isinstance(proposed_ids, list)
        or not isinstance(unresolved, list)
        or not all(isinstance(x, str) for x in proposed_ids)
    ):
        raise HTTPException(
            status_code=409,
            detail="La propuesta almacenada tiene un formato inválido.",
        )

    matching = [
        item for item in unresolved
        if isinstance(item, dict)
        and item.get("column_id") == column_id
        and isinstance(item.get("term"), str)
        and item["term"]
    ]

    if len(matching) != 1:
        raise HTTPException(
            status_code=409,
            detail="La condición pendiente no es válida.",
        )

    # Recuperar metadata actualizada, sin depender
    # de nombres específicos de columnas.
    context = MondaySemanticContextService().get_project_context(
        pending["project_domain"]
    )

    if str(context["board_id"]) != str(pending["board_id"]):
        raise HTTPException(
            status_code=409,
            detail="El tablero del proyecto cambió.",
        )

    columns = context["technical_metadata"]["columns"]

    column = next(
        (c for c in columns if c["id"] == column_id),
        None,
    )

    if column is None or column.get("type") != "status":
        raise HTTPException(
            status_code=409,
            detail="La columna ya no existe o no es de tipo status.",
        )

    available_ids = {
        str(label["id"]) for label in column.get("labels", [])
    }

    if not set(proposed_ids).issubset(available_ids):
        raise HTTPException(
            status_code=409,
            detail="Algunas etiquetas propuestas ya no existen.",
        )

    # React podrá mostrar todas las opciones
    # y marcar inicialmente las propuestas.
    options = [
        {
            "id": str(label["id"]),
            "name": label["name"],
            "suggested": str(label["id"]) in proposed_ids,
        }
        for label in column.get("labels", [])
    ]

    return {
        "request_id": pending["request_id"],
        "status": "confirmation_required",
        "project": pending["project_domain"],
        "original_question": pending["original_question"],
        "requested_term": matching[0]["term"],
        "column": {
            "id": column["id"],
            "name": column["name"],
            "type": column["type"],
        },
        "options": options,
        "expires_at": pending["expires_at"],
    }


class ExecuteConfirmedRequest(BaseModel):
    conversation_id: str = Field(min_length=1)


@router.post("/pending/{request_id}/execute")
def execute_pending_request(
    request_id: str,
    body: ExecuteConfirmedRequest,
):
    """
    Ejecuta una consulta previamente confirmada.

    Recupera el plan desde PostgreSQL.
    No vuelve a confirmar etiquetas.
    No modifica reglas empresariales.
    """

    # Recuperar exclusivamente solicitudes confirmadas.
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

    # Reconstruir el contrato del servicio de ejecución.
    confirmation = {
        "status": stored["status"],
        "request_id": stored["request_id"],
        "project": stored["project_domain"],
        "board_id": stored["board_id"],
        "original_question": stored["original_question"],
        "query_plan": data["query_plan"],
        "confirmed_selection": data["confirmed_selection"],
    }

    # Ejecutar la búsqueda real en Monday.
    try:
        result = execute_confirmed_monday_query(
            confirmation
        )
    except ValueError as error:
        raise HTTPException(
            status_code=409,
            detail=str(error),
        ) from error

    return result
