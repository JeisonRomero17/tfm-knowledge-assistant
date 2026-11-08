from typing import Literal
from pydantic import BaseModel, Field, field_validator


class SQLDuration(BaseModel):
    start_column: str
    end_column: str
    status_column: str
    finished_values: list[str]
    running_values: list[str]
    unit: Literal['hours', 'minutes', 'days']
    evidence_quote: str


class SQLValueDerivation(BaseModel):
    meaning: Literal['negative', 'positive', 'non_negative', 'non_positive', 'zero'] = Field(
        description=(
            "Significado inequívoco que fija la constante: negative (< 0), "
            "positive (> 0), non_negative (>= 0), non_positive (<= 0) o "
            "zero (la palabra que nombra el cero, con su comparación)."
        )
    )
    expression_quote: str = Field(
        description=(
            "Fragmento literal de la statement del criterio que expresa ese "
            "significado. El backend comprueba la cita y su significado."
        )
    )


class SQLCondition(BaseModel):
    kind: Literal['column', 'duration']
    column: str | None
    duration: SQLDuration | None
    operator: Literal['eq', 'ne', 'gt', 'ge', 'lt', 'le', 'in', 'not_in', 'is_null', 'not_null']
    values: list[str]
    value_quote: str
    value_source: Literal['literal', 'derived', 'documentation'] | None = Field(
        default=None,
        description=(
            "Procedencia de values. literal: cifras escritas en la statement "
            "del criterio origin=user. derived: constante fijada por una "
            "expresión inequívoca de esa statement; requiere derivation. "
            "documentation: valor citado en value_quote desde la documentación "
            "recuperada; solo para criterios origin=documentation. "
            "null equivale a literal en origin=user y a documentation en "
            "origin=documentation."
        ),
    )
    derivation: SQLValueDerivation | None = Field(
        default=None,
        description="Obligatoria si value_source=derived; null en otro caso.",
    )


class SQLCriterionBinding(BaseModel):
    key: str
    conditions: list[SQLCondition]


class SQLTemporalCondition(SQLCondition):
    """Condición con un límite relativo al día actual. Solo se ofrece cuando el backend lo acredita en la solicitud."""

    value_source: Literal['literal', 'derived', 'documentation', 'before_current_day', 'current_day', 'previous_day',
                          'current_week', 'last_seven_days'] | None = Field(
        default=None,
        description=(
            "Procedencia de values, como en SQLCondition. Los periodos relativos (before_current_day, current_day, "
            "previous_day, current_week, last_seven_days) solo para la clave de accredited_temporal_bounds, con "
            "kind=column sobre una columna temporal autorizada y los operator, values y value_quote acreditados. "
            "El backend compila el intervalo en UTC."
        ),
    )


class SQLTemporalCriterionBinding(SQLCriterionBinding):
    conditions: list[SQLTemporalCondition]


class SQLOrderItem(BaseModel):
    column: str = Field(
        description="Nombre físico de la columna; nunca SQL ni dirección."
    )
    direction: Literal['asc', 'desc'] = Field(
        description="asc: menor/más antiguo primero; desc: mayor/más reciente primero."
    )


class SQLStructuredQuery(BaseModel):
    operation: Literal['count', 'list']
    columns: list[str]
    order_by: list[SQLOrderItem] = Field(
        description=(
            "Ordenación explícita: cada elemento indica la columna física y su "
            "dirección. Un nombre sin dirección equivale a asc."
        )
    )

    @field_validator('order_by', mode='before')
    @classmethod
    def _legacy_order_names(cls, value):
        # Compatibilidad: un nombre simple es orden ascendente. No se analiza
        # el texto: 'columna DESC' sigue siendo un nombre de columna inválido.
        if isinstance(value, list):
            return [{'column': item, 'direction': 'asc'} if isinstance(item, str) else item
                    for item in value]
        return value
    criteria: list[SQLCriterionBinding]
    limit: int | None = Field(
        default=None, gt=0, strict=True,
        description=(
            "Cantidad máxima de registros solicitada explícitamente para el "
            "listado actual. null si no se pide un límite o si operation=count. "
            "Es presentación, no un criterio de selección heredable."
        ),
    )


class SQLGenerationResult(BaseModel):
    answerable: bool = Field(
        description=(
            "Indica si el esquema y la evidencia permiten responder "
            "fielmente la solicitud y todos sus criterios vigentes."
        )
    )

    structured_query: SQLStructuredQuery | None = Field(
        ...,
        description=(
            "Representación preferida para conteos y listados de una sola "
            "entidad con analysis_scope, cuando la operación completa esté "
            "soportada por SQLStructuredQuery. Incluye un binding por cada "
            "criterio vigente excepto output. Los filtros de duración "
            "documentada están soportados. En esta vía devuelve sql vacío "
            "y tables_used=[]. Usa null si answerable=false o si la operación "
            "requiere SQL libre: joins, agrupaciones, subconsultas, paginación "
            "con OFFSET o expresiones de salida no soportadas por la estructura. "
            "Los listados simples con LIMIT están soportados mediante limit."
        ),
    )

    sql: str = Field(
        description=(
            "Cadena vacía cuando structured_query contiene una estructura "
            "o answerable=false. En la vía estructurada el backend compila "
            "el SQL. Genera SELECT o WITH de solo lectura únicamente "
            "cuando structured_query=null y answerable=true."
        )
    )

    tables_used: list[str] = Field(
        description=(
            "Lista vacía en la vía estructurada o si answerable=false. "
            "En SQL libre, tablas autorizadas utilizadas por la consulta."
        )
    )

    explanation: str = Field(
        description=(
            "Explica brevemente la operación y su alcance, o la información "
            "que falta si answerable=false."
        )
    )
