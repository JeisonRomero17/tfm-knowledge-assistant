from pydantic import BaseModel, Field


class SQLGenerationResult(BaseModel):
    answerable: bool = Field(
        description=(
            "True si el esquema autorizado contiene "
            "información suficiente para responder "
            "la pregunta. False en caso contrario."
        )
    )

    sql: str = Field(
        description=(
            "Consulta PostgreSQL de solo lectura "
            "cuando answerable es True. "
            "Cadena vacía cuando es False."
        )
    )

    tables_used: list[str] = Field(
        description=(
            "Tablas utilizadas por la consulta. "
            "Lista vacía cuando answerable es False."
        )
    )

    explanation: str = Field(
        description=(
            "Explicación de la consulta o motivo "
            "por el que no se puede responder."
        )
    )