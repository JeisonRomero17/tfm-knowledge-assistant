from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.app.models.synthesis_models import (
    SynthesisSource,
)


QueryStatus = Literal[
    "success",
    "missing_capability",
    "failed",
]


class QueryRequest(BaseModel):
    """
    Solicitud enviada por el usuario al asistente corporativo.
    """

    question: str = Field(
        min_length=1,
        description=(
            "Pregunta en lenguaje natural que debe resolver "
            "el asistente."
        ),
    )


class QueryResponse(BaseModel):
    """
    Respuesta pública del endpoint principal de consulta.
    """

    question: str

    status: QueryStatus

    answer: str | None = None

    sources: list[SynthesisSource] = Field(
        default_factory=list
    )

    evidence_sufficient: bool | None = Field(
        default=None,
        description=(
            "Indica si la evidencia recuperada fue suficiente "
            "para responder. Puede ser null cuando la consulta "
            "no llegó a la etapa de síntesis."
        ),
    )

    error: dict[str, Any] | None = None