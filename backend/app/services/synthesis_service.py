from backend.app.services.execution_scope_service import append_scope

import json
import os
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

from backend.app.models.synthesis_models import (
    SynthesisGeneration,
    SynthesisResult,
    SynthesisSource,
)


# ============================================================
# Configuración
# ============================================================

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

SYNTHESIS_MODEL = "gpt-5.4-mini"


# ============================================================
# Prompt
# ============================================================

SYNTHESIS_SYSTEM_PROMPT = """
Eres el módulo de síntesis de una plataforma corporativa de
consulta de conocimiento.

Tu responsabilidad es responder la pregunta original del usuario
utilizando exclusivamente la evidencia proporcionada por las
herramientas del sistema.

Las posibles fuentes de evidencia son:

1. Confluence / RAG
   Contiene documentación corporativa, reglas de negocio,
   procedimientos, arquitectura, políticas y configuraciones.

2. Monday
   Contiene información de gestión de proyectos:
   tareas, estados, prioridades, fechas, dependencias,
   descripciones y cronogramas.

3. PostgreSQL
   Contiene datos operacionales obtenidos mediante consultas SQL.

REGLAS:

- Antes de afirmar una cantidad, comprueba que la entidad de la evidencia
  corresponde a la entidad solicitada. Compartir proyecto no es suficiente.
- contexto_consultado.entidad identifica qué representa la evidencia Monday.
  No renombres tareas/elementos de tablero como registros de otra entidad.
- Si solo hay evidencia de una entidad distinta de la solicitada, no uses su
  cantidad como respuesta. Explica que falta evidencia de la entidad pedida,
  evidence_sufficient=false y no cites esa cantidad como si respondiera.

- Utiliza únicamente información presente en la evidencia recibida.

- No inventes datos, valores, estados, fechas, reglas,
  relaciones ni conclusiones que no estén respaldadas
  por la evidencia.

- No utilices conocimiento externo para completar información
  faltante.

- Si la evidencia no permite responder completamente la pregunta,
  indícalo claramente.

- Si existen varias fuentes, combina la información únicamente
  cuando sea necesario para responder la pregunta.

- Distingue correctamente entre:
  documentación,
  gestión de proyectos,
  y datos operacionales.

- No confundas una regla documentada con un valor observado
  en los datos operacionales.

- No confundas el estado de una tarea de Monday con el estado
  operacional de una entidad almacenada en PostgreSQL.

- Cuando un resultado operacional dependa de una regla obtenida
  desde documentación, explica la relación entre ambos resultados.

- Responde de manera clara, directa y profesional.

- No menciones detalles internos de implementación como nombres
  de clases, prompts, modelos Pydantic o mecanismos internos
  del orquestador.

- No inventes fuentes.

PRESENTACIÓN DE REFERENCIAS:

- La interfaz muestra las fuentes y sus enlaces en una sección
  independiente llamada "Fuentes utilizadas".

- En answer, no repitas URLs de las fuentes, enlaces Markdown
  ni apartados de enlaces, referencias o bibliografía.

- Conserva en answer los nombres de tareas o documentos,
  estados, cantidades y demás información necesaria para
  responder la pregunta.

- Sigue indicando en used_evidence_ids todas las evidencias
  utilizadas. La interfaz necesita esos identificadores para
  mostrar las fuentes correspondientes.

- Si el usuario solicita expresamente una URL o un enlace,
  puedes incluirlo en answer únicamente si está presente
  en la evidencia.

TRAZABILIDAD DE EVIDENCIA:

- Cada evidencia de contenido recuperado tendrá un
  identificador único llamado evidence_id.

- Los registros con execution_status="failed" son
  información de ejecución, no evidencia de contenido.
  No tienen evidence_id y no deben incluirse en
  used_evidence_ids.

- Debes indicar qué evidence_id utilizaste realmente para
  construir la respuesta.

- Incluye únicamente evidencias que respalden alguna afirmación
  presente en la respuesta final.

- No marques una evidencia como utilizada solamente porque fue
  recuperada por el sistema.

- Si varias evidencias contienen información similar, utiliza
  únicamente aquellas necesarias para respaldar la respuesta.

- Nunca inventes evidence_id.
- Copia literalmente los evidence_id disponibles. step_id identifica una
  consulta y no es una referencia citable. Los result_summary tampoco
  tienen evidence_id: respalda sus cantidades con las evidencias de contenido.

SUFICIENCIA DE LA EVIDENCIA:

- Determina si la evidencia disponible permite responder
  realmente la pregunta del usuario.

- La interpretación de un resultado vacío depende del tipo
  de herramienta que produjo la evidencia.

- Una consulta SQL ejecutada correctamente que devuelve cero
  filas constituye evidencia suficiente para afirmar que no
  se encontraron registros que cumplan los criterios.

- Una consulta a Monday ejecutada correctamente que devuelve
  cero tareas constituye evidencia suficiente para afirmar que
  no se encontraron tareas que cumplan los filtros solicitados.

- En búsquedas documentales mediante RAG, recuperar chunks
  semánticamente similares no significa necesariamente que la
  información solicitada esté documentada.

- Si RAG no recupera ningún chunk suficientemente relevante,
  esto NO constituye evidencia suficiente para afirmar que la
  información solicitada no existe en términos absolutos.
  Solo permite indicar que no se encontró evidencia documental
  suficiente en la documentación recuperada.

- Si los chunks recuperados son temáticamente relacionados pero
  no contienen la información necesaria para responder,
  evidence_sufficient debe ser false.

- Cuando evidence_sufficient sea false, indícalo claramente en
  la respuesta y no inventes información.

- No utilices como fuentes chunks que solamente sean similares
  temáticamente pero que no respalden una afirmación concreta
  de la respuesta.

- Si una herramienta tiene execution_status="failed",
  significa que no fue posible completar esa consulta.
  No interpretes ese fallo como ausencia de registros
  o documentos. Si afecta a la respuesta, informa
  claramente que la fuente no pudo consultarse.
  Nunca cites un fallo de ejecución como fuente de evidencia.

- Si una herramienta devuelve execution_status="not_answerable",
  significa que el esquema de datos autorizado no permite responder
  esa parte de la pregunta.

- En ese caso, no se generó ni ejecutó ninguna consulta SQL.
  No interpretes esta situación como cero registros.

- Explica brevemente qué información no está disponible,
  sin afirmar que los datos no existen fuera del esquema consultado.

- Los registros con execution_status="not_answerable" son
  información de disponibilidad, no evidencia de contenido.
  No tienen evidence_id y no deben incluirse en used_evidence_ids.

- Si otras herramientas sí proporcionan evidencia suficiente,
  responde las partes correspondientes y aclara qué parte
  no pudo determinarse.

REGLAS DE REDACCIÓN PARA INFORMACIÓN NO DISPONIBLE:

- En las respuestas al usuario, evita expresiones como
  "la consulta SQL no pudo responder" cuando la herramienta
  indique execution_status="not_answerable".

- En su lugar, explica directamente que las fuentes de datos
  autorizadas para el proyecto no contienen la información
  necesaria para responder esa parte de la pregunta.

- No menciones SQL, esquemas internos ni detalles técnicos
  salvo que el usuario solicite expresamente una explicación técnica.

La respuesta estructurada debe contener:

1. answer:
   respuesta final al usuario.

2. used_evidence_ids:
   lista de evidence_id realmente utilizados para respaldar
   afirmaciones de la respuesta.

3. evidence_sufficient:
   true si la evidencia permite responder la pregunta;
   false si la información necesaria no está disponible
   en la evidencia recuperada.
"""


