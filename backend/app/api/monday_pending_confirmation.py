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

from backend.app.services.monday_confirmation_scope_service import (
    get_confirmation_scopes,
)

router = APIRouter(
    prefix="/api/monday",
    tags=["Monday Confirmations"],
)


def source_error_http(error: Exception) -> HTTPException | None:
    """
    503 tipado para un fallo esperado de una fuente externa (no disponible
    o configuración inválida). Devuelve None para cualquier otro error,
    que debe propagarse. La solicitud pendiente no se modifica.
    """
    from backend.app.services.project_catalog_service import (
        classify_source_error,
        source_failure,
    )

    failure = classify_source_error(error)

    if failure is None:
        return None

    return HTTPException(
        status_code=503,
        detail=source_failure(failure),
    )

class ColumnSelection(BaseModel):
    step_id: str | None = Field(default=None, min_length=1)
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

    try:
        result = confirm_pending_monday_query(
            request_id=request_id,
            conversation_id=body.conversation_id,
            selections=[
                item.model_dump()
                for item in body.selections
            ],
        )
    except Exception as error:
        http_error = source_error_http(error)
        if http_error is None:
            raise
        raise http_error from error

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

    envelope = {
        "project": pending["project_domain"],
        "board_id": str(pending["board_id"]),
        "query_plan": pending["proposed_selection"].get(
            "query_plan", {}
        ),
    }

    try:
        scopes = get_confirmation_scopes(envelope)
    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(
            status_code=409,
            detail=str(error),
        ) from error

    contexts = {}
    conditions = []

    for scope in scopes:
        project = scope["project"]

        if project not in contexts:
            try:
                contexts[project] = (
                    MondaySemanticContextService()
                    .get_project_context(project)
                )
            except Exception as error:
                http_error = source_error_http(error)
                if http_error is None:
                    raise
                raise http_error from error

        context = contexts[project]

        if str(context["board_id"]) != scope["board_id"]:
            raise HTTPException(
                status_code=409,
                detail="El tablero del proyecto cambió.",
            )

        columns = context["technical_metadata"]["columns"]

        for condition in scope["unresolved_filters"]:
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
                "step_id": scope["step_id"],
                "project": project,
                "board_id": scope["board_id"],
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
        "projects": list(dict.fromkeys(
            scope["project"]
            for scope in scopes
        )),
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

    except Exception as error:
        # Los errores de configuración de una fuente son ValueError: se
        # clasifican antes que los conflictos del plan guardado.
        http_error = source_error_http(error)
        if http_error is not None:
            raise http_error from error
        if not isinstance(error, ValueError):
            raise
        raise HTTPException(
            status_code=409,
            detail=str(error),
        ) from error