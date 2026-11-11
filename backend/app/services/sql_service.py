from backend.app.services.sql_validator import validate_sql, SQLValidationError
from backend.app.services.schema_registry_service import get_domain_schema
from backend.app.services.structured_sql_service import (
    compile_structured_query,
    cached_count_query,
    is_simple_count_query,
    ConditionalRuleRequired,
)
from backend.app.services.text_to_sql_service import (
    TextToSQLService,
    build_sql_request_payload,
)

from backend.app.services.sql_executor import (
    execute_read_only_sql,
)

from backend.app.services.sql_semantic_validator_service import (
    validate_sql_semantics,
    validate_sql_operation,
)
from backend.app.services.performance_service import measure_stage
from backend.app.services.sql_operation_facts_service import temporal_reference
import json

class StructuredCountRequired(ValueError):
    pass

class SQLService:

    def __init__(self):

        self.text_to_sql = (
            TextToSQLService()
        )

    @measure_stage("sql.checked_attempt")
    def _execute_checked(
        self, generation, question, domain, dependency_context,
    ):
        if generation is None or not generation.answerable:
            raise ValueError("No hay una consulta SQL respondible para ejecutar.")

        structured = generation.structured_query

        if structured is None and not getattr(generation, "_requires_full_sql", False):
            payload = build_sql_request_payload(
                question,
                domain,
                dependency_context,
                schema_context=None,
            )
            structured = cached_count_query(
                generation.sql,
                payload.get("analysis_scope"),
            )

            if structured is None and is_simple_count_query(
                generation.sql,
                payload.get("analysis_scope"),
            ):
                grouping = (list(getattr(generation, "_grouping_only_columns", None) or [])
                            if getattr(generation, "_generation_mode", None) == "sql" else [])
                required = StructuredCountRequired(
                    "Este conteo simple requiere structured_query. "
                    "Devuelve operation=count, columns=[], order_by=[] y "
                    "los bindings de todos los criterios vigentes. "
                    "Una duración en WHERE se representa con kind=duration, "
                    "incluyendo las ramas de estados abiertos y cerrados "
                    "respaldadas por la documentación. No añadas un filtro "
                    "de estado que el usuario no haya solicitado. "
                    "No basta con modificar failed_sql."
                    + (
                        " El plan de salida tomó como agrupación las columnas "
                        + ", ".join(grouping) + ", pero el SQL generado es un conteo sin agrupar. "
                        "Si un criterio vigente fija cada una de esas columnas a un único valor, el grupo es único: "
                        "devuelve structured_query con ese criterio como condición eq de un solo valor. "
                        "Si la pregunta pide de verdad un recuento por cada valor, el conteo simple no la responde."
                        if grouping else ""
                    )
                )
                # Agrupación posiblemente degenerada: la reparación puede volver a la vía estructurada
                # (y solo se acepta si degenerate_grouping lo acredita).
                required.grouping_only_columns = grouping
                raise required

            # Un periodo acreditado solo se garantiza por la vía tipada, salvo que el backend exija SQL completo.
            if (structured is None and payload.get("accredited_temporal_bounds")
                    and getattr(generation, "_generation_mode", None) != "sql"):
                raise StructuredCountRequired(
                    "Esta solicitud tiene un periodo acreditado en accredited_temporal_bounds y requiere structured_query "
                    "con ese periodo tipado. No basta con modificar failed_sql."
                )

            if structured is not None:
                generation.structured_query = structured
                print(
                    "[SQL CONTRACT REUSE] "
                    "Conteo desde criterios guardados."
                )

        compiled = None
        if structured is not None:
            payload = build_sql_request_payload(
                question, domain, dependency_context, schema_context=None,
            )
            scope = payload["analysis_scope"]
            schema = get_domain_schema(domain)
            print(
                "[SQL STRUCTURED INPUT]",
                json.dumps(
                    {
                        "domain": domain,
                        "query": structured.model_dump(mode="json"),
                    },
                    ensure_ascii=False,
                ),
            )
            try:
                compiled = compile_structured_query(
                    structured, scope, schema, dependency_context, question=payload["current_question"],
                )
            except ValueError as exc:
                from backend.app.services.structured_sql_service import SQLCompilationError
                print("[SQL COMPILE FAILURE]", type(exc).__name__, str(exc))
                if isinstance(exc, SQLCompilationError):
                    raise
                raise SQLCompilationError(str(exc)) from exc
            generation.sql = compiled["sql"]
            generation.tables_used = compiled["tables"]
            # La identificación (entidad y population) no es una restricción:
            # population solo figura como criterio si ejecuta condiciones.
            bound = compiled["selection_contract"]["bindings"]
            population = scope["criteria"].get("population") or {}
            applied = [
                criterion["statement"]
                for key, criterion in scope["criteria"].items()
                if key != "output" and (
                    key != "population"
                    or (bound.get(key) or {}).get("binding", {}).get("conditions")
                )
            ]
            generation.explanation = (
                f"Operación {structured.operation} sobre {scope['entity']}"
                + (f" ({population['statement']})" if population.get("statement") else "")
                + ". Criterios aplicados: "
                + ("; ".join(applied) if applied else "ninguno además de la entidad")
            ).rstrip(".") + "."
            print("[SQL STRUCTURED]", generation.sql)
            validate_sql(sql=generation.sql, domain=domain)
            validate_sql_operation(
                generator=self.text_to_sql,
                current_question=payload["current_question"],
                scope=scope, schema=schema, sql=generation.sql,
                checks=compiled["checks"], domain=domain,
                dependency_context=dependency_context,
                documentary_predicate_reviews=getattr(generation, "_documentary_predicate_reviews", []),
                ordering_decision=getattr(generation, "_ordering_decision", None),
            )
        else:
            if not generation.sql.strip():
                raise ValueError("No hay SQL para ejecutar.")
            validation_errors = []
            try:
                validate_sql(sql=generation.sql, domain=domain)
            except SQLValidationError as exc:
                validation_errors.append(f"Validación estructural: {exc}")
            try:
                validate_sql_semantics(
                    generator=self.text_to_sql,
                    question=question, domain=domain, sql=generation.sql,
                    dependency_context=dependency_context,
                    documentary_predicate_reviews=getattr(generation, "_documentary_predicate_reviews", []),
                    ordering_decision=getattr(generation, "_ordering_decision", None),
                )
            except ValueError as exc:
                validation_errors.append(f"Validación semántica: {exc}")
            if validation_errors:
                raise ValueError("\n".join(validation_errors))

        bounds = (compiled or {}).get("relative_bounds") or []
        execution = execute_read_only_sql(sql=generation.sql, domain=domain, **({"relative_bounds": bounds} if bounds else {}))
        if execution.get("transaction_instant"):
            try:
                schema = get_domain_schema(domain)
            except Exception:  # el aviso sigue siendo cierto sin el detalle de las columnas
                schema = None
            execution["temporal_reference"] = temporal_reference(
                generation.sql, execution["transaction_instant"], schema, execution.get("transaction_current_date"),
                execution.get("transaction_relative_bounds"),
            )
        if compiled is not None:
            execution["selection_contract"] = compiled["selection_contract"]
        return execution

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
            # Un fallo del proveedor no se corrige regenerando SQL o evidencia.
            from openai import APIError
            if isinstance(exc, APIError):
                raise
            # Revisión 18: documentación sin estructura, de otra versión, sin reglas
            # verificables o ambigua: regenerar el SQL no lo resuelve.
            from backend.app.services.documentary_rule_service import DocumentaryUnavailable
            if isinstance(exc, DocumentaryUnavailable):
                raise

            # Guardamos el error producido por PostgreSQL
            # o por la validación de la primera consulta.
            repair_error = str(exc)
            # Una objeción de orden «no pedido» contra un orden que el backend acreditó con citas literales no
            # puede atenderse retirándolo: assert_repair_preserves_output lo conserva. La reparación lo sabe de antemano.
            from backend.app.services.sql_semantic_validator_service import accredited_order_objected
            if (generation is not None and generation.structured_query is not None
                    and generation.structured_query.order_by
                    and accredited_order_objected(getattr(generation, "_ordering_decision", None),
                                                  getattr(exc, "operation_issues", None))):
                decision = getattr(generation, "_ordering_decision", None) or {}
                quotes = [item.get("quote") for item in decision.get("evidence") or [] if item.get("verified")]
                repair_error += (
                    " La objeción de orden contradice el orden acreditado por el backend ("
                    + str(decision.get("effective")) + ", citas literales: "
                    + json.dumps(quotes, ensure_ascii=False)
                    + "): conserva su ORDER BY y corrige solo los demás defectos."
                )
                print("[SQL REPAIR ACCREDITED ORDER]", json.dumps(
                    {"effective": decision.get("effective"), "evidence": quotes}, ensure_ascii=False))
            print("[SQL REPAIR REQUEST]", repair_error)
            # =================================================
            # 3. Un único intento de reparación
            # =================================================

            degenerate_columns = list(getattr(exc, "grouping_only_columns", None) or [])
            repaired_generation = self.text_to_sql.repair(
                question=question,
                domain=domain,
                failed_sql=generation.sql,
                failed_structured_query=(
                    generation.structured_query.model_dump(mode="json")
                    if generation.structured_query is not None
                    else None
                ),
                database_error=repair_error,
                dependency_context=dependency_context,
                requires_full_sql=(isinstance(exc, ConditionalRuleRequired)
                                   or getattr(generation, "_requires_full_sql", False)),
                documentary_predicate_reviews=getattr(generation, "_documentary_predicate_reviews", []),
                # Agrupación posiblemente degenerada: la reparación se ofrece en la vía estructurada que exige
                # StructuredCountRequired; en cualquier otro caso conserva la vía de la generación.
                generation_mode=(None if degenerate_columns else getattr(generation, "_generation_mode", None)),
            )

            # La vía exigida por las capacidades se conserva: una reparación de una generación
            # en SQL completo no puede volver a la estructura simple (perdería la salida pedida),
            # salvo una agrupación degenerada acreditada: cada columna fijada a un único valor.
            if (getattr(generation, "_generation_mode", None) == "sql"
                    and repaired_generation is not None
                    and repaired_generation.structured_query is not None):
                from backend.app.services.text_to_sql_service import degenerate_grouping, structured_repair_keeps_criteria
                scope = build_sql_request_payload(question, domain, dependency_context, schema_context=None).get("analysis_scope")
                repaired_query = repaired_generation.structured_query.model_dump(mode="json")
                if not (degenerate_columns and degenerate_grouping(repaired_query, degenerate_columns, scope)
                        and structured_repair_keeps_criteria(repaired_query, scope)):
                    raise ValueError(
                        "La reparación volvió a la vía estructurada; no se ejecutará. "
                        "La salida pedida requiere SQL completo."
                    )
                print("[SQL DEGENERATE GROUPING]", json.dumps(
                    {"columns": degenerate_columns, "basis": "each_grouping_column_fixed_to_one_value_by_user_criterion"},
                    ensure_ascii=False))

            if (
                isinstance(exc, StructuredCountRequired)
                and (
                    repaired_generation is None
                    or repaired_generation.structured_query is None
                )
            ):
                raise StructuredCountRequired(
                    "La reparación no devolvió structured_query; "
                    "el conteo no se ejecutará."
                )

            if ((isinstance(exc, ConditionalRuleRequired) or getattr(generation, "_requires_full_sql", False))
                    and repaired_generation is not None
                    and repaired_generation.structured_query is not None):
                raise ConditionalRuleRequired(
                    "La reparación volvió a un binding escalar; no se ejecutará. "
                    "Debe conservar las condiciones documentales en SQL completo."
                )

            # La reparación no vuelve a planificar la salida: conserva la
            # decisión sobre el orden de la generación original.
            if repaired_generation is not None:
                object.__setattr__(repaired_generation, "_ordering_decision",
                                   getattr(generation, "_ordering_decision", None))

            # Una reparación estructurada debe conservar cada comparación
            # solicitada con su operando; retirarlo no corrige la consulta.
            # Diagnóstico del candidato reparado antes de cualquier rechazo,
            # con el mismo contenido que los registros de SQL existentes.
            if repaired_generation is not None:
                print("[SQL REPAIR CANDIDATE]", json.dumps({
                    "domain": domain,
                    "answerable": repaired_generation.answerable,
                    **(
                        {"query": repaired_generation.structured_query.model_dump(mode="json")}
                        if repaired_generation.structured_query is not None
                        else {"sql": repaired_generation.sql}
                    ),
                }, ensure_ascii=False))

            # También al cambiar de representación: la vía elegida puede
            # cambiar, los campos, el orden, el límite y los filtros no.
            if (generation.structured_query is not None
                    and repaired_generation is not None
                    and repaired_generation.answerable):
                from backend.app.services.structured_sql_service import (
                    assert_repair_preserves_conditions,
                    assert_repair_preserves_output,
                )
                failed_query = generation.structured_query.model_dump(mode="json")
                # Campos que la revisión de la operación señaló y cuya cita del plan de salida es solo selección o
                # límite: la reparación puede retirarlos. El resto de la salida se conserva igual que antes.
                removable = []
                if getattr(exc, "operation_issues", None):
                    from backend.app.services.structured_sql_service import removable_output_columns
                    context = build_sql_request_payload(question, domain, dependency_context, schema_context=None)
                    removable = removable_output_columns(
                        failed_query, exc.operation_issues, getattr(generation, "_requested_output", None),
                        context.get("analysis_scope"), context.get("current_question"))
                    if removable:
                        print("[SQL REPAIR FIELD REMOVAL ALLOWED]", json.dumps(
                            {"columns": removable, "basis": "output_fields_issue_and_selection_or_limit_quote"},
                            ensure_ascii=False))
                try:
                    if repaired_generation.structured_query is not None:
                        repaired_query = repaired_generation.structured_query.model_dump(mode="json")
                        assert_repair_preserves_conditions(failed_query, repaired_query)
                        assert_repair_preserves_output(failed_query, repaired_query=repaired_query,
                                                       allowed_removals=removable)
                    else:
                        assert_repair_preserves_output(
                            failed_query, repaired_sql=repaired_generation.sql,
                            check_filters=not (
                                isinstance(exc, ConditionalRuleRequired)
                                or getattr(generation, "_requires_full_sql", False)
                            ),
                            allowed_removals=removable,
                        )
                except ValueError as repair_exc:
                    print("[SQL REPAIR REJECTED]", str(repair_exc))
                    raise

            # La consulta reparada vuelve a pasar por
            # execute_read_only_sql, por lo que será validada
            # nuevamente antes de llegar a PostgreSQL.
            try:
                execution = self._execute_checked(
                    generation=repaired_generation,
                    question=question,
                    domain=domain,
                    dependency_context=dependency_context,
                )
            except Exception as repaired_exc:
                # Diagnóstico interno: el motivo concreto del rechazo de la
                # reparación no debe quedar solo como un error genérico.
                from openai import APIError
                if not isinstance(repaired_exc, APIError):
                    print("[SQL REPAIR FAILED]", type(repaired_exc).__name__, str(repaired_exc))
                raise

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

            "selection_contract": execution.get("selection_contract"),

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

            "returned_row_count": (
                execution.get("returned_row_count")
            ),

            "total_row_count": (
                execution.get("total_row_count")
            ),

            "truncated": (
                execution["truncated"]
            ),
            **(
                {"temporal_reference": execution["temporal_reference"]}
                if execution.get("temporal_reference")
                else {}
            ),
        }
