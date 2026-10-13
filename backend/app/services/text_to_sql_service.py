import os

from dotenv import load_dotenv
from openai import OpenAI

from backend.app.models.sql_models import (
    SQLGenerationResult,
)

from backend.app.services.sql_context_builder import (
    build_sql_context,
)


load_dotenv()


SYSTEM_PROMPT = """
Eres un generador de consultas PostgreSQL de solo lectura.

Tu tarea es transformar una pregunta de negocio en una consulta SQL
utilizando exclusivamente el esquema autorizado proporcionado.

Reglas obligatorias:

1. Genera únicamente consultas SELECT o WITH ... SELECT.
2. No utilices INSERT, UPDATE, DELETE, DROP, ALTER, CREATE,
   TRUNCATE ni otras operaciones de modificación.
3. Utiliza exclusivamente las tablas y columnas proporcionadas.
4. Respeta los valores categóricos indicados en el esquema.
5. Utiliza nombres de tabla completamente cualificados,
   por ejemplo public.invoices o support.cases.
6. Utiliza las foreign keys proporcionadas para construir JOIN.
7. No inventes tablas, columnas, relaciones ni valores.
8. No deduzcas reglas empresariales que no estén presentes
   en el esquema proporcionado.
9. Si la pregunta requiere contar entidades después de un JOIN
   uno-a-muchos, evita duplicados cuando corresponda.
10. Devuelve una única consulta SQL.
11. Asegúrate de que la consulta sea válida para PostgreSQL.

12. Cuando utilices GROUP BY, cualquier columna no agregada
    utilizada en SELECT, HAVING u ORDER BY debe cumplir las
    reglas de agrupación de PostgreSQL.

13. Si un valor numérico necesario para la consulta aparece
    explícitamente en el contexto obtenido de pasos anteriores,
    puedes utilizar directamente dicho valor en la condición SQL.

14. Antes de generar SQL, verifica si las entidades,
    atributos y relaciones necesarios para responder
    la pregunta están representados en el esquema.

15. No sustituyas una entidad solicitada por otra
    diferente, aunque ambas puedan contarse o
    compartan características similares.

16. Si el esquema no permite responder la pregunta,
    devuelve answerable=false, sql="", tables_used=[]
    y explica brevemente qué información falta.

17. No generes consultas aproximadas ni cambies
    el significado de la pregunta para producir
    una respuesta.
""".strip()


class TextToSQLService:

    def __init__(self):

        self.client = OpenAI(
            api_key=os.getenv(
                "OPENAI_API_KEY"
            )
        )

        self.model = "gpt-5.4-mini"

    def generate(
        self,
        question: str,
        domain: str,
        dependency_context: str | None = None,
    ) -> SQLGenerationResult:

        schema_context = (
            build_sql_context(domain)
        )

        dependency_section = ""

        if dependency_context:
            dependency_section = f"""
        CONTEXTO OBTENIDO DE PASOS ANTERIORES:

        {dependency_context}

        Utiliza este contexto cuando sea necesario para resolver la
        pregunta.

        Los valores presentes en este contexto proceden de herramientas
        ejecutadas previamente y pueden utilizarse como condiciones para
        construir la consulta SQL.

        No inventes valores adicionales que no aparezcan en este contexto
        ni en el esquema disponible.
        """

        user_prompt = f"""
        DOMINIO:
        {domain}

        PREGUNTA:
        {question}

        {dependency_section}

        ESQUEMA DISPONIBLE:

        {schema_context}
        """.strip()

        response = (
            self.client.responses.parse(
                model=self.model,

                input=[
                    {
                        "role": "system",
                        "content": SYSTEM_PROMPT,
                    },
                    {
                        "role": "user",
                        "content": user_prompt,
                    },
                ],

                text_format=(
                    SQLGenerationResult
                ),
            )
        )

        return response.output_parsed

    def repair(
        self,
        question: str,
        domain: str,
        failed_sql: str,
        database_error: str,
        dependency_context: str | None = None,
    ) -> SQLGenerationResult:
        """
        Intenta corregir una consulta SQL generada previamente
        que fue rechazada por PostgreSQL.

        La corrección sigue estando restringida al esquema
        autorizado del dominio.
        """

        schema_context = (
            build_sql_context(domain)
        )

        dependency_section = ""

        if dependency_context:
            dependency_section = f"""
            CONTEXTO OBTENIDO DE PASOS ANTERIORES:

            {dependency_context}
            """

        user_prompt = f"""
        DOMINIO:
        {domain}

        PREGUNTA ORIGINAL:
        {question}

        {dependency_section}

        SQL QUE FALLÓ:

        {failed_sql}

        ERROR DEVUELTO POR POSTGRESQL:

        {database_error}

        ESQUEMA DISPONIBLE:

        {schema_context}

        Corrige la consulta SQL teniendo en cuenta el error
        devuelto por PostgreSQL.

        Mantén la intención de la pregunta original.

        No inventes tablas, columnas, relaciones ni valores.

        Devuelve una única consulta PostgreSQL de solo lectura.
        """.strip()

        response = (
            self.client.responses.parse(
                model=self.model,
                input=[
                    {
                        "role": "system",
                        "content": SYSTEM_PROMPT,
                    },
                    {
                        "role": "user",
                        "content": user_prompt,
                    },
                ],
                text_format=SQLGenerationResult,
            )
        )

        return response.output_parsed