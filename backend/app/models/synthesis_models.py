from typing import Any, Literal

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


class OperationAssessment(BaseModel):
    """Una operación pedida por la pregunta y la evidencia que la resuelve."""

    request_quote: str = Field(
        description=(
            "Fragmento literal de la pregunta que pide esta operación."
        )
    )

    evidence_ids: list[str] = Field(
        description=(
            "evidence_id necesarios para resolver esta operación, incluidas "
            "las evidencias vacías que acreditan una ausencia."
        )
    )

    requires_full_tool_result: bool = Field(
        description=(
            "true solo si resolverla exige todas las filas o elementos que "
            "produjo la herramienta: enumerarlos todos, o deducir en la "
            "respuesta un total, un extremo o una ausencia a partir de las "
            "filas devueltas. false si la herramienta ya calculó el valor "
            "(conteo o agregación en la fila, orden y límite que seleccionan "
            "lo pedido) o si basta un subconjunto (existencia comprobada, "
            "ejemplos)."
        )
    )

    resolved: bool = Field(
        description=(
            "true si la respuesta resuelve íntegramente esta operación "
            "con esas evidencias."
        )
    )


class ValueReference(BaseModel):
    """Valor concreto de una evidencia citada."""

    evidence_id: str
    field: str = Field(
        description=(
            "Columna de las filas SQL, campo del elemento Monday, "
            "result_summary.<campo> para el tamaño del resultado, o text "
            "para un fragmento documental."
        )
    )
    row: int | None = Field(
        default=None,
        description="Fila SQL (desde 0) si el campo tiene varias filas.",
    )


class NumericDerivation(BaseModel):
    """Cálculo verificable sobre valores de la evidencia."""

    operation: Literal["sum", "difference", "percentage"] = Field(
        description=(
            "sum: suma de todos los valores de los operandos; difference: "
            "primero menos segundo; percentage: primero / segundo * 100."
        )
    )
    operands: list[ValueReference]


class ValueClaim(BaseModel):
    """Cifra, fecha o identificador afirmado en la respuesta."""

    text: str = Field(
        description=(
            "Exactamente un valor tal como aparece en answer: una cifra, una "
            "fecha, una hora o un código con dígitos. Nombres, estados, "
            "etiquetas y términos de la pregunta no son valores: no se "
            "declaran; si se declaran, no respaldan ningún valor y solo se "
            "admiten como evidence_value con el texto exacto del campo citado."
        )
    )
    source: Literal["evidence_value", "derivation", "question_parameter"] = Field(
        description=(
            "evidence_value: el text sale de un campo de una evidencia "
            "citada (una cifra, fecha, hora o código, o una palabra igual al "
            "campo). "
            "derivation: cálculo verificable sobre valores de la evidencia. "
            "question_parameter: repite un parámetro de la pregunta; nunca "
            "acredita que se hayan recuperado esos registros."
        )
    )
    reference: ValueReference | None = None
    derivation: NumericDerivation | None = None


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
            "true solo si la evidencia permite responder íntegramente "
            "todas las operaciones solicitadas, no solo respaldar lo afirmado."
        )
    )

    operations: list[OperationAssessment] = Field(
        default_factory=list,
        description=(
            "Una entrada por cada operación que pide la pregunta, con la "
            "evidencia necesaria para resolverla."
        ),
    )

    value_claims: list[ValueClaim] = Field(
        default_factory=list,
        description=(
            "Una entrada por cada cifra, fecha o identificador distinto de "
            "answer, con su procedencia."
        ),
    )


class SynthesisResult(BaseModel):
    """
    Resultado final del proceso de síntesis.
    """

    clarification_question: str | None = Field(
        default=None,
        description=(
            "Uso interno: pregunta al usuario que sustituye a la respuesta. "
            "El orquestador la publica con el contrato de aclaración."
        ),
    )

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
            "Indica si la evidencia permitió responder íntegramente "
            "las operaciones solicitadas."
        )
    )

    # Uso interno: causas verificadas por el backend cuando la respuesta no
    # es íntegra. No forma parte de la respuesta pública.
    insufficiency_causes: list[str] = Field(default_factory=list)

    # Uso interno: el cuerpo del modelo se rechazó y answer contiene solo
    # contenido construido por el backend (salida parcial verificada).
    partial_synthesis: bool = False


class RetrievalAssertion(BaseModel):
    """Afirmación del cuerpo sobre los límites de recuperación."""

    quote: str = Field(
        description="Fragmento literal exacto del texto revisado."
    )
    kind: Literal[
        "partial", "complete", "more_exist", "more_unknown", "no_more",
        "result_total", "retrieved_count", "retrieval_insufficiency",
    ] = Field(
        description=(
            "partial: el resultado o listado es parcial o limitado; complete: "
            "está completo; more_exist: existen más registros que los "
            "recuperados; more_unknown: no se sabe si existen más; no_more: no "
            "hay más; result_total: total de filas o elementos del resultado "
            "de la consulta, conocido o desconocido; retrieved_count: cuántas "
            "filas o elementos recuperó la consulta; retrieval_insufficiency: "
            "que esos límites impiden responder o completar lo solicitado. "
            "No incluye la falta de información en la evidencia."
        )
    )


class RetrievalAssertionReview(BaseModel):
    """Extracción de afirmaciones de recuperación; no decide su validez."""

    assertions: list[RetrievalAssertion]
