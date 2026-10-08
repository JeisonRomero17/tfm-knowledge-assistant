from typing import Any

from pydantic import BaseModel, Field


class SynthesisSource(BaseModel):
    """
    Fuente utilizada como evidencia para construir
    la respuesta final.
    """

    source: str = Field(
        description=(
            "Origen de la evidencia. "
            "Valores esperados: confluence, monday o postgresql."
        )
    )

    title: str = Field(
        description=(
            "Título legible que identifica la evidencia."
        )
    )

    reference: str | None = Field(
        default=None,
        description=(
            "Referencia técnica o navegable de la fuente, "
            "por ejemplo una URL, board/item de Monday "
            "o tabla de PostgreSQL."
        )
    )

    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Metadatos adicionales asociados a la fuente."
        )
    )


class SynthesisGeneration(BaseModel):
    """
    Salida estructurada generada por el LLM durante
    la síntesis.
    """

    answer: str = Field(
        description=(
            "Respuesta final construida exclusivamente "
            "a partir de la evidencia disponible."
        )
    )

    used_evidence_ids: list[str] = Field(
        default_factory=list,
        description=(
            "Identificadores de las evidencias utilizadas "
            "realmente para respaldar afirmaciones de la respuesta."
        )
    )

    evidence_sufficient: bool = Field(
        description=(
            "Indica si la evidencia disponible es suficiente "
            "para responder la pregunta solicitada."
        )
    )


class SynthesisResult(BaseModel):
    """
    Resultado final del proceso de síntesis.
    """

    answer: str = Field(
        description=(
            "Respuesta final construida exclusivamente "
            "a partir de la evidencia disponible."
        )
    )

    sources: list[SynthesisSource] = Field(
        default_factory=list,
        description=(
            "Fuentes que respaldan la respuesta."
        )
    )

    evidence_sufficient: bool = Field(
        description=(
            "Indica si la evidencia disponible fue suficiente "
            "para responder la pregunta solicitada."
        )
    )