import json
import re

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
    SynthesisEvidenceError,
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

from backend.app.services.monday_semantic_context_service import (
    MondaySemanticContextService,
)
from backend.app.services.monday_plan_filter_service import (
    resolve_monday_plan_filters,
)

from backend.app.services.monday_pending_payload_service import (
    build_monday_pending_payload,
)

from backend.app.repositories.monday_pending_queries_repository import (
    create_pending_query,
)

from backend.app.models.planner_models import QueryPlan

from backend.app.services.monday_confirmed_execution_service import (
    execute_confirmed_monday_query,
)

from backend.app.services.monday_confirmation_scope_service import (
    build_step_confirmations,
)

from backend.app.services.conversation_context_service import (
    load_conversation_context,
    save_conversation_turn,
)

from backend.app.services.analysis_state_service import (
    AnalysisStateService,
    bind_analysis_criteria,
    remember_documentation,
    build_documentary_context,
)

from backend.app.services.performance_service import measure_stage

from backend.app.services.schema_registry_service import (
    schema_snapshot_scope,
)

import logging
import time

logger = logging.getLogger(__name__)

def public_failed_query(step_result, plan, question):
    """Descripción pública sin el contexto interno que se adjunta al paso SQL."""
    planned = next((item for item in plan.steps
                    if item.step_id == step_result.get("step_id")), None)
    fragment = getattr(planned, "user_fragment", None)
    if fragment and fragment in question:
        return fragment
    raw = step_result.get("query") or question or "La consulta solicitada a esta fuente"
    return raw.split("\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:", 1)[0].strip()


def normalize_user_fragment(value, question):
    fragment = (value or "").strip()

    # Conservar el texto si ya coincide literalmente.
    if fragment and fragment in question:
        return fragment

    # Admitir interrogación envolvente añadida por el modelo.
    candidate = (
        fragment
        .removeprefix("¿")
        .removesuffix("?")
        .strip()
    )

    # El contenido interior debe seguir siendo literal.
    if candidate and candidate in question:
        return candidate

    # El Planner puede capitalizar una subpregunta al separarla. Se admite
    # solo esa diferencia y se restaura el tramo exacto de la pregunta original:
    # no se introducen palabras, filtros, cambios de acentos ni paráfrasis.
    if candidate:
        import re
        matches = list(re.finditer(re.escape(candidate), question, re.IGNORECASE))
        original_spans = {match.group(0) for match in matches}
        if len(original_spans) == 1:
            return matches[0].group(0)

    raise ValueError(
        "Falta un fragmento literal de la solicitud SQL."
    )

from backend.app.services.conversation_clarification_service import (
    clarification_result, latest_pending, last_analysis, ScopeClarificationRequired,
    resolve_clarification_reply,
)
from backend.app.services.planner_service import prepare_planner_context


