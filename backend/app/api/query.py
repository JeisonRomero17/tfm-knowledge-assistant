import logging
import time

from fastapi import APIRouter, HTTPException, Request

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

        result = orchestrator.ask(
            payload.question.strip()
        )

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