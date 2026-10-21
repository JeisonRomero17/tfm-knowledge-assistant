from backend.app.services.text_to_sql_service import (
    TextToSQLService,
)

from backend.app.services.sql_executor import (
    execute_read_only_sql,
)

from backend.app.services.sql_semantic_validator_service import (
    validate_sql_semantics,
)

from backend.app.services.sql_validator import (
    validate_sql,
    SQLValidationError,
)

class SQLService:

    def __init__(self):

        self.text_to_sql = (
            TextToSQLService()
        )

    def _execute_checked(
        self,
        generation,
        question,
        domain,
        dependency_context,
    ):
        if (
            generation is None
            or not generation.answerable
            or not generation.sql.strip()
        ):
            raise ValueError(
                "No hay una consulta SQL respondible para ejecutar."
            )

        validation_errors = []

        # Comprobar estructura y tablas sin ejecutar la consulta.
        try:
            validate_sql(
                sql=generation.sql,
                domain=domain,
            )
        except SQLValidationError as exc:
            validation_errors.append(
                f"Validación estructural: {exc}"
            )

        # Recoger también los defectos de los criterios vigentes.
        try:
            validate_sql_semantics(
                generator=self.text_to_sql,
                question=question,
                domain=domain,
                sql=generation.sql,
                dependency_context=dependency_context,
            )
        except ValueError as exc:
            validation_errors.append(
                f"Validación semántica: {exc}"
            )

        # La única reparación recibirá ambos tipos de defecto.
        if validation_errors:
            raise ValueError(
                "\n".join(validation_errors)
            )

        return execute_read_only_sql(
            sql=generation.sql,
            domain=domain,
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

        if generation is None:
            raise ValueError(
                "No se generó una consulta SQL."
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

            execution = self._execute_checked(
                generation=generation,
                question=question,
                domain=domain,
                dependency_context=dependency_context,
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
            execution = self._execute_checked(
                generation=repaired_generation,
                question=question,
                domain=domain,
                dependency_context=dependency_context,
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