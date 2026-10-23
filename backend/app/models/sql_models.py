from typing import Literal
from pydantic import BaseModel, Field


class SQLDuration(BaseModel):
    start_column: str
    end_column: str
    status_column: str
    finished_values: list[str]
    running_values: list[str]
    unit: Literal['hours', 'minutes', 'days']
    evidence_quote: str


class SQLCondition(BaseModel):
    kind: Literal['column', 'duration']
    column: str | None
    duration: SQLDuration | None
    operator: Literal['eq', 'ne', 'gt', 'ge', 'lt', 'le', 'in', 'not_in', 'is_null', 'not_null']
    values: list[str]
    value_quote: str


class SQLCriterionBinding(BaseModel):
    key: str
    conditions: list[SQLCondition]


class SQLStructuredQuery(BaseModel):
    operation: Literal['count', 'list']
    columns: list[str]
    order_by: list[str]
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
