import json
import re

from backend.app.services.planner_service import (
    PlannerService,
)

from backend.app.services.ordering_request_service import (
    ordering_context_scope,
    remember_step_context,
    step_context_from_state,
    step_ordering_context,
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
    """Tramo exacto de la pregunta citado por el Planner.

    Política USER_TEXT: se toleran espacios, mayúsculas (si el tramo es
    único), comillas envolventes y ¿…? añadidos al separar una subpregunta;
    se devuelve el texto original, sin palabras, filtros, acentos ni
    paráfrasis nuevos.
    """
    from backend.app.services.literal_quote_service import USER_TEXT, find_literal

    fragment = find_literal(value, question, USER_TEXT)
    if fragment is None:
        raise ValueError(
            "Falta un fragmento literal de la solicitud SQL."
        )
    return fragment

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
    @ordering_context_scope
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

        # Estado de disponibilidad propio de esta solicitud: nunca se guarda
        # en atributos compartidos del servicio.
        metadata_errors = {}

        from backend.app.services.planner_service import MondayMetadataUnavailable
        try:
            plan, monday_metadata = self.planner.plan_with_metadata(
                question,
                catalog=catalog,
                conversation_context=conversation_context,
                metadata_errors=metadata_errors,
            )
        except MondayMetadataUnavailable as exc:
            from backend.app.services.project_catalog_service import source_failure
            failures = [source_failure(item) for item in exc.failures.values()]
            result = {
                "question": original_user_question,
                "status": "failed", "answer": None,
                "sources": [], "evidence_sufficient": None,
                "plan": None, "steps": {},
                "error": {
                    "type": failures[0]["type"],
                    "message": (
                        "No se pudo planificar la consulta porque falta "
                        "información de una fuente no disponible."
                    ),
                    "retryable": all(item["retryable"] for item in failures),
                    "details": failures,
                },
                "analysis_state": last_analysis(conversation_context),
                "pending_clarification": None,
            }
            self._remember_turn(conversation_id, result)
            return result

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
                plan = self._normalize_plan_identity(plan, self._previous_step_ids(conversation_context))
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
                original_question=(original_question if latest_pending(conversation_context) else None),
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

        blocked_steps = self._blocked_steps(plan, validation, metadata_errors)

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

            # Un paso que necesita una fuente no consultable no se prepara.
            if step.step_id in blocked_steps:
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

            try:
                context = (
                    MondaySemanticContextService()
                    .get_project_context(
                        project=step.domain,
                        technical_metadata=technical_metadata,
                    )
                )
            except Exception as exc:
                from backend.app.services.project_catalog_service import (
                    classify_source_error, source_failure,
                )
                failure = classify_source_error(exc)
                # Solo un fallo esperado de la fuente bloquea el paso.
                if failure is None:
                    raise
                blocked_steps[step.step_id] = source_failure(failure)
                logger.warning(
                    "[ORCH] Step=%s bloqueado al preparar Monday: %s",
                    step.step_id, failure["status"],
                )
                continue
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

                # Un filtro que no puede prepararse para confirmación es un
                # fallo controlado de ese paso, no un error del servidor. Los
                # fallos externos no se capturan aquí.
                from backend.app.services.monday_pending_payload_service import (
                    MondayFilterPreparationError,
                )
                try:
                    payload = build_monday_pending_payload(
                        original_plan=plan.model_dump(),
                        filter_result=resolution,
                        context=context,
                    )["query_plan"]
                except MondayFilterPreparationError as exc:
                    logger.warning(
                        "[MONDAY] Step=%s no preparado para confirmación: %s",
                        step.step_id, exc,
                    )
                    step.preparation_error = (
                        "No se pudo preparar la confirmación de los filtros "
                        f"de Monday: {exc}"
                    )
                    continue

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
            blocked_steps=blocked_steps,
        )

        # Una pregunta que sustituye a la respuesta se publica con el contrato de aclaración, para poder responderla.
        clarification_question = result.pop("clarification_question", None)
        if clarification_question:
            clarification_plan = plan.model_copy(update={
                "status": "clarification_required", "steps": [],
                "message": clarification_question, "clarification_options": [],
                "resolved_question": question,
            })
            result = clarification_result(
                original_question, clarification_plan, conversation_context,
                prepare_planner_context(conversation_context),
            )
            self._remember_turn(conversation_id, result)
            return result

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
    def _blocked_steps(plan, validation, metadata_errors=None):
        """
        Pasos que necesitan una fuente no consultable en esta solicitud,
        con su error público. Combina el veredicto del validador y la
        metadata Monday que no pudo recuperarse.
        """
        from backend.app.services.project_catalog_service import source_failure

        blocked = {
            issue["step_id"]: issue["error"]
            for issue in validation.get("blocked") or []
        }

        for step in plan.steps:
            failure = (metadata_errors or {}).get(step.domain)
            if (
                step.tool == "monday_search"
                and failure is not None
                and step.step_id not in blocked
            ):
                blocked[step.step_id] = source_failure(failure)

        for step_id, error in blocked.items():
            logger.warning(
                "[ORCH] Step=%s bloqueado: type=%s service=%s",
                step_id, error["type"], error.get("service"),
            )

        return blocked

    @staticmethod
    def _previous_step_ids(conversation_context):
        """Identificadores de pasos ejecutados en turnos anteriores (contexto de la conversación)."""
        return sorted({
            execution.get("step_id")
            for turn in ((conversation_context or {}).get("turns") or [])
            for execution in (turn.get("executions") or [])
            if isinstance(execution, dict) and isinstance(execution.get("step_id"), str)
        })

    @staticmethod
    def _normalize_plan_identity(plan, previous_step_ids=()):
        """Normalizar solo repeticiones exactas; no adivinar dependencias/IDs.

        Única excepción acreditada: un paso que depende de sí mismo con un identificador que también nombra un paso
        de un turno anterior (conversation_context). Esa referencia apunta fuera del plan: el turno anterior llega al
        paso por el análisis vigente, no por depends_on, así que se retira. Cualquier otra dependencia ausente,
        circular o fuera de orden se sigue rechazando.
        """
        normalized = plan.model_copy(deep=True)
        unique = {}
        steps = []
        retired = []
        for step in normalized.steps:
            if not step.step_id.strip():
                raise ValueError("El plan contiene un identificador de paso vacío.")
            outside = [item for item in step.depends_on if item == step.step_id and item in set(previous_step_ids or ())]
            if outside:
                step.depends_on = [item for item in step.depends_on if item not in outside]
                retired.append(step.step_id)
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
        if retired:
            logger.warning("[PLAN] Dependencia de un paso consigo mismo que nombra un paso de un turno anterior; "
                           "retirada: %s", retired)
        if len(steps) == len(plan.steps) and not retired:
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
        original_question=None,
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
                # Tras una aclaración, la pregunta resuelta no reemplaza la
                # procedencia de una cita escrita en el mensaje actual.
                sources = [("resolved_question", question)]
                if original_question is not None and latest_pending(context):
                    sources.insert(0, ("original_question", original_question))
                fragment = None
                for source_name, literal_source in sources:
                    try:
                        fragment = normalize_user_fragment(step.user_fragment, literal_source)
                        break
                    except ValueError:
                        continue
                if fragment is None:
                    if not (step.user_fragment or "").strip():
                        raise ValueError(
                            "El planificador no devolvió el fragmento literal de la "
                            "solicitud SQL de este paso."
                        )
                    raise ValueError("Falta un fragmento literal de la solicitud SQL.")
                logger.warning("[CONTEXT] Fragmento SQL validado: step=%s source=%s", step.step_id, source_name)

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

                # Un periodo pedido que no quedó en la selección nunca se publica como si se hubiera aplicado.
                from backend.app.services.structured_sql_service import lost_period_message, temporal_period_lost, temporal_periods_to_clarify
                selected_scope = next((item for item in candidate.get("scopes", []) if item.get("scope_id") == scope_id), {})
                to_clarify = temporal_periods_to_clarify(fragment, selected_scope)
                if to_clarify:
                    names = ", ".join(f"«{item}»" for item in to_clarify)
                    raise ScopeClarificationRequired(
                        f"¿Quieres el estado actual o los registros creados {names}? Indícalo para continuar."
                    )
                lost_periods = temporal_period_lost(fragment, selected_scope)
                if lost_periods:
                    raise ValueError(lost_period_message(lost_periods))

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
                # Contexto de salida para la decisión sobre el orden (Q3).
                remember_step_context(step.step_id, step_context_from_state(candidate, previous, scope_id))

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
            # La salida de una petición anterior no se arrastra a otro turno.
            return {
                **{
                    key: value
                    for key, value in previous.items()
                    if key != "request_output"
                },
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

        merged = {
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

        # Solo la salida (orden, límite, columnas) de esta petición. Se guarda
        # como referencia para un seguimiento que aluda a esos registros,
        # nunca como criterio de selección.
        request_output = {
            scope_id: output
            for state in prepared
            for scope_id, output in (state.get("request_output") or {}).items()
            if scope_id in state["execute_scope_ids"]
        }
        if request_output:
            merged["request_output"] = request_output

        return merged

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
        blocked_steps: dict | None = None,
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

            if step.step_id in (blocked_steps or {}):
                step_results[step.step_id] = {
                    "step_id": step.step_id,
                    "tool": step.tool,
                    "domain": step.domain,
                    "query": step.query,
                    "depends_on": step.depends_on,
                    "status": "failed",
                    "result": None,
                    "error": blocked_steps[step.step_id],
                }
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

            elif error_types & {"source_unavailable", "project_unverified"}:
                overall_error_type = "source_unavailable"

            elif "source_configuration_error" in error_types:
                overall_error_type = "source_configuration_error"

            elif "source_resource_not_found" in error_types:
                overall_error_type = "source_resource_not_found"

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

            # Filtros de Monday no ejecutables: su mensaje ya es público y
            # describe la causa verificada (columna y motivo).
            from backend.app.services.monday_plan_filter_service import NON_EXECUTABLE_STATUSES

            for step_result in failed_steps:
                failure = step_result.get("error") or {}
                tool = step_result["tool"]

                if failure.get("type") in NON_EXECUTABLE_STATUSES and failure.get("service") == "monday":
                    reason_labels[failure["type"]] = failure.get("message") or reason_labels["tool_execution_error"]

                # Fuente no consultable: el mensaje nombra la fuente y la causa.
                if failure.get("type") in (
                    "source_unavailable", "source_configuration_error", "project_unverified",
                    "source_resource_not_found",
                ):
                    reason_labels[failure["type"]] = failure.get("message") or reason_labels["tool_execution_error"]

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
                    # Fuente afectada, cuando la causa la identifica.
                    "service": failure.get("service"),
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
        insufficiency_causes = list(
            getattr(synthesis, "insufficiency_causes", []) or []
        )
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
            if "failed_step" not in insufficiency_causes:
                insufficiency_causes.append("failed_step")

            response_error = {
                "type": "partial_tool_failure",
                "message": (
                    "La respuesta es parcial porque fallaron "
                    "algunas consultas."
                ),
                "details": partial_errors,
            }

        # Salida parcial verificada: el cuerpo del modelo se rechazó y answer
        # contiene solo hechos del backend. Se señala de forma explícita y no
        # sustituye a un fallo de herramienta: se añade a sus detalles.
        partial_synthesis = bool(getattr(synthesis, "partial_synthesis", False))
        if partial_synthesis:
            evidence_sufficient = False
            message = (
                "No se pudo completar la respuesta solicitada; se muestran "
                "solo los hechos verificados de la consulta."
            )
            if response_error is not None:
                response_error["details"] = list(response_error["details"]) + [{
                    "type": "partial_synthesis", "message": message,
                    "code": "retrieval_assertion_in_body",
                }]
            else:
                response_error = {
                    "type": "partial_synthesis", "message": message,
                    "details": [{"code": "retrieval_assertion_in_body"}],
                }

        # Continuidad: sin pasos fallidos. En una salida parcial se exige
        # además que cada paso SQL tenga un ámbito preparado y validado y que
        # las fuentes publicadas procedan de hechos verificados del backend.
        context_reliable = not partial_errors
        if partial_synthesis:
            context_reliable = (
                context_reliable
                and all(
                    step.analysis_scope_id and not step.preparation_error
                    for step in plan.steps if step.tool == "sql_query"
                )
                and bool(synthesis.sources)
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
            "answer": answer,
            "sources": [
                source.model_dump()
                for source in synthesis.sources
            ],
            "evidence_sufficient": evidence_sufficient,
            "status": "success",
            "error": response_error,
            # Uso interno (no forma parte de QueryResponse): causas verificadas
            # y continuidad conversacional. Un turno sin fallos sirve de
            # antecedente aunque su listado esté truncado.
            "insufficiency_causes": insufficiency_causes,
            "context_reliable": context_reliable,
            # Uso interno: con fallos, preguntar al usuario no resolvería lo pendiente.
            "clarification_question": (
                getattr(synthesis, "clarification_question", None)
                if not partial_errors and not partial_synthesis else None
            ),
        }

    @schema_snapshot_scope
    @ordering_context_scope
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

        blocked_steps = self._blocked_steps(plan, validation)

        for step_id, selected in confirmed_steps.items():
            # Sin la fuente no se puede revalidar el tablero: el paso se
            # bloquea y los demás pueden ejecutarse.
            if step_id in blocked_steps:
                continue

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
            confirmed_steps={
                step_id: selected
                for step_id, selected in confirmed_steps.items()
                if step_id not in blocked_steps
            },
            blocked_steps=blocked_steps,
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

            board_id = (
                (catalog.get(step.domain) or {}).get("monday", {}).get("board_id")
                or (confirmed_steps.get(step.step_id) or {}).get("board_id")
            )

            monday_results.append({
                "step_id": step.step_id,
                "project": step.domain,
                "board_id": str(board_id) if board_id is not None else None,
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
        insufficiency_causes = list(result.get("insufficiency_causes") or [])

        failed_steps = any(
            step.get("status") in {"failed", "skipped"}
            for step in steps.values()
        )
        if result["status"] == "success" and failed_steps:
            evidence_sufficient = False
            if "failed_step" not in insufficiency_causes:
                insufficiency_causes.append("failed_step")

        return {
            "question": confirmation["original_question"],
            "status": result["status"],
            "answer": result["answer"],
            "sources": result["sources"],
            "evidence_sufficient": evidence_sufficient,
            "insufficiency_causes": insufficiency_causes,
            "context_reliable": (
                result["status"] == "success"
                and result.get("context_reliable", True) is True
                and not failed_steps
            ),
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

        # Revisión 18: la documentación no permite validar con fiabilidad (sin
        # estructura sincronizada, versión distinta, reglas no verificables o
        # ambigüedad que afecta a la consulta). Fallo controlado del paso, con
        # su motivo y la cita cuando la hay; nunca una aceptación.
        from backend.app.services.documentary_rule_service import DocumentaryUnavailable
        if isinstance(error, DocumentaryUnavailable):
            return {
                "type": error.error_type,
                "message": str(error),
                "retryable": False,
                "service": "confluence",
                "status_code": None,
            }

        # Filtro de Monday no ejecutable por una causa del propio filtro
        # (no soportado, columna ambigua o reglas inválidas). No es un fallo
        # externo: los errores del servicio se clasifican más abajo.
        from backend.app.services.monday_plan_filter_service import MondayFilterNotExecutable
        if isinstance(error, MondayFilterNotExecutable):
            return {
                "type": error.status,
                "message": str(error),
                "retryable": False,
                "service": "monday",
                "status_code": None,
            }

        # Recurso inexistente o configuración inválida de una fuente: no es
        # una caída del servicio. Las caídas siguen clasificándose abajo.
        from backend.app.services.project_catalog_service import (
            classify_source_error, source_failure,
        )
        source_error = classify_source_error(error)
        if source_error is not None and source_error["status"] in (
            "invalid_configuration", "resource_not_found",
        ):
            return source_failure(source_error)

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
            classified = self._classify_step_error(error)
            # Diagnóstico interno: clase de la excepción y tipo clasificado, sin
            # su mensaje; el motivo concreto lo registra la etapa que la lanza.
            logger.warning(
                "[ORCH STEP ERROR] step=%s tool=%s error_class=%s type=%s",
                getattr(step, "step_id", None), getattr(step, "tool", None),
                type(error).__name__, classified.get("type"),
            )
            return {
                "status": "failed",
                "result": None,
                "error": classified,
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

            # Un filtro no soportado, una columna ambigua o reglas inválidas
            # impiden ejecutar el paso: fallo controlado con su causa. Los
            # filtros resueltos no se ejecutan sin los demás, porque ampliaría
            # la selección solicitada.
            from backend.app.services.monday_plan_filter_service import (
                MondayFilterNotExecutable,
                NON_EXECUTABLE_STATUSES,
                describe_unresolved_filters,
            )

            if resolution["status"] in NON_EXECUTABLE_STATUSES:
                raise MondayFilterNotExecutable(
                    resolution["status"],
                    describe_unresolved_filters(resolution["unresolved_filters"]),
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
                
        with step_ordering_context(step.step_id):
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
