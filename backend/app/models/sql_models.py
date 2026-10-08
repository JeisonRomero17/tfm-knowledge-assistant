from pydantic import BaseModel, Field


class SQLGenerationResult(BaseModel):
    sql: str = Field(
        description=(
            "Consulta PostgreSQL de solo lectura "
            "que responde la pregunta."
        )
    )

    tables_used: list[str] = Field(
        description=(
            "Nombres completamente cualificados "
            "de las tablas utilizadas."
        )
    )

    explanation: str = Field(
        description=(
            "Explicación breve de qué obtiene "
            "la consulta."
        )
    )