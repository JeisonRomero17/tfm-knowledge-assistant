
import logging

from fastapi import APIRouter, HTTPException
from starlette.concurrency import run_in_threadpool

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/confluence",
    tags=["Confluence"],
)


@router.post("/sync")
async def sync_confluence():
    try:
        service = ConfluenceSyncService()

        result = await run_in_threadpool(
            service.sync,
            allow_deletions=False,
        )

        return result

    except Exception:
        logger.exception(
            "Error durante la sincronización de Confluence"
        )

        raise HTTPException(
            status_code=500,
            detail="No se pudo completar la sincronización de Confluence.",
        )
