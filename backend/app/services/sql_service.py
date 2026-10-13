from backend.app.services.text_to_sql_service import (
    TextToSQLService,
)

from backend.app.services.sql_executor import (
    execute_read_only_sql,
)


class SQLService:

    def __init__(self):

        self.text_to_sql = (
            TextToSQLService()
        )

    def ask(
        self,
        question: str,
        domain: str,
        dependency_context: str | None = None,
    ) -> dict:

        # ====================================================
        # 1. Primera generación
        # ====================================================

        generation = (
            self.text_to_sql.generate(
                question=question,
                domain=domain,
                dependency_context=dependency_context,
            )
        )

        # Verificamos si el esquema del dominio permite
        # responder semánticamente a la pregunta.
        if not generation.answerable:
            return {
                "source": "postgresql",
                "domain": domain,
                "question": question,
                "status": "not_answerable",
                "generated_sql": None,
                "original_sql": None,
                "sql_repaired": False,
                "repair_error": None,
                "declared_tables": [],
                "validated_tables": [],
                "explanation": generation.explanation,
                "columns": [],
                "rows": [],
                "row_count": 0,
                "truncated": False,
            }

        original_sql = generation.sql

        repaired = False
        repair_error = None

        # ====================================================
        # 2. Primera ejecución
        # ====================================================

        try:

            execution = (
                execute_read_only_sql(
                    sql=generation.sql,
                    domain=domain,
                )
            )

        except Exception as exc:

            # Guardamos el error producido por PostgreSQL
            # o por la validación de la primera consulta.
            repair_error = str(exc)

            # =================================================
            # 3. Un único intento de reparación
            # =================================================

            repaired_generation = (
                self.text_to_sql.repair(
                    question=question,
                    domain=domain,
                    failed_sql=generation.sql,
                    database_error=repair_error,
                    dependency_context=dependency_context,
                )
            )

            # La consulta reparada vuelve a pasar por
            # execute_read_only_sql, por lo que será validada
            # nuevamente antes de llegar a PostgreSQL.
            execution = (
                execute_read_only_sql(
                    sql=repaired_generation.sql,
                    domain=domain,
                )
            )

            generation = (
                repaired_generation
            )

            repaired = True

        # ====================================================
        # 4. Resultado
        # ====================================================

        return {
            "source": "postgresql",
            "domain": domain,
            "question": question,

            "generated_sql": (
                generation.sql
            ),

            "original_sql": (
                original_sql
            ),

            "sql_repaired": (
                repaired
            ),

            "repair_error": (
                repair_error
            ),

            "declared_tables": (
                generation.tables_used
            ),

            "validated_tables": (
                execution["tables_used"]
            ),

            "explanation": (
                generation.explanation
            ),

            "columns": (
                execution["columns"]
            ),

            "rows": (
                execution["rows"]
            ),

            "row_count": (
                execution["row_count"]
            ),

            "truncated": (
                execution["truncated"]
            ),
        }