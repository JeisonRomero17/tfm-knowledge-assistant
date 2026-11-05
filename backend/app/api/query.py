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

    conversation_id = payload.conversation_id or str(uuid4())

    try:
        orchestrator = request.app.state.orchestrator

        logger.warning(
            "[API] Iniciando Orchestrator..."
        )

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
    except Exception as exc:
        # Fallo esperado de una fuente externa que no quedó acotado a un
        # paso: respuesta controlada con su causa, no un 500 genérico.
        from backend.app.services.project_catalog_service import (
            classify_source_error, source_failure,
        )
        source_error = classify_source_error(exc)
        if source_error is not None:
            failure = source_failure(source_error)
            logger.warning("[API] Fuente no consultable: type=%s service=%s",
                           failure["type"], failure["service"])
            return QueryResponse.model_validate({
                "question": payload.question.strip(), "status": "failed",
                "answer": None, "sources": [], "evidence_sufficient": None,
                "error": {**failure, "details": [failure]},
                "conversation_id": conversation_id,
            })
        from backend.app.services.openai_error_service import classify_openai_error
        provider_error = classify_openai_error(exc)
        if provider_error is not None:
            logger.warning("[API] Fallo OpenAI: code=%s status=%s",
                           provider_error["code"], provider_error["status_code"])
            return QueryResponse.model_validate({
                "question": payload.question.strip(), "status": "failed",
                "answer": None, "sources": [], "evidence_sufficient": None,
                "error": provider_error, "conversation_id": conversation_id,
            })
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