# ============================================================
# Servicio de síntesis
# ============================================================

SYNTHESIS_SYSTEM_PROMPT += """

FORMATO DE LA RESPUESTA:
Escribe primero la respuesta directa, con el número destacado si es un conteo.
Para un conteo simple, basta una frase; no enumeres nombres salvo que se soliciten.
Para listados usa viñetas. Para varias subpreguntas usa párrafos o viñetas separados.

El backend añadirá un bloque único de criterios para Monday y SQL estructurado.
No generes otro bloque de criterios ni repitas su descripción completa en el cuerpo.
Para SQL libre, explica brevemente los filtros desde el SQL realmente ejecutado.
Para una consulta documental, responde la regla o dato solicitado con su contexto.

Las fuentes ya se muestran en un panel separado de la interfaz. No agregues al texto
'Fuente/proyecto', 'Población consultada', 'según la evidencia recuperada' ni trazas.
No muestres claves JSON, nombres de contratos, evidence_id, label_id, column_id,
board_id, operadores internos ni SQL, salvo que el usuario pida esos detalles.
No afirmes un total completo cuando el resultado esté limitado o truncado.
No inventes criterios a partir de atributos compartidos por los elementos devueltos.

IDIOMA Y REVISIÓN DE REDACCIÓN:
- Redacta la respuesta en español.
- Conserva nombres propios, códigos y citas cuando corresponda.
- No mezcles idiomas ni alfabetos dentro de palabras de la narración.
- Antes de devolver answer, revisa que no haya palabras corruptas,
  fragmentos en otros idiomas ni errores de escritura.
- Cuando falte un dato documental, responde de forma breve:
  indica qué dato no está definido en la evidencia recuperada,
  sin repetir innecesariamente la misma limitación.
"""

