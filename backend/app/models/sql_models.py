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


class SQLGenerationResult(BaseModel):
    answerable: bool
    sql: str
    tables_used: list[str]
    explanation: str
    structured_query: SQLStructuredQuery | None = Field(default=None)
