import json

from backend.app.services.planner_service import (
    PlannerService,
)

from backend.app.services.rag import (
    RAGService,
)

from backend.app.services.monday_service import (
    MondayService,
)

from backend.app.services.sql_service import (
    SQLService,
)

from backend.app.services.synthesis_service import (
    SynthesisService,
)

from backend.app.services.plan_validator_service import (
    PlanValidatorService,
)

from backend.app.connectors.monday import (
    MondayExternalError,
)

from backend.app.connectors.confluence import (
    ConfluenceExternalError,
)

from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
)

import logging
import time

logger = logging.getLogger(__name__)

class OrchestratorService:

    def __init__(self):
        self.planner = PlannerService()
        self.rag_service = RAGService()
        self.monday_service = MondayService()
        self.sql_service = SQLService()
        self.synthesis_service = SynthesisService()
        self.plan_validator = PlanValidatorService()
        self.project_catalog_service = ProjectCatalogService()

    def ask(
        self,
        question: str,
    ) -> dict:
        start_time = time.perf_counter()
        logger.warning("[ORCH] Iniciando Planner...")
        
        # 1. Generar plan.
        # Obtener una instantánea dinámica del catálogo
        # para toda esta consulta.
        catalog_start = time.perf_counter()
        catalog = self.project_catalog_service.get_catalog()
        logger.warning(
            "[ORCH] Catálogo obtenido en %.2fs. Proyectos=%d",
            time.perf_counter() - catalog_start,
            len(catalog),
        )
        # Medir únicamente el Planner, sin incluir el catálogo.
        planner_start = time.perf_counter()

        plan = self.planner.plan(
            question,
            catalog=catalog,
        )

        logger.warning(
            "[ORCH] Planner terminó en %.2fs. Status=%s",
            time.perf_counter() - planner_start,
            plan.status,
        )

        if plan.status == "missing_capability":
            return {
                "question": question,
                "status": "missing_capability",
                "plan": plan.model_dump(),
                "steps": {},
                "answer": plan.message,
                "sources": [],
                "evidence_sufficient": None,
                "error": None,
            }
        # 2. Validar el plan contra las capacidades
        #    realmente disponibles para cada proyecto.
        validation_start = time.perf_counter()

        validation = self.plan_validator.validate(
            plan,
            catalog=catalog,
        )

        logger.warning(
            "[ORCH] Validator terminó en %.4fs. Valid=%s",
            time.perf_counter() - validation_start,
            validation["valid"],
        )

        if not validation["valid"]:

            return {
                "question": question,
                "plan": plan.model_dump(),
                "steps": {},
                "answer": self._build_validation_message(
                    validation["issues"]
                ),
                "sources": [],
                "evidence_sufficient": None,
                "validation": validation,
                "status": "missing_capability",
                "error": None,
            }

        # 3. Aquí almacenaremos los resultados
        #    de cada step_id.
        step_results = {}

        # 4. Ejecutar los pasos en el orden
        #    definido por el Planner.
        for step in plan.steps:

            dependency_context = (
                self._build_dependency_context(
                    step=step,
                    step_results=step_results,
                )
            )

            logger.warning(
                "[ORCH] Ejecutando step=%s, tool=%s, domain=%s",
                step.step_id,
                step.tool,
                step.domain,
            )
            
            step_start = time.perf_counter()

            board_id = None

            if step.tool == "monday_search":

                project = catalog.get(
                    step.domain
                )

                if project is not None:
                    board_id = project["monday"]["board_id"]

            execution = self._execute_step_safely(
                step=step,
                dependency_context=dependency_context,
                board_id=board_id,
            )

            logger.warning(
                "[ORCH] Step=%s, tool=%s terminó en %.2fs. Status=%s",
                step.step_id,
                step.tool,
                time.perf_counter() - step_start,
                execution["status"],
            )
            
            step_results[
                step.step_id
            ] = {
                "step_id": step.step_id,
                "tool": step.tool,
                "domain": step.domain,
                "query": step.query,
                "depends_on": step.depends_on,
                "status": execution[
                    "status"
                ],
                "result": execution[
                    "result"
                ],
                "error": execution[
                    "error"
                ],
            }

        # ====================================================
        # Verificar si todas las herramientas fallaron
        # ====================================================

        failed_steps = [
            step_result
            for step_result in step_results.values()
            if step_result.get("status") == "failed"
        ]

        successful_steps = [
            step_result
            for step_result in step_results.values()
            if step_result.get("status") == "success"
        ]

        if (
            step_results
            and not successful_steps
        ):

            errors = [
                step_result["error"]
                for step_result in failed_steps
                if step_result.get("error")
            ]

            error_types = {
                error["type"]
                for error in errors
            }

            if "timeout" in error_types:
                overall_error_type = "timeout"

            elif "external_service_error" in error_types:
                overall_error_type = "external_service_error"

            else:
                overall_error_type = "tool_execution_error"

            return {
                "question": question,
                "plan": plan.model_dump(),
                "validation": validation,
                "steps": step_results,
                "answer": None,
                "sources": [],
                "evidence_sufficient": None,
                "status": "failed",
                "error": {
                    "type": overall_error_type,
                    "message": (
                        "No fue posible completar la consulta "
                        "porque fallaron todas las herramientas "
                        "requeridas."
                    ),
                    "details": errors,
                },
            }

        logger.warning("[ORCH] Iniciando Synthesis...")

        synthesis_start = time.perf_counter()

        synthesis = self.synthesis_service.synthesize(
            question=question,
            step_results=step_results,
        )

        logger.warning(
            "[ORCH] Synthesis terminó en %.2fs",
            time.perf_counter() - synthesis_start,
        )

        logger.warning(
            "[ORCH] Consulta completa en %.2fs",
            time.perf_counter() - start_time,
        )
            
        return {
            "question": question,
            "plan": plan.model_dump(),
            "steps": step_results,
            "answer": synthesis.answer,
            "sources": [
                source.model_dump()
                for source in synthesis.sources
            ],
            "evidence_sufficient": synthesis.evidence_sufficient,
            "status": "success",
            "error": None,
        }

    def _classify_step_error(
        self,
        error: Exception,
    ) -> dict:
        """
        Convierte excepciones internas en errores controlados
        que posteriormente podrán exponerse mediante la API.
        """

        # ====================================================
        # 1. Errores externos de Monday
        # ====================================================

        if isinstance(
            error,
            MondayExternalError,
        ):

            if (
                error.error_type
                == "timeout"
            ):
                error_type = "timeout"

            else:
                error_type = (
                    "external_service_error"
                )

            return {
                "type": error_type,
                "message": str(error),
                "retryable": error.retryable,
                "service": "monday",
                "status_code":
                    error.status_code,
            }

        # ====================================================
        # 2. Errores externos de Confluence
        # ====================================================

        if isinstance(
            error,
            ConfluenceExternalError,
        ):

            return {
                "type":
                    "external_service_error",
                "message": str(error),
                "retryable": error.retryable,
                "service": "confluence",
                "status_code":
                    error.status_code,
            }

        # ====================================================
        # 3. Cualquier otro fallo interno de herramienta
        # ====================================================

        return {
            "type": "tool_execution_error",
            "message": str(error),
            "retryable": False,
            "service": None,
            "status_code": None,
        }

    def _execute_step_safely(
        self,
        step,
        dependency_context: str | None,
        board_id: str | None = None,
    ) -> dict:
        """
        Ejecuta un step aislando sus fallos para impedir que
        una herramienta interrumpa toda la consulta.
        """

        try:

            result = self._execute_step(
                step=step,
                dependency_context=dependency_context,
                board_id=board_id,
            )

            return {
                "status": "success",
                "result": result,
                "error": None,
            }

        except Exception as error:

            return {
                "status": "failed",
                "result": None,
                "error":
                    self._classify_step_error(
                        error
                    ),
            }
        
    def _execute_step(
        self,
        step,
        dependency_context: str | None,
        board_id: str | None = None,
    ):

        if step.tool == "rag_search":

            return self._execute_rag(
                step
            )

        if step.tool == "monday_search":

            return self._execute_monday(
                step,
                board_id=board_id,
            )

        if step.tool == "sql_query":

            return self._execute_sql(
                step=step,
                dependency_context=dependency_context,
            )

        raise ValueError(
            f"Herramienta no soportada: "
            f"{step.tool}"
        )

    def _execute_rag(
        self,
        step,
    ):

        return self.rag_service.search(
            query=step.query,
            top_k=5,
            domain=step.domain,
        )

    def _execute_monday(
        self,
        step,
        board_id: str | None = None,
    ):

        return self.monday_service.search(
            query=step.query,
            project=step.domain,
            status=step.status,
            priority=step.priority,
            group=step.group,
            top_k=5,
            board_id=board_id,
        )

    def _execute_sql(
        self,
        step,
        dependency_context: str | None,
    ):

        return self.sql_service.ask(
            question=step.query,
            domain=step.domain,
            dependency_context=dependency_context,
        )

    def _build_dependency_context(
        self,
        step,
        step_results: dict,
    ) -> str | None:

        if not step.depends_on:
            return None

        dependencies = []

        for dependency_id in step.depends_on:

            if dependency_id not in step_results:
                raise ValueError(
                    f"El paso {step.step_id} depende de "
                    f"{dependency_id}, pero dicho paso "
                    f"todavía no fue ejecutado."
                )

            dependency = (
                step_results[
                    dependency_id
                ]
            )

            dependencies.append(
                {
                    "step_id": dependency[
                        "step_id"
                    ],
                    "tool": dependency[
                        "tool"
                    ],
                    "domain": dependency[
                        "domain"
                    ],
                    "query": dependency[
                        "query"
                    ],
                    "status": dependency.get(
                        "status",
                        "success",
                    ),
                    "result": dependency.get(
                        "result"
                    ),
                    "error": dependency.get(
                        "error"
                    ),
                }
            )

        return json.dumps(
            dependencies,
            ensure_ascii=False,
            default=str,
            indent=2,
        )

    def _build_validation_message(
        self,
        issues: list[dict],
    ) -> str:

        messages = []

        for issue in issues:

            issue_type = issue.get("type")
            domain = issue.get("domain")
            capability = issue.get("capability")
            message = issue.get("message")

            # Proyecto completamente desconocido
            if issue_type == "unknown_project":

                messages.append(
                    f"No se encontró el proyecto "
                    f"'{domain}' en las fuentes "
                    f"actualmente disponibles."
                )

                continue

            # El proyecto existe, pero falta una capacidad
            if issue_type == "missing_capability":

                if capability == "postgresql":

                    messages.append(
                        f"El proyecto '{domain}' fue detectado, "
                        f"pero no tiene configurada una fuente "
                        f"PostgreSQL en el catálogo semántico. "
                        f"Si las tablas del proyecto ya existen "
                        f"en la base de datos, es necesario "
                        f"incorporarlas manualmente al Schema "
                        f"Registry antes de poder consultar sus "
                        f"datos operacionales."
                    )

                    continue

                if capability == "confluence":

                    messages.append(
                        f"El proyecto '{domain}' fue detectado, "
                        f"pero actualmente no se encontró una "
                        f"fuente documental de Confluence "
                        f"disponible para este proyecto."
                    )

                    continue

                if capability == "monday":

                    messages.append(
                        f"El proyecto '{domain}' fue detectado, "
                        f"pero actualmente no tiene un board "
                        f"de Monday disponible."
                    )

                    continue

            # Fallback
            if message:
                messages.append(
                    message
                )

        return "\n\n".join(
            messages
        )