class OrchestratorService:

    def __init__(self):
        self.planner = PlannerService()
        self.analysis_state_service = AnalysisStateService(
            self.planner.client,
            self.planner.model,
        )
        self.rag_service = RAGService()
        self.monday_service = MondayService()
        self.sql_service = SQLService()
        self.synthesis_service = SynthesisService()
        self.plan_validator = PlanValidatorService()
        self.project_catalog_service = ProjectCatalogService()

    @measure_stage("request.total")
    @schema_snapshot_scope
    def ask(
        self,
        question: str,
        conversation_id: str | None = None,
        clarification_id: str | None = None,
        clarification_option_id: str | None = None,
    ) -> dict:
        original_user_question = question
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

        # Recuperar el plan y la metadata de Monday
        # obtenidos durante esta misma solicitud.
        try:
            conversation_context = load_conversation_context(
                conversation_id
            )
        except Exception:
            logger.exception(
                "[CONTEXT] No se pudo leer el historial."
            )

            conversation_context = {
                "status": "unavailable",
                "turns": [],
            }

        question, immediate_result = resolve_clarification_reply(
            question, conversation_context, clarification_id, clarification_option_id,
        )
        if immediate_result is not None:
            self._remember_turn(conversation_id, immediate_result)
            return immediate_result

        plan, monday_metadata = self.planner.plan_with_metadata(
            question,
            catalog=catalog,
            conversation_context=conversation_context,
        )

        logger.warning(
            "[ORCH] Planner terminó en %.2fs. Status=%s",
            time.perf_counter() - planner_start,
            plan.status,
        )

        logger.warning(
            "[ORCH] Plan generado: %s",
            plan.model_dump_json(),
        )

        if plan.status == "ready":
            try:
                plan = self._normalize_plan_identity(plan)
            except ValueError as exc:
                result = {
                    "question": original_user_question,
                    "resolved_question": question,
                    "status": "failed", "answer": None,
                    "sources": [], "evidence_sufficient": None,
                    "plan": plan.model_dump(), "steps": {},
                    "error": {
                        "type": "plan_validation_error",
                        "message": str(exc), "retryable": False,
                    },
                    "analysis_state": last_analysis(conversation_context),
                    "pending_clarification": None,
                }
                self._remember_turn(conversation_id, result)
                return result

        if plan.status == "clarification_required":
            result = clarification_result(
                original_user_question, plan, conversation_context,
                prepare_planner_context(conversation_context),
            )
            self._remember_turn(conversation_id, result)
            return result

        original_question = original_user_question
        if plan.status == "ready" and latest_pending(conversation_context):
            if not plan.resolved_question or not plan.resolved_question.strip():
                pending = latest_pending(conversation_context)
                retry_plan = plan.model_copy(update={
                    "status": "clarification_required", "steps": [],
                    "message": "Necesito precisar tu elección antes de consultar.",
                    "clarification_options": pending["options"],
                })
                result = clarification_result(
                    question, retry_plan, conversation_context,
                    prepare_planner_context(conversation_context),
                )
                self._remember_turn(conversation_id, result)
                return result
        if plan.status == "ready" and plan.resolved_question:
            if latest_pending(conversation_context):
                question = plan.resolved_question.strip()
                # Tras una aclaración, la pregunta resuelta ya es la base de
                # ejecución. Si todo el plan es una sola consulta SQL, esa
                # pregunta completa delimita su fragmento sin adivinar una
                # partición. No aplicar a planes compuestos ni reemplazar un
                # fragmento no vacío: deben seguir pasando su validación literal.
                if len(plan.steps) == 1:
                    sql_step = plan.steps[0]
                    if (
                        sql_step.tool == "sql_query"
                        and not (sql_step.user_fragment or "").strip()
                    ):
                        sql_step.user_fragment = question
                        logger.warning(
                            "[CONTEXT] Fragmento SQL ausente: usando la pregunta "
                            "resuelta de la aclaración para el único paso."
                        )
            else:
                # Sin aclaración pendiente, la petición literal es la autoridad.
                # Una paráfrasis del modelo puede omitir criterios heredados y
                # nunca debe sustituir el texto usado para validar fragmentos.
                logger.warning(
                    "[CONTEXT] resolved_question ignorada: no hay aclaración pendiente."
                )
                plan.resolved_question = None

        if plan.status == "missing_capability":
            result = {
                "question": question,
                "status": "missing_capability",
                "plan": plan.model_dump(),
                "steps": {},
                "answer": plan.message,
                "sources": [],
                "evidence_sufficient": None,
                "error": None,
            }

            result["analysis_state"] = last_analysis(conversation_context)
            result["pending_clarification"] = None
            self._remember_turn(conversation_id, result)
            return result

        try:
            analysis_state = self._prepare_sql_steps(
                question, plan, conversation_context, catalog,
            )
        except ScopeClarificationRequired as exc:
            clarification_plan = plan.model_copy(update={
                "status": "clarification_required", "steps": [],
                "message": str(exc), "clarification_options": [],
                "resolved_question": question,
            })
            result = clarification_result(
                original_question, clarification_plan, conversation_context,
                prepare_planner_context(conversation_context),
            )
            self._remember_turn(conversation_id, result)
            return result

        logger.warning(
            "[ANALYSIS STATE] %s",
            json.dumps(analysis_state, ensure_ascii=False),
        )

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

            result = {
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

            result["question"] = original_question
            result["resolved_question"] = question
            result["analysis_state"] = last_analysis(conversation_context)
            result["pending_clarification"] = None
            self._remember_turn(conversation_id, result)
            return result

        # ====================================================
        # Detectar filtros Monday que requieren confirmación.
        # Esta revisión ocurre ANTES de ejecutar herramientas.
        # ====================================================
        # Contextos semánticos válidos solo para esta solicitud.
        monday_contexts = {}
        confirmation_steps = []

        for step in plan.steps:

            if step.tool != "monday_search" or not step.filters:
                continue

            project = catalog.get(step.domain)

            if project is None:
                continue

            board_id = project["monday"]["board_id"]

            # Construir el contexto semántico utilizando la metadata
            # que el Planner ya recuperó de Monday.
            technical_metadata = monday_metadata.get(step.domain)

            if technical_metadata is None:
                raise ValueError(
                    "No se dispone de metadata actual de Monday "
                    f"para el proyecto '{step.domain}'."
                )

            if str(technical_metadata["board_id"]) != str(board_id):
                raise ValueError(
                    "La metadata de Monday no corresponde "
                    "al tablero del catálogo."
                )

            context = (
                MondaySemanticContextService()
                .get_project_context(
                    project=step.domain,
                    technical_metadata=technical_metadata,
                )
            )
            monday_contexts[(step.domain, str(board_id))] = context
            # Verificar que el tablero coincida con el catálogo.
            if str(context["board_id"]) != str(board_id):
                raise ValueError(
                    "El tablero de Monday no coincide "
                    "con el catálogo del proyecto."
                )

            resolution = resolve_monday_plan_filters(
                context=context,
                filters=step.filters,
            )

            if resolution["status"] == "clarification_required":

                # El endpoint ya genera un conversation_id,
                # pero mantenemos una validación defensiva.
                if not conversation_id:
                    raise ValueError(
                        "Se requiere conversation_id "
                        "para crear una confirmación."
                    )

                payload = build_monday_pending_payload(
                    original_plan=plan.model_dump(),
                    filter_result=resolution,
                    context=context,
                )["query_plan"]

                confirmation_steps.append({
                    "step_id": step.step_id,
                    "project": step.domain,
                    "board_id": str(board_id),
                    "resolved_filters": payload["resolved_filters"],
                    "unresolved_filters": payload["unresolved_filters"],
                })

            # Las consultas con filtros estructurados
            # que aún no tienen ejecución integrada
            # permanecen bloqueadas en _execute_monday().

        if confirmation_steps:
            first = confirmation_steps[0]

            request_id = create_pending_query(
                conversation_id=conversation_id,
                project_domain=first["project"],
                board_id=first["board_id"],
                original_question=question,
                proposed_selection={
                    "query_plan": {
                        "original_plan": plan.model_dump(),
                        "analysis_state": analysis_state,
                        "user_question": original_question,
                        "confirmation_steps": confirmation_steps,
                    }
                },
            )

            result = {
                "question": original_question,
                "status": "confirmation_required",
                "answer": (
                    "Necesito que confirmes qué valores "
                    "deseas incluir en la consulta."
                ),
                "sources": [],
                "evidence_sufficient": None,
                "error": None,
                "conversation_id": conversation_id,
                "request_id": request_id,
                "project": first["project"],
            }
        
            result["resolved_question"] = question
            result["analysis_state"] = analysis_state
            result["plan"] = plan.model_dump()
            result["steps"] = {}
            result["pending_clarification"] = None
            self._remember_turn(conversation_id, result)
            return result

        # Continúa aquí el flujo original del orquestador.

        result = self._execute_validated_plan(
            question=question,
            plan=plan,
            catalog=catalog,
            validation=validation,
            monday_contexts=monday_contexts,
            start_time=start_time,
        )

        result["analysis_state"] = analysis_state
        result["resolved_question"] = question
        result["question"] = original_question
        result["pending_clarification"] = None

        self._remember_turn(
            conversation_id,
            result,
        )

        return result

    @staticmethod
    def _normalize_plan_identity(plan):
        """Normalizar solo repeticiones exactas; no adivinar dependencias/IDs."""
        normalized = plan.model_copy(deep=True)
        unique = {}
        steps = []
        for step in normalized.steps:
            if not step.step_id.strip():
                raise ValueError("El plan contiene un identificador de paso vacío.")
            snapshot = step.model_dump(mode="json")
            if step.step_id in unique:
                if snapshot != unique[step.step_id]:
                    raise ValueError(
                        "El plan contiene pasos distintos con el mismo identificador. "
                        "No se preparó ni ejecutó ninguna consulta."
                    )
                continue
            unique[step.step_id] = snapshot
            steps.append(step)
        seen = set()
        for step in steps:
            if any(dependency not in seen for dependency in step.depends_on):
                raise ValueError(
                    "El plan contiene dependencias ausentes, circulares o fuera de orden. "
                    "No se preparó ni ejecutó ninguna consulta."
                )
            seen.add(step.step_id)
        normalized.steps = steps
        if len(steps) == len(plan.steps):
            # Mantener el flujo existente de preparación para planes sin copias.
            return plan
        if len(steps) != len(plan.steps):
            logger.warning(
                "[PLAN] Copias exactas eliminadas antes de preparar: %s",
                len(plan.steps) - len(steps),
            )
        return normalized

    @measure_stage("state.prepare_total")
    def _prepare_sql_steps(
        self,
        question,
        plan,
        context,
        catalog,
    ):
        turns = context.get("turns", [])
        previous = (
            turns[-1].get("analysis_state") if turns else None
        ) or {}

        prepared = []
        used_ids = set()

        for step in plan.steps:
            # Solo el backend puede marcar estos errores.
            step.preparation_error = None

            if step.tool != "sql_query":
                step.analysis_scope_id = None
                continue

            try:
                fragment = normalize_user_fragment(
                    step.user_fragment,
                    question,
                )

                step.user_fragment = fragment

                if step.domain not in catalog:
                    raise ValueError(
                        "El proyecto SQL no está disponible."
                    )

                prior_scopes = [
                    scope
                    for scope in previous.get("scopes", [])
                    if scope["domain"] == step.domain
                ]

                local_previous = {
                    **previous,
                    "scopes": prior_scopes,
                    "execute_scope_ids": [
                        scope["scope_id"]
                        for scope in prior_scopes
                        if scope["scope_id"] in previous.get(
                            "execute_scope_ids", []
                        )
                    ],
                }

                # Conservar criterios y evidencia anteriores,
                # sin reenviar preguntas compuestas históricas.
                local_context = {
                    "turns": [
                        {"analysis_state": local_previous}
                    ] if prior_scopes else [],
                    "documentary_context": build_documentary_context(
                        step, plan,
                        prepare_planner_context(context).get("recent_successful_focus"),
                    ),
                }

                # Solo una selección SQL inequívoca del turno actual puede
                # imponer conservación; no extenderla a planes compuestos.
                policy = context.get("sql_selection_policy") or {}
                if (
                    len(plan.steps) == 1 and len(prior_scopes) == 1
                    and policy.get("intent") == "same_selection"
                    and policy.get("question") == question
                    and policy.get("scope_id") == prior_scopes[0]["scope_id"]
                    and policy.get("domain") == step.domain
                    and policy.get("entity") == prior_scopes[0]["entity"]
                    and previous.get("execute_scope_ids") == [policy["scope_id"]]
                ):
                    local_context["selection_policy"] = {**policy, "question": fragment}

                candidate = self.analysis_state_service.resolve(
                    fragment,
                    local_context,
                    {step.domain: catalog[step.domain]},
                )

                selected = candidate.get(
                    "execute_scope_ids", []
                )

                if len(selected) != 1:
                    raise ValueError(
                        "Este paso necesita exactamente una "
                        "población SQL; separa las poblaciones "
                        "en pasos independientes."
                    )

                scope_id = selected[0]

                if scope_id in used_ids:
                    raise ValueError(
                        "Dos pasos SQL seleccionaron "
                        "el mismo ámbito."
                    )

                # Validar una copia antes de modificar el plan.
                local_step = step.model_copy(deep=True)
                local_step.analysis_scope_id = scope_id

                # La base del paso SQL es la petición literal,
                # no una reformulación que pueda añadir filtros.
                local_step.query = fragment

                local_plan = plan.model_copy(deep=True)
                local_plan.steps = [
                    (
                        local_step
                        if item.step_id == step.step_id
                        else item.model_copy(deep=True)
                    )
                    for item in plan.steps
                    if (
                        item.tool != "sql_query"
                        or item.step_id == step.step_id
                    )
                ]

                bind_analysis_criteria(
                    local_plan,
                    candidate,
                )

                step.analysis_scope_id = scope_id
                step.query = local_step.query

                used_ids.add(scope_id)
                prepared.append(candidate)

            except ScopeClarificationRequired:
                raise
            except ValueError as exc:
                step.analysis_scope_id = None
                step.preparation_error = str(exc)

                logger.warning(
                    "[ANALYSIS STATE] Step=%s no preparado: %s",
                    step.step_id,
                    exc,
                )

        if not prepared:
            return {
                **previous,
                "execute_scope_ids": [],
            }

        follow_up = any(
            state.get("request_mode") == "follow_up"
            for state in prepared
        )

        scopes = {
            scope["scope_id"]: scope
            for scope in (
                previous.get("scopes", [])
                if follow_up else []
            )
        }

        for state in prepared:
            for scope in state["scopes"]:
                if scope["scope_id"] in state["execute_scope_ids"]:
                    scopes[scope["scope_id"]] = scope

        return {
            "request_mode": (
                "follow_up" if follow_up else "new"
            ),
            "scopes": list(scopes.values()),
            "execute_scope_ids": [
                scope_id
                for state in prepared
                for scope_id in state["execute_scope_ids"]
            ],
        }

    @measure_stage("conversation.save_total")
    def _remember_turn(
        self,
        conversation_id: str | None,
        result: dict,
        confirmed_selection: dict | None = None,
    ) -> None:
        try:
            remember_documentation(result)
            save_conversation_turn(
                conversation_id,
                result,
                confirmed_selection,
            )
        except Exception:
            logger.exception(
                "[CONTEXT] No se pudo guardar el turno."
            )

            result["answer"] = (
                result.get("answer") or ""
            ) + (
                "\n\nNo fue posible guardar el contexto "
                "de esta consulta. Para un seguimiento, "
                "incluye de nuevo el proyecto y los criterios."
            )

    def _execute_validated_plan(
        self,
        question: str,
        plan: QueryPlan,
        catalog: dict,
        validation: dict,
        monday_contexts: dict,
        start_time: float,
        confirmed_query: dict | None = None,
        confirmed_steps: dict | None = None,
    ) -> dict:

        # 3. Aquí almacenaremos los resultados
        #    de cada step_id.
        step_results = {}

        # 4. Ejecutar los pasos en el orden
        #    definido por el Planner.
        for step in plan.steps:
            blocked_dependencies = [
                dependency_id
                for dependency_id in step.depends_on
                if step_results.get(dependency_id, {}).get("status")
                != "success"
            ]

            if blocked_dependencies:
                step_results[step.step_id] = {
                    "step_id": step.step_id,
                    "tool": step.tool,
                    "domain": step.domain,
                    "query": step.query,
                    "depends_on": step.depends_on,
                    "status": "skipped",
                    "result": None,
                    "error": {
                        "type": "dependency_failed",
                        "message": (
                            "No se ejecutó esta consulta porque necesita "
                            "el resultado de una consulta previa que "
                            "no pudo completarse."
                        ),
                        "retryable": False,
                        "dependency_step_ids": blocked_dependencies,
                    },
                }

                logger.warning(
                    "[ORCH] Step=%s omitido. Dependencias no disponibles=%s",
                    step.step_id,
                    blocked_dependencies,
                )
                continue
        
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
                monday_context=(
                    monday_contexts.get((step.domain, str(board_id)))
                    if step.tool == "monday_search" and board_id is not None
                    else None
                ),
                confirmation=(confirmed_steps or {}).get(step.step_id),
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
            if step_result.get("status") in {"failed", "skipped"}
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
                        "porque las consultas requeridas fallaron "
                        "o no pudieron ejecutarse por sus dependencias."
                    ),
                    "details": errors,
                },
            }

        logger.warning("[ORCH] Iniciando Synthesis...")

        synthesis_start = time.perf_counter()

        synthesis_question = question

        if confirmed_query is not None:
            selection_group = confirmed_query["confirmed_selection"]
            selections = selection_group.get("selections")

            # Compatibilidad con confirmaciones anteriores.
            if selections is None:
                selections = [selection_group]

            synthesis_question += (
                "\n\nAclaraciones explícitas del usuario para esta consulta: "
                + json.dumps(
                    [
                        {
                            "step_id": selection.get("step_id"),
                            "project": selection.get("project"),
                            "board_id": selection.get("board_id"),
                            "column_name": selection["column_name"],
                            "label_names": selection["label_names"],
                            "requested_term": selection["requested_term"],
                        }
                        for selection in selections
                    ],
                    ensure_ascii=False,
                )
                + ". Aplicar AND entre columnas y OR entre opciones "
                "de una misma columna. Estas selecciones solo se "
                "aplican a la consulta actual."
            )

        synthesis_steps = step_results
        partial_errors = []

        if failed_steps:
            # La síntesis parcial solo recibe pasos exitosos.
            synthesis_steps = {
                key: value
                for key, value in step_results.items()
                if value.get("status") == "success"
            }

            context = {
                "available_queries": [
                    step.model_dump()
                    for step in plan.steps
                    if step.step_id in synthesis_steps
                ]
            }

            if confirmed_query is not None:
                context["confirmed_selection"] = (
                    confirmed_query["confirmed_selection"]
                )

            # No enviar la pregunta completa: contiene consultas
            # fallidas que no deben responderse con otras fuentes.
            synthesis_question = (
                "Responde únicamente las consultas disponibles "
                "del siguiente JSON usando sus evidencias. "
                "Para Monday incluye el número de tareas y sus "
                "nombres. No completes otras partes de la pregunta "
                "ni deduzcas datos operacionales a partir de tareas. "
                "El sistema añadirá por separado los avisos sobre "
                "consultas fallidas.\n"
                + json.dumps(context, ensure_ascii=False)
            )

            tool_labels = {
                "monday_search": "Monday",
                "sql_query": "PostgreSQL",
                "rag_search": "Confluence / RAG",
            }

            reason_labels = {
                "sql_compilation_error": (
                    "No se pudo compilar una consulta que conserve todos los "
                    "criterios y su respaldo documental."
                ),
                "timeout": (
                    "Se agotó el tiempo de espera."
                ),
                "external_service_error": (
                    "El servicio externo devolvió un error "
                    "al consultar la fuente."
                ),
                "tool_execution_error": (
                    "Ocurrió un error al ejecutar la consulta. "
                    "No se pudo determinar una causa más específica."
                ),
                "dependency_failed": (
                    "No se ejecutó esta consulta porque necesita "
                    "el resultado de una consulta previa que "
                    "no pudo completarse."
                ),
                "analysis_preparation_failed": (
                    "No pude determinar con seguridad "
                    "la población y los criterios de esta consulta."
                ),
            }

            for step_result in failed_steps:
                failure = step_result.get("error") or {}
                tool = step_result["tool"]

                partial_errors.append({
                    "step_id": step_result["step_id"],
                    "tool": tool,
                    "source": tool_labels.get(tool, tool),
                    "domain": step_result.get("domain"),
                    "query": public_failed_query(step_result, plan, question),
                    "type": failure.get(
                        "type",
                        "tool_execution_error",
                    ),
                    "message": reason_labels.get(
                        failure.get("type"),
                        reason_labels["tool_execution_error"],
                    ),
                    "retryable": failure.get("retryable", False),
                })

        try:
            synthesis = self.synthesis_service.synthesize(
                question=synthesis_question,
                step_results=synthesis_steps,
            )
        except SynthesisEvidenceError:
            logger.warning("[ORCH] Síntesis rechazada tras corregir referencias.")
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
                    "type": "synthesis_validation_error",
                    "message": (
                        "No fue posible validar las referencias de la respuesta. "
                        "Intenta nuevamente."
                    ),
                    "details": [],
                },
            }

        answer = synthesis.answer
        evidence_sufficient = synthesis.evidence_sufficient
        response_error = None

        if partial_errors:
            notes = []

            step_ids_pattern = (
                r"(?<!\w)(?:"
                + "|".join(
                    re.escape(step.step_id)
                    for step in plan.steps
                )
                + r")(?!\w)"
            )

            for failure in partial_errors:
                pending_query = (
                    failure["query"]
                    or "La consulta solicitada a esta fuente"
                )

                pending_query = re.sub(
                    step_ids_pattern,
                    "una consulta previa",
                    pending_query,
                )

                project_note = (
                    f" · Proyecto: {failure['domain']}"
                    if failure.get("domain")
                    else ""
                )

                notes.append(
                    f"**{failure['source']}{project_note}**\n\n"
                    f"- **Consulta pendiente:** {pending_query}\n"
                    f"- **Motivo:** {failure['message']}"
                )

            answer += (
                "\n\n---\n\n"
                "**Información pendiente**\n\n"
                "No fue posible obtener la siguiente información. "
                "Los resultados anteriores corresponden a las "
                "consultas que sí pudieron completarse.\n\n"
                + "\n\n".join(notes)
            )

            evidence_sufficient = False

            response_error = {
                "type": "partial_tool_failure",
                "message": (
                    "La respuesta es parcial porque fallaron "
                    "algunas consultas."
                ),
                "details": partial_errors,
            }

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
            "answer": answer,
            "sources": [
                source.model_dump()
                for source in synthesis.sources
            ],
            "evidence_sufficient": evidence_sufficient,
            "status": "success",
            "error": response_error,
        }

    @schema_snapshot_scope
    def resume_confirmed_query(
        self,
        confirmation: dict,
        conversation_id: str,
    ) -> dict:
        start_time = time.perf_counter()

        if confirmation.get("status") != "confirmed":
            raise ValueError(
                "La consulta todavía no está confirmada."
            )

        query_plan = confirmation.get("query_plan")

        if (
            not isinstance(query_plan, dict)
            or not isinstance(query_plan.get("original_plan"), dict)
        ):
            raise ValueError(
                "La confirmación no contiene un plan válido."
            )

        plan = QueryPlan.model_validate(
            query_plan["original_plan"]
        )

        if plan.status != "ready" or not plan.steps:
            raise ValueError(
                "El plan guardado no está listo para ejecutarse."
            )

        seen = set()

        for step in plan.steps:
            if step.step_id in seen or any(
                dependency not in seen
                for dependency in step.depends_on
            ):
                raise ValueError(
                    "El orden o los identificadores del plan son inválidos."
                )

            seen.add(step.step_id)

        confirmed_steps = build_step_confirmations(confirmation)

        targets = {
            step.step_id: step
            for step in plan.steps
        }

        for step_id, selected in confirmed_steps.items():
            target = targets.get(step_id)

            if (
                target is None
                or target.tool != "monday_search"
                or target.domain != selected["project"]
                or not target.filters
            ):
                raise ValueError(
                    "Una confirmación no corresponde "
                    "al paso de Monday indicado."
                )

        catalog = self.project_catalog_service.get_catalog()

        validation = self.plan_validator.validate(
            plan,
            catalog=catalog,
        )

        if not validation["valid"]:
            raise ValueError(
                self._build_validation_message(
                    validation["issues"]
                )
            )

        for selected in confirmed_steps.values():
            board_id = catalog[
                selected["project"]
            ]["monday"]["board_id"]

            if str(board_id) != selected["board_id"]:
                raise ValueError(
                    "El tablero del proyecto cambió "
                    "desde la confirmación."
                )

        logger.warning(
            "[ORCH] Reanudando plan guardado. Pasos confirmados=%s",
            list(confirmed_steps),
        )

        result = self._execute_validated_plan(
            question=confirmation["original_question"],
            plan=plan,
            catalog=catalog,
            validation=validation,
            monday_contexts={},
            start_time=start_time,
            confirmed_query=confirmation,
            confirmed_steps=confirmed_steps,
        )

        result["analysis_state"] = query_plan.get(
            "analysis_state"
        )
        result["resolved_question"] = confirmation["original_question"]
        result["question"] = query_plan.get("user_question") or confirmation["original_question"]
        result["pending_clarification"] = None

        self._remember_turn(
            conversation_id,
            result,
            confirmation.get("confirmed_selection"),
        )

        steps = result.get("steps", {})
        monday_results = []

        for step in plan.steps:
            if step.tool != "monday_search":
                continue

            execution = steps.get(step.step_id, {})
            data = execution.get("result") or {}

            monday_results.append({
                "step_id": step.step_id,
                "project": step.domain,
                "board_id": str(
                    catalog[step.domain]["monday"]["board_id"]
                ),
                "status": execution.get("status"),
                "count": data.get("count"),
                "items": data.get("items", []),
                "filters": data.get("filters", []),
            })

        # Los campos planos se conservan para consultas de un paso.
        # Con varios pasos, los resultados se consultan por separado.
        single = (
            monday_results[0]
            if len(monday_results) == 1
            else {}
        )

        evidence_sufficient = result["evidence_sufficient"]

        if result["status"] == "success" and any(
            step.get("status") in {"failed", "skipped"}
            for step in steps.values()
        ):
            evidence_sufficient = False

        return {
            "question": confirmation["original_question"],
            "status": result["status"],
            "answer": result["answer"],
            "sources": result["sources"],
            "evidence_sufficient": evidence_sufficient,
            "error": result["error"],
            "conversation_id": conversation_id,
            "request_id": confirmation["request_id"],
            "project": confirmation["project"],
            "projects": list(dict.fromkeys(
                item["project"]
                for item in monday_results
            )),
            "original_question": confirmation["original_question"],
            "count": single.get("count"),
            "items": single.get("items", []),
            "filters": single.get("filters", []),
            "monday_results": monday_results,
        }
    
    def _classify_step_error(
        self,
        error: Exception,
    ) -> dict:
        """
        Convierte excepciones internas en errores controlados
        que posteriormente podrán exponerse mediante la API.
        """

        from backend.app.services.structured_sql_service import SQLCompilationError
        if isinstance(error, SQLCompilationError):
            return {
                "type": "sql_compilation_error",
                "message": "No se pudo compilar una consulta que conserve todos los criterios y su respaldo documental.",
                "retryable": False,
                "service": "postgresql",
                "status_code": None,
            }

        from backend.app.services.openai_error_service import classify_openai_error
        provider_error = classify_openai_error(error)
        if provider_error is not None:
            return provider_error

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
        monday_context: dict | None = None,
        confirmation: dict | None = None,
    ) -> dict:
        """
        Ejecuta un paso y conserva los fallos como
        información de ejecución para la síntesis.
        """
        if step.preparation_error:
            return {
                "status": "failed",
                "result": None,
                "error": {
                    "type": "analysis_preparation_failed",
                    "message": step.preparation_error,
                    "retryable": False,
                },
            }

        try:
            if confirmation is not None:
                result = execute_confirmed_monday_query(
                    confirmation
                )

                # Conservar el contexto para las fuentes.
                result = {
                    **result,
                    "source": "monday",
                    "board_id": confirmation["board_id"],
                }
            else:
                result = self._execute_step(
                    step=step,
                    dependency_context=dependency_context,
                    board_id=board_id,
                    monday_context=monday_context,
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
                "error": self._classify_step_error(error),
            }
        
    def _execute_step(
        self,
        step,
        dependency_context: str | None,
        board_id: str | None = None,
        monday_context: dict | None = None,
    ):

        if step.tool == "rag_search":

            return self._execute_rag(
                step
            )

        if step.tool == "monday_search":

            return self._execute_monday(
                step,
                board_id=board_id,
                monday_context=monday_context,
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
        monday_context: dict | None = None,
    ):
        # Protección temporal:
        # El buscador antiguo no interpreta los filtros
        # estructurados generados por el Planner.
        #
        # Hasta integrar la resolución semántica,
        # bloqueamos estas consultas para evitar
        # resultados incorrectos o incompletos.
        
        if step.filters:
            # Obtener metadata y reglas semánticas del proyecto.
            # Reutilizar el contexto validado durante esta solicitud.
            # Si no existe, conservar el comportamiento anterior.
            context = monday_context

            if context is None:
                context = (
                    MondaySemanticContextService()
                    .get_project_context(step.domain)
                )

            # Verificar que estamos trabajando con el tablero
            # que identificó el catálogo del orquestador.
            if (
                board_id is None
                or str(context["board_id"]) != str(board_id)
            ):
                raise ValueError(
                    "El tablero de Monday no coincide "
                    "con el catálogo del proyecto."
                )

            # Resolver todos los filtros estructurados.
            resolution = resolve_monday_plan_filters(
                context=context,
                filters=step.filters,
            )

            
            # Ejecutar directamente cuando TODOS los filtros
            # estructurados hayan sido resueltos correctamente.
            if resolution["can_execute"]:

                resolved_filters = []

                for item in resolution["resolved_filters"]:
                    filter_resolution = item["resolution"]

                    resolved_filters.append({
                        "column_id": filter_resolution["column_id"],
                        "label_ids": filter_resolution["label_ids"],
                    })

                # Protección: no ejecutar una búsqueda sin filtros
                # cuando el Planner sí solicitó filtros.
                if len(resolved_filters) != len(step.filters):
                    raise ValueError(
                        "No se resolvieron todos los filtros de Monday."
                    )

                return self.monday_service.search_by_column_filters(
                    project=step.domain,
                    board_id=board_id,
                    filters=resolved_filters,
                )

            # Si existe alguna ambigüedad o configuración inválida,
            # impedir la ejecución sin filtros.
            raise ValueError(
                "La consulta requiere resolución adicional "
                f"de filtros Monday: {resolution['status']}."
            )


            # Las consultas ambiguas deben detenerse hasta
            # que el usuario confirme su interpretación.
            raise ValueError(
                "La consulta requiere resolución adicional "
                f"de filtros Monday: {resolution['status']}."
            )


        # Mantener el comportamiento anterior únicamente
        # para consultas sin filtros estructurados.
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
        logger.warning(
            "[SQL ENTRADA] step=%s domain=%s question=%s",
            step.step_id,
            step.domain,
            step.query,
        )
                
        result = self.sql_service.ask(
            question=step.query,
            domain=step.domain,
            dependency_context=dependency_context,
        )

        logger.warning(
            "[SQL DIAGNOSTICO] %s",
            json.dumps(
                {
                    "step_id": step.step_id,
                    "domain": step.domain,
                    "generated_sql": result.get("generated_sql"),
                    "sql_repaired": result.get("sql_repaired"),
                    "explanation": result.get("explanation"),
                    "columns": result.get("columns"),
                    "rows": result.get("rows"),
                },
                ensure_ascii=False,
                default=str,
            ),
        )

        return result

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

    
    def _prepare_monday_pending(
        self,
        step,
        board_id: str,
        original_plan: dict,
        monday_context: dict | None = None,
    ) -> dict:
        """
        Prepara una confirmación para filtros ambiguos de Monday.

        Conserva el plan original y los filtros resueltos.
        No ejecuta consultas ni escribe en PostgreSQL.
        """

        # Reutilizar el contexto obtenido durante esta solicitud.
        # Si no se proporciona, mantener el comportamiento anterior.
        context = monday_context

        if context is None:
            context = (
                MondaySemanticContextService()
                .get_project_context(step.domain)
            )

        # Evitar preparar una confirmación para otro tablero.
        if str(context["board_id"]) != str(board_id):
            raise ValueError(
                "El tablero de Monday no coincide "
                "con el catálogo del proyecto."
            )

        # Resolver todos los filtros del Planner.
        resolution = resolve_monday_plan_filters(
            context=context,
            filters=step.filters,
        )

        # Este método solamente prepara solicitudes
        # que necesitan aclaración del usuario.
        if resolution["status"] != "clarification_required":
            raise ValueError(
                "La consulta no requiere una aclaración "
                "compatible con este flujo."
            )

        # Construir el payload reutilizando el servicio
        # que ya validamos anteriormente.
        payload = build_monday_pending_payload(
            original_plan=original_plan,
            filter_result=resolution,
            context=context,
        )

        # Vincular la selección del usuario con un paso concreto.
        payload["query_plan"]["confirmed_step_id"] = step.step_id

        return {
            "status": "confirmation_required",
            "project": step.domain,
            "board_id": str(board_id),
            "resolution": resolution,
            "pending_payload": payload,
        }

    
    def _create_monday_pending(
        self,
        step,
        board_id: str,
        original_plan: dict,
        original_question: str,
        conversation_id: str,
        monday_context: dict | None = None,
    ) -> dict:
        """
        Prepara y guarda una consulta pendiente de Monday.

        No ejecuta la búsqueda ni modifica reglas
        semánticas permanentes.
        """

        if not conversation_id or not conversation_id.strip():
            raise ValueError(
                "Se requiere un identificador de conversación."
            )

        # Preparar la confirmación con los servicios
        # semánticos ya validados.
        prepared = self._prepare_monday_pending(
            step=step,
            board_id=board_id,
            original_plan=original_plan,
            monday_context=monday_context,
        )

        # Guardar la propuesta y el plan en PostgreSQL.
        request_id = create_pending_query(
            conversation_id=conversation_id,
            project_domain=prepared["project"],
            board_id=prepared["board_id"],
            original_question=original_question,
            proposed_selection=prepared["pending_payload"],
        )

        return {
            "status": "confirmation_required",
            "request_id": str(request_id),
            "conversation_id": conversation_id,
            "project": prepared["project"],
            "board_id": prepared["board_id"],
        }
