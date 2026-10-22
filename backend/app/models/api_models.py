from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.app.models.synthesis_models import (
    SynthesisSource,
)


QueryStatus = Literal[
    "success",
    "missing_capability",
    "failed",
    "confirmation_required",
    "clarification_required",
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

    clarification_id: str | None = Field(default=None, min_length=1)
    clarification_option_id: str | None = Field(default=None, min_length=1)

    conversation_id: str | None = Field(
        default=None,
        min_length=1,
    )


class ClarificationOption(BaseModel):
    id: str
    label: str


class ClarificationPayload(BaseModel):
    id: str
    message: str
    stage: Literal["choose", "specify_filters"]
    options: list[ClarificationOption] = Field(default_factory=list)
    accepts_free_text: bool = True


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

    conversation_id: str | None = None

    clarification: ClarificationPayload | None = None

    request_id: str | None = None
    project: str | None = None