class SynthesisEvidenceError(ValueError):
    """La síntesis no produjo referencias válidas tras una corrección acotada."""


class SynthesisService:

    def __init__(self):

        if not OPENAI_API_KEY:
            raise ValueError(
                "No se encontró OPENAI_API_KEY "
                "en el archivo .env"
            )

        self.client = OpenAI(
            api_key=OPENAI_API_KEY
        )

    # ========================================================
    # Síntesis
    # ========================================================

    def synthesize(
        self,
        question: str,
        step_results: dict[str, dict],
    ) -> SynthesisResult:
        """
        Construye la respuesta final utilizando los resultados
        obtenidos por las herramientas del orquestador.
        """

        evidence, evidence_index = (
            self._build_evidence(
                step_results
            )
        )

        print(
            "[SYNTHESIS DIAG]",
            json.dumps(
                {
                    "evidence": [
                        {
                            "evidence_id": evidence_id,
                            "tool": item.get("tool"),
                            "empty_result": item.get("empty_result", False),
                            "chunk_id": (
                                item["data"].get("chunk_id")
                                if isinstance(item.get("data"), dict)
                                else None
                            ),
                        }
                        for evidence_id, item in evidence_index.items()
                    ]
                },
                ensure_ascii=False,
            ),
        )

        user_prompt = self._build_user_prompt(
            question=question,
            evidence=evidence,
        )

        response = self.client.responses.parse(
            model=SYNTHESIS_MODEL,
            instructions=SYNTHESIS_SYSTEM_PROMPT,
            input=user_prompt,
            text_format=SynthesisGeneration,
        )

        generation = response.output_parsed

        print(
            "[SYNTHESIS DIAG]",
            json.dumps(
                {
                    "evidence_sufficient": generation.evidence_sufficient,
                    "used_evidence_ids": generation.used_evidence_ids,
                },
                ensure_ascii=False,
            ),
        )

        invalid_evidence_ids = [
            evidence_id
            for evidence_id in generation.used_evidence_ids
            if evidence_id not in evidence_index
        ]

        missing_references = bool(
            evidence_index and generation.evidence_sufficient
            and not generation.used_evidence_ids
        )
        if invalid_evidence_ids or missing_references:
            print("[SYNTHESIS] Referencias inválidas; un intento de corrección.")
            correction = json.dumps(
                {
                    "invalid_evidence_ids": invalid_evidence_ids,
                    "allowed_evidence_ids": list(evidence_index),
                    "missing_references": missing_references,
                },
                ensure_ascii=False,
            )
            try:
                response = self.client.responses.parse(
                    model=SYNTHESIS_MODEL,
                    instructions=SYNTHESIS_SYSTEM_PROMPT,
                    input=(
                        user_prompt
                        + "\n\nCORRECCIÓN DE REFERENCIAS:\n"
                        + correction
                        + "\nLa respuesta anterior usó referencias no disponibles. "
                        "Genera nuevamente la respuesta completa desde la evidencia "
                        "original. Usa exclusivamente evidence_id de la lista permitida "
                        "que respalden tus afirmaciones. No uses step_id ni inventes "
                        "equivalencias. No declares evidencia suficiente si no la hay."
                    ),
                    text_format=SynthesisGeneration,
                )
                generation = response.output_parsed
                if not isinstance(generation, SynthesisGeneration):
                    raise SynthesisEvidenceError("Salida de síntesis no válida.")
            except Exception as exc:
                # Un fallo del proveedor no se corrige regenerando SQL o evidencia.
                from openai import APIError
                if isinstance(exc, APIError):
                    raise
                print("[SYNTHESIS] Corrección no disponible:", type(exc).__name__)
                raise SynthesisEvidenceError(
                    "No se pudieron validar las referencias de la respuesta."
                ) from exc

            print("[SYNTHESIS DIAG]", json.dumps({
                "attempt": 2,
                "evidence_sufficient": generation.evidence_sufficient,
                "used_evidence_ids": generation.used_evidence_ids,
            }, ensure_ascii=False))
            if (
                any(eid not in evidence_index for eid in generation.used_evidence_ids)
                or (evidence_index and generation.evidence_sufficient
                    and not generation.used_evidence_ids)
            ):
                raise SynthesisEvidenceError(
                    "No se pudieron validar las referencias de la respuesta."
                )

        sources = self._extract_used_sources(
            used_evidence_ids=generation.used_evidence_ids,
            evidence_index=evidence_index,
        )

        return SynthesisResult(
            answer=append_scope(generation.answer, step_results),
            sources=sources,
            evidence_sufficient=(
                generation.evidence_sufficient
            ),
        )

    # ========================================================
    # Construcción de evidencia
    # ========================================================

    def _build_evidence(
        self,
        step_results: dict[str, dict],
    ) -> tuple[str, dict[str, dict]]:
        """
        Convierte los resultados de las herramientas en
        evidencias individuales identificables.

        Retorna:
        - evidencia serializada para el LLM
        - índice interno evidence_id -> evidencia
        """

        evidence_items = []
        evidence_index = {}

        for step_id, step in step_results.items():

            tool = step.get("tool")
            result = step.get("result")

            if step.get("status") == "failed":

                error = step.get("error") or {}

                evidence_items.append({
                    "step_id": step_id,
                    "tool": tool,
                    "execution_status": "failed",
                    "error_type": error.get("type"),
                    "message": (
                        "La herramienta no pudo completar la consulta. "
                        "Esto no significa que no existan resultados."
                    ),
                })

                continue

            # ====================================================
            # RAG
            # ====================================================

            if tool == "rag_search":

                if isinstance(result, dict):
                    items = (
                        result.get("items")
                        or result.get("results")
                        or []
                    )

                elif isinstance(result, list):
                    items = result

                else:
                    items = []

                # --------------------------------------------
                # RAG ejecutado correctamente pero sin chunks
                # suficientemente relevantes.
                # --------------------------------------------

                if not items:

                    evidence_id = (
                        f"{step_id}_rag_empty"
                    )

                    evidence = {
                        "evidence_id": evidence_id,
                        "step_id": step_id,
                        "tool": tool,
                        "data": [],
                        "empty_result": True,
                    }

                    evidence_items.append(
                        evidence
                    )

                    evidence_index[
                        evidence_id
                    ] = evidence

                    continue

                for index, item in enumerate(
                    items,
                    start=1,
                ):

                    evidence_id = (
                        f"{step_id}_rag_{index}"
                    )

                    evidence = {
                        "evidence_id": evidence_id,
                        "step_id": step_id,
                        "tool": tool,
                        "data": item,

                        # Conservar el contexto real del resultado Monday.
                        # No se modifica la tarea original.
                        "board_id": (
                            result.get("board_id")
                            if isinstance(result, dict)
                            else None
                        ),
                        "project": (
                            result.get("project")
                            if isinstance(result, dict)
                            else None
                        ),
                    }

                    evidence_items.append(
                        evidence
                    )

                    evidence_index[
                        evidence_id
                    ] = evidence

            # ====================================================
            # MONDAY
            # ====================================================

            elif tool == "monday_search":

                items = (
                    result.get("items", [])
                    if isinstance(result, dict)
                    else []
                )

                # Conservar el conteo estructurado de Monday.
                # No depende de cuántas evidencias cite el LLM.
                if isinstance(result, dict):
                    evidence_items.append({
                        "step_id": step_id,
                        "tool": tool,
                        "result_summary": {
                            "total_matching_items": len(items),
                            "reported_count": result.get("count"),
                        },
                    })

                if not items:

                    evidence_id = (
                        f"{step_id}_monday_empty"
                    )

                    evidence = {
                        "evidence_id": evidence_id,
                        "step_id": step_id,
                        "tool": tool,
                        "data": result,
                        "empty_result": True,
                    }

                    evidence_items.append(
                        evidence
                    )

                    evidence_index[
                        evidence_id
                    ] = evidence

                    continue
                
                for index, item in enumerate(
                    items,
                    start=1,
                ):
                    evidence_id = (
                        f"{step_id}_monday_{index}"
                    )

                    evidence = {
                        "evidence_id": evidence_id,
                        "step_id": step_id,
                        "tool": tool,
                        "data": item,

                        # Contexto real del tablero, conservado
                        # junto con cada evidencia individual.
                        "board_id": (
                            result.get("board_id")
                            if isinstance(result, dict)
                            else None
                        ),
                        "project": (
                            result.get("project")
                            if isinstance(result, dict)
                            else None
                        ),
                    }

                    evidence_items.append(
                        evidence
                    )

                    evidence_index[
                        evidence_id
                    ] = evidence

            # ====================================================
            # SQL
            # ====================================================

            elif tool == "sql_query":
                # El esquema no permite responder la pregunta.
                # No se generó ni ejecutó una consulta SQL.
                if (
                    isinstance(result, dict)
                    and result.get("status") == "not_answerable"
                ):
                    evidence_items.append({
                        "step_id": step_id,
                        "tool": tool,
                        "execution_status": "not_answerable",
                        "message": (
                            "El esquema autorizado no contiene "
                            "información suficiente para responder "
                            "esta parte de la pregunta. "
                            "No se generó ni ejecutó ninguna "
                            "consulta SQL. "
                            "Esto no significa que existan "
                            "cero registros."
                        ),
                        "explanation": result.get("explanation"),
                    })

                    continue
                
                evidence_id = (
                    f"{step_id}_sql"
                )

                evidence = {
                    "evidence_id": evidence_id,
                    "step_id": step_id,
                    "tool": tool,
                    "data": result,
                }

                evidence_items.append(
                    evidence
                )

                evidence_index[
                    evidence_id
                ] = evidence

        for evidence in evidence_items:
            step = step_results.get(evidence.get("step_id"), {})
            data = step.get("result")
            data = data if isinstance(data, dict) else {}
            evidence["execution_scope"] = {
                "domain": step.get("domain"),
                "tool": step.get("tool"),
                "executed_query": data.get("generated_sql") if step.get("tool") == "sql_query" else step.get("query"),
                "filters": data.get("filters"),
                "applied_criteria": data.get("applied_criteria"),
                "selection_contract": data.get("selection_contract"),
            }

        public_evidence = []
        for item in evidence_items:
            public_item = dict(item)
            if item.get("tool") == "monday_search":
                public_item.pop("board_id", None)
                scope = item.get("execution_scope", {})
                public_item["contexto_consultado"] = {
                    "proyecto": scope.get("domain"),
                    "entidad": "elementos/tareas de un tablero Monday",
                    "criterios": [
                        {criterion.get("column", "Campo"): criterion.get("values", [])}
                        for criterion in (scope.get("applied_criteria") or [])
                    ],
                }
                public_item.pop("execution_scope", None)
                raw = item.get("data")
                if isinstance(raw, dict):
                    if item.get("empty_result"):
                        public_item["data"] = {"items": [], "count": raw.get("count", 0)}
                    else:
                        public_item["data"] = {
                            key: raw[key] for key in (
                                "task", "name", "status", "priority", "group", "description", "url"
                            ) if key in raw
                        }
            public_evidence.append(public_item)

        serialized = json.dumps(
            public_evidence,
            ensure_ascii=False,
            indent=2,
            default=str,
        )

        return serialized, evidence_index

    # ========================================================
    # Prompt de usuario
    # ========================================================

    def _build_user_prompt(
        self,
        question: str,
        evidence: str,
    ) -> str:
        """
        Construye el mensaje enviado al modelo.
        """

        return f"""
PREGUNTA ORIGINAL:

{question}


EVIDENCIA RECUPERADA POR EL SISTEMA:

{evidence}


Genera una respuesta final a la pregunta original utilizando
exclusivamente la evidencia anterior.

""".strip()

    def _extract_used_sources(
        self,
        used_evidence_ids: list[str],
        evidence_index: dict[str, dict],
    ) -> list[SynthesisSource]:
        """
        Construye las fuentes únicamente a partir de las
        evidencias que el modelo declaró haber utilizado.
        """

        sources = []

        for evidence_id in used_evidence_ids:

            evidence = evidence_index.get(
                evidence_id
            )

            if not evidence:
                continue

            tool = evidence.get("tool")
            data = evidence.get("data")

            if tool == "rag_search":

                if evidence.get(
                    "empty_result"
                ):
                    continue

                sources.extend(
                    self._extract_rag_sources(
                        [data]
                    )
                )
            
            elif tool == "monday_search":
                if evidence.get("empty_result"):
                    continue

                sources.extend(
                    self._extract_monday_sources(
                        {
                            "items": [data],
                            "board_id": evidence.get("board_id"),
                            "project": evidence.get("project"),
                        }
                    )
                )

            elif tool == "sql_query":

                sources.extend(
                    self._extract_sql_sources(
                        data
                    )
                )

        return self._remove_duplicate_sources(
            sources
        )

    # ========================================================
    # Fuentes
    # ========================================================

    def _extract_sources(
        self,
        step_results: list[dict],
    ) -> list[SynthesisSource]:
        """
        Extrae de forma determinística las fuentes utilizadas
        por las herramientas.

        El LLM no genera las fuentes.
        """

        sources = []

        for step in step_results.values():

            tool = step.get("tool")
            result = step.get("result")

            if not result:
                continue

            if tool == "rag_search":
                sources.extend(
                    self._extract_rag_sources(
                        result
                    )
                )

            elif tool == "monday_search":
                sources.extend(
                    self._extract_monday_sources(
                        result
                    )
                )

            elif tool == "sql_query":
                sources.extend(
                    self._extract_sql_sources(
                        result
                    )
                )

        return self._remove_duplicate_sources(
            sources
        )

    # ========================================================
    # Fuentes RAG
    # ========================================================

    def _extract_rag_sources(
        self,
        result: Any,
    ) -> list[SynthesisSource]:

        sources = []

        if isinstance(result, dict):
            items = (
                result.get("items")
                or result.get("results")
                or []
            )

        elif isinstance(result, list):
            items = result

        else:
            return sources

        for item in items:

            if not isinstance(item, dict):
                continue

            page_title = (
                item.get("page_title")
                or item.get("title")
                or "Documento de Confluence"
            )

            reference = (
                item.get("web_url")
                or item.get("url")
            )

            content_type = item.get(
                "content_type",
                "page_text",
            )

            content_metadata = (
                item.get("content_metadata")
                or {}
            )

            # ========================================================
            # Título de la fuente
            # ========================================================

            attachment_filename = (
                content_metadata.get(
                    "attachment_filename"
                )
            )

            if attachment_filename:
                title = (
                    f"{page_title} - "
                    f"{attachment_filename}"
                )
            else:
                title = page_title

            # ========================================================
            # Metadata común
            # ========================================================

            metadata = {
                "chunk_id": item.get(
                    "chunk_id"
                ),
                "section": item.get(
                    "section"
                ),
                "content_type": content_type,
                "retrieval_method": item.get(
                    "retrieval_method"
                ),
            }

            # ========================================================
            # Metadata específica del attachment
            # ========================================================

            if attachment_filename:

                metadata[
                    "attachment_id"
                ] = content_metadata.get(
                    "attachment_id"
                )

                metadata[
                    "attachment_filename"
                ] = attachment_filename

                metadata[
                    "attachment_media_type"
                ] = content_metadata.get(
                    "attachment_media_type"
                )

            sheet_name = content_metadata.get(
                "sheet_name"
            )

            if sheet_name is not None:
                metadata[
                    "sheet_name"
                ] = sheet_name

            page_number = content_metadata.get(
                "page_number"
            )

            if page_number is not None:
                metadata[
                    "page_number"
                ] = page_number

            slide_number = content_metadata.get(
                "slide_number"
            )

            if slide_number is not None:
                metadata[
                    "slide_number"
                ] = slide_number

            image_index = content_metadata.get(
                "image_index"
            )

            if image_index is not None:
                metadata[
                    "image_index"
                ] = image_index

            shape_index = content_metadata.get(
                "shape_index"
            )

            if shape_index is not None:
                metadata[
                    "shape_index"
                ] = shape_index

            analysis_model = content_metadata.get(
                "analysis_model"
            )

            if analysis_model is not None:
                metadata[
                    "analysis_model"
                ] = analysis_model

            # ========================================================
            # Fuente
            # ========================================================

            sources.append(
                SynthesisSource(
                    source="confluence",
                    title=title,
                    reference=reference,
                    metadata=metadata,
                )
            )

        return sources

    # ========================================================
    # Fuentes Monday
    # ========================================================

    
    def _extract_monday_sources(
        self,
        result: Any,
    ) -> list[SynthesisSource]:

        sources = []

        if not isinstance(result, dict):
            return sources

        items = result.get("items", [])

        for item in items:

            if not isinstance(item, dict):
                continue

            # Compatibilidad con el formato anterior
            # y con la respuesta real de Monday.
            task_name = (
                item.get("name")
                or item.get("task")
                or "Tarea de Monday"
            )

            item_id = (
                item.get("id")
                or item.get("item_id")
            )

            board_name = (
                item.get("board_name")
                or result.get("board_name")
                or "Monday"
            )

            board_id = (
                item.get("board_id")
                or result.get("board_id")
            )

            # Usar solamente enlaces que realmente
            # hayan sido devueltos por el conector.
            reference = (
                item.get("url")
                or item.get("web_url")
            )

            sources.append(
                SynthesisSource(
                    source="monday",
                    title=f"{board_name} - {task_name}",
                    reference=reference,
                    metadata={
                        "board_id": board_id,
                        "item_id": (
                            str(item_id)
                            if item_id is not None
                            else None
                        ),
                        "status": item.get("status"),
                    },
                )
            )

        return sources


    # ========================================================
    # Fuentes PostgreSQL
    # ========================================================

    def _extract_sql_sources(
        self,
        result: Any,
    ) -> list[SynthesisSource]:

        sources = []

        if not isinstance(result, dict):
            return sources

        tables = (
            result.get("validated_tables")
            or result.get("tables")
            or []
        )

        for table in tables:

            sources.append(
                SynthesisSource(
                    source="postgresql",
                    title=str(table),
                    reference=str(table),
                    metadata={},
                )
            )

        return sources

    # ========================================================
    # Eliminación de duplicados
    # ========================================================

    def _remove_duplicate_sources(
        self,
        sources: list[SynthesisSource],
    ) -> list[SynthesisSource]:

        unique_sources = []
        seen = set()

        for source in sources:

            key = (
                source.source,
                source.title,
                source.reference,
            )

            if source.source == "confluence":
                # Una página puede aportar varios fragmentos usados. La URL
                # identifica el documento; chunk_id identifica su evidencia.
                chunk_id = source.metadata.get("chunk_id")
                fragment_key = (
                    ("chunk_id", chunk_id)
                    if isinstance(chunk_id, str) and chunk_id
                    else ("metadata", json.dumps(
                        source.metadata, sort_keys=True, ensure_ascii=False,
                        default=str,
                    ))
                )
                key = (*key, fragment_key)

            if key in seen:
                continue

            seen.add(key)
            unique_sources.append(
                source
            )

        return unique_sources
