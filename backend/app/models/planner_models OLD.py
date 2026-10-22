from typing import Literal

from pydantic import BaseModel, Field


ToolName = Literal[
    "rag_search",
    "monday_search",
    "sql_query",
]

PlanStatus = Literal[
    "ready",
    "missing_capability",
    "clarification_required",
]

DomainName = str | None


class MondayFilter(BaseModel):
    """
    Filtro solicitado por el usuario para una columna
    de Monday.

    El Planner identifica la intención.
    La resolución de IDs y reglas empresariales
    corresponde al backend.
    """

    column_name: str = Field(
        description=(
            "Nombre de la columna de Monday a la que "
            "se refiere el filtro, según la metadata "
            "disponible. No inventar columnas."
        )
    )

    requested_term: str = Field(
        description=(
            "Expresión original que el usuario desea "
            "aplicar como filtro, sin sustituirla "
            "por una interpretación no confirmada."
        )
    )

class PlanStep(BaseModel):

    step_id: str = Field(
        description=(
            "Identificador único del paso, "
            "por ejemplo step_1."
        )
    )

    analysis_scope_id: str | None = Field(
        default=None,
        description=(
            "Para sql_query, scope_id del análisis vigente "
            "que corresponde a este paso. "
            "Para otras herramientas, utilizar null."
        ),
    )

    user_fragment: str | None = Field(
        default=None,
        description=(
            "Para sql_query, fragmento literal de current_question "
            "que contiene exclusivamente esta subconsulta SQL. "
            "Conserva sus filtros y condiciones documentales "
            "cuando deban aplicarse al cálculo. "
            "No incluyas solicitudes independientes de otras fuentes. "
            "No reformules ni inventes texto. "
            "Para otras herramientas, utilizar null."
        ),
    )

    preparation_error: str | None = Field(
        default=None,
        description=(
            "Reservado al backend. El Planner siempre devuelve null."
        ),
    )

    tool: ToolName

    domain: DomainName = Field(
        description=(
            "Identificador dinámico del proyecto o dominio "
            "al que corresponde la consulta. "
            "Para rag_search, utilizar null cuando la pregunta "
            "trate sobre documentación general de Confluence "
            "que no pertenece a un proyecto específico. "
            "Para monday_search y sql_query, debe indicarse "
            "un proyecto válido del catálogo."
        )
    )

    query: str | None = Field(
        default=None,
        description=(
            "Tema o concepto específico que debe buscar la "
            "herramienta. Para monday_search puede ser null "
            "cuando la consulta pueda resolverse únicamente "
            "mediante filtros estructurados como status, "
            "priority o group."
        ),
    )

    status: str | None = Field(
        default=None,
        description=(
            "Filtro de estado para monday_search. "
            "Usar solo cuando sea aplicable."
        ),
    )

    priority: str | None = Field(
        default=None,
        description=(
            "Filtro de prioridad para monday_search. "
            "Usar solo cuando sea aplicable."
        ),
    )

    group: str | None = Field(
        default=None,
        description=(
            "Filtro de grupo para monday_search. "
            "Usar solo cuando sea aplicable."
        ),
    )

    filters: list[MondayFilter] = Field(
        default_factory=list,
        description=(
            "Filtros estructurados solicitados para "
            "monday_search. Cada filtro identifica "
            "una columna y conserva el término del "
            "usuario. Para otras herramientas, "
            "utilizar una lista vacía."
        )
    )

    depends_on: list[str] = Field(
        default_factory=list,
        description=(
            "IDs de los pasos cuyos resultados son "
            "necesarios antes de ejecutar este paso."
        )
    )


class QueryPlan(BaseModel):

    reasoning: str

    status: PlanStatus = Field(
        description=(
            "Estado general del plan. "
            "Usar 'ready' cuando el plan puede ejecutarse. "
            "Usar 'missing_capability' cuando una fuente "
            "necesaria no está disponible para el proyecto. "
            "Usar 'clarification_required' cuando falta precisar el alcance "
            "o resolver una referencia; en ese estado steps debe estar vacío."
        )
    )

    message: str | None = Field(
        default=None,
        description=(
            "Explicación para el usuario cuando el plan "
            "no puede ejecutarse por una capacidad faltante."
        )
    )

    resolved_question: str | None = Field(default=None, description="Pregunta autosuficiente con el alcance autorizado. Obligatoria al resolver una aclaración pendiente; no inventar filtros ni valores.")
    clarification_options: list[str] = Field(default_factory=list, description="Dos o tres alternativas completas de alcance cuando son conocidas. Vacía para aclaraciones de texto libre o en otros estados.")
    steps: list[PlanStep]