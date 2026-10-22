import logging
import time
from uuid import uuid4
from fastapi import APIRouter, HTTPException, Request

from backend.app.services.conversation_clarification_service import InvalidClarificationReply

from backend.app.models.api_models import (
    QueryRequest,
    QueryResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api",
    tags=["Consultas"],
)


@router.post(
    "/query",
    response_model=QueryResponse,
)
def query(
    payload: QueryRequest,
    request: Request,
):
    start = time.perf_counter()

    logger.warning(
        "[API] Solicitud recibida: %s",
        payload.question,
    )

    try:
        orchestrator = request.app.state.orchestrator

        logger.warning(
            "[API] Iniciando Orchestrator..."
        )

        # Reutilizar la conversación o generar un identificador nuevo.
        conversation_id = payload.conversation_id or str(uuid4())

        # Enviar la pregunta y la conversación al orquestador.
        result = orchestrator.ask(
            payload.question.strip(),
            conversation_id=conversation_id,
            clarification_id=payload.clarification_id,
            clarification_option_id=payload.clarification_option_id,
        )

        # Incorporar el identificador a la respuesta.
        result["conversation_id"] = conversation_id

        logger.warning(
            "[API] Orchestrator terminó. Status=%s, tiempo=%.2fs",
            result.get("status"),
            time.perf_counter() - start,
        )

        response = QueryResponse.model_validate(result)

        logger.warning(
            "[API] Respuesta validada correctamente."
        )

        return response

    except InvalidClarificationReply as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception:
        logger.exception(
            "[API] Error procesando consulta."
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Ocurrió un error interno "
                "al procesar la consulta."
            ),
        )