
import logging

from fastapi import APIRouter, HTTPException
from starlette.concurrency import run_in_threadpool

from backend.app.connectors.monday import get_boards
from backend.app.services.monday_service import MondayService
from backend.app.services.project_catalog_service import (
    extract_monday_project_domain,
)

from pydantic import BaseModel, Field

from backend.app.repositories.monday_semantics_repository import (
    get_board_semantics,
    save_board_semantics,
)
from backend.app.services.monday_semantics_validator import (
    validate_board_semantics,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/monday",
    tags=["Monday - Metadata"],
)

class MondaySemanticsRequest(BaseModel):
    business_rules: dict = Field(
        ...,
        description="Reglas semánticas definidas por TI.",
    )

def _get_metadata(project: str | None) -> dict:
    """
    Recupera la metadata técnica de Monday bajo demanda.

    Si se indica un proyecto, consulta únicamente su tablero.
    Si no se indica, consulta todos los tableros asociados
    a proyectos mediante project-domain.
    """

    service = MondayService()

    if project is not None:
        project = project.strip()

        if not project:
            raise ValueError(
                "El parámetro project no puede estar vacío."
            )

        try:
            metadata = service.get_project_metadata(project)
        except ValueError as error:
            raise LookupError(str(error)) from error

        return {
            "count": 1,
            "projects": [metadata],
        }

    # Descubrimos los tableros dinámicamente.
    boards = get_boards()

    projects = []
    discovered_domains = set()

    for board in boards:
        domain = extract_monday_project_domain(
            board.get("description")
        )

        # Mantenemos la misma convención del catálogo.
        if not domain:
            continue

        # Evitamos resolver silenciosamente dos tableros
        # que declaren el mismo proyecto.
        if domain in discovered_domains:
            raise ValueError(
                f"Más de un tablero declara el proyecto '{domain}'."
            )

        discovered_domains.add(domain)

        # Recuperamos las columnas y etiquetas reales
        # del tablero identificado.
        metadata = service.get_board_metadata(
            str(board["id"])
        )

        metadata["project"] = domain

        projects.append(metadata)

    projects.sort(
        key=lambda item: item["project"]
    )

    return {
        "count": len(projects),
        "projects": projects,
    }


@router.get("/metadata")
async def get_monday_metadata(
    project: str | None = None,
):
    """
    Endpoint para consultar metadata técnica de Monday.

    Uso:
    GET /api/monday/metadata
    GET /api/monday/metadata?project=cobalto
    """

    try:
        # Las llamadas a Monday son síncronas.
        # Las ejecutamos fuera del event loop.
        return await run_in_threadpool(
            _get_metadata,
            project,
        )

    except LookupError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    except Exception as error:
        logger.exception(
            "Error al recuperar metadata de Monday."
        )

        raise HTTPException(
            status_code=502,
            detail="No se pudo recuperar la metadata de Monday.",
        ) from error



def _get_semantics(project: str) -> dict:
    """Consulta las reglas registradas para un proyecto."""

    metadata = MondayService().get_project_metadata(project)

    stored = get_board_semantics(metadata["board_id"])

    return {
        "project": metadata["project"],
        "board_id": metadata["board_id"],
        "board_name": metadata["board_name"],
        "semantics": stored,
        "validation_errors": (
            validate_board_semantics(
                metadata,
                stored["business_rules"],
            )
            if stored is not None
            else []
        ),
    }


@router.get("/semantics")
async def get_monday_semantics(project: str):
    """Consulta las reglas y comprueba su vigencia técnica."""

    try:
        return await run_in_threadpool(
            _get_semantics,
            project,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from error
    except Exception as error:
        logger.exception("Error consultando reglas de Monday.")
        raise HTTPException(
            status_code=502,
            detail="No se pudieron consultar las reglas.",
        ) from error


def _save_semantics(
    project: str,
    business_rules: dict,
) -> dict:
    """Valida las reglas contra Monday antes de guardarlas."""

    metadata = MondayService().get_project_metadata(project)

    errors = validate_board_semantics(
        metadata,
        business_rules,
    )

    if errors:
        return {
            "saved": False,
            "validation_errors": errors,
        }

    save_board_semantics(
        board_id=metadata["board_id"],
        project_domain=metadata["project"],
        business_rules=business_rules,
    )

    return {
        "saved": True,
        "project": metadata["project"],
        "board_id": metadata["board_id"],
        "business_rules": business_rules,
    }


@router.put("/semantics")
async def put_monday_semantics(
    project: str,
    payload: MondaySemanticsRequest,
):
    """Guarda reglas validadas contra la metadata actual."""

    try:
        result = await run_in_threadpool(
            _save_semantics,
            project,
            payload.business_rules,
        )

        if not result["saved"]:
            raise HTTPException(
                status_code=422,
                detail=result["validation_errors"],
            )

        return result

    except HTTPException:
        raise
    except ValueError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from error
    except Exception as error:
        logger.exception("Error guardando reglas de Monday.")
        raise HTTPException(
            status_code=502,
            detail="No se pudieron guardar las reglas.",
        ) from error
