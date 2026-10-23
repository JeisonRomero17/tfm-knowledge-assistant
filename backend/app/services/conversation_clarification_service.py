from copy import deepcopy
import re
from uuid import uuid4


class InvalidClarificationReply(ValueError):
    """The selected option does not belong to the current pending clarification."""


class ScopeClarificationRequired(ValueError):
    """The SQL state resolver needs a user choice, not a repair of SQL."""



def latest_pending(context):
    turns = (context or {}).get("turns", [])
    return deepcopy(turns[-1].get("pending_clarification")) if turns else None


def last_analysis(context):
    for turn in reversed((context or {}).get("turns", [])):
        if isinstance(turn.get("analysis_state"), dict):
            return deepcopy(turn["analysis_state"])
    return None


def clarification_result(question, plan, context, prepared_context):
    options = plan.clarification_options
    if plan.steps or not plan.message or len(options) not in (0, 2, 3):
        raise ValueError("La aclaración requiere mensaje, cero o 2–3 opciones y ningún paso ejecutable.")
    if any(not option.strip() for option in options) or len(set(options)) != len(options):
        raise ValueError("Las alternativas deben ser distintas y no vacías.")
    previous = latest_pending(context)
    pending = {
        "id": uuid4().hex,
        "stage": "choose" if options else "specify_filters",
        "original_question": (
            plan.resolved_question or
            (previous["original_question"] if previous else question)
        ),
        "message": plan.message,
        "options": options,
        "reference_focus": deepcopy(previous.get("reference_focus") if previous else prepared_context.get("recent_successful_focus")),
    }
    return {
        "question": question, "status": "clarification_required",
        "answer": plan.message + (
            "\n\n" + "\n".join(f"{i}. {option}" for i, option in enumerate(options, 1))
            if options else ""
        ),
        "sources": [], "evidence_sufficient": None, "error": None,
        "plan": plan.model_dump(), "steps": {},
        "analysis_state": last_analysis(context), "pending_clarification": pending,
        "clarification": public_clarification(pending),
    }


def public_clarification(pending):
    return {
        "id": pending["id"],
        "message": pending["message"],
        "stage": pending.get("stage", "choose"),
        "options": [
            {"id": str(i), "label": text}
            for i, text in enumerate(pending.get("options", []), 1)
        ],
        "accepts_free_text": True,
    }


def resolve_clarification_reply(question, context, clarification_id=None, option_id=None):
    # Metadatos locales a esta solicitud: nunca heredar una elección anterior.
    context.pop("clarification_selection", None)
    pending = latest_pending(context)
    if option_id is not None and not clarification_id:
        raise InvalidClarificationReply("La opción necesita el identificador de su aclaración.")
    if clarification_id and (not pending or pending.get("id") != clarification_id):
        raise InvalidClarificationReply("Esta aclaración ya no está pendiente. Utiliza la más reciente o escribe una nueva pregunta.")
    if not pending:
        return question, None

    # Numeric shortcuts are only commands for an active, numbered clarification.
    selected = option_id
    if selected is None and pending.get("stage", "choose") == "choose":
        match = re.fullmatch(r"(?:opci[oó]n\s*)?(\d+)[.)]?", question.strip(), re.IGNORECASE)
        if match:
            selected = match.group(1)
        elif question.strip().casefold().rstrip(".! ") in (
            "ninguna", "ninguna de las anteriores", "ninguna de esas",
        ):
            selected = "none"
    if selected is None and pending.get("stage", "choose") == "choose":
        matches = [
            str(i)
            for i, label in enumerate(pending.get("options", []), 1)
            if question.strip().casefold() == label.strip().casefold()
        ]
        if len(matches) == 1:
            selected = matches[0]
    if selected is None:
        return question, None
    if pending.get("stage", "choose") != "choose":
        raise InvalidClarificationReply("Ahora debes indicar los filtros específicos; las opciones anteriores ya no están activas.")
    if selected == "none":
        # Keep the original subject and reference, but discard the offered alternatives.
        pending.update({
            "id": uuid4().hex, "stage": "specify_filters", "options": [],
            "message": "¿Qué filtros quieres aplicar? Indica cuáles conservar, quitar o cambiar. También puedes describir una selección nueva.",
        })
        result = {
            "question": question, "status": "clarification_required", "steps": {},
            "answer": pending["message"], "sources": [],
            "evidence_sufficient": None, "error": None,
            "analysis_state": last_analysis(context), "pending_clarification": pending,
            "clarification": public_clarification(pending),
        }
        return question, result
    options = pending.get("options", [])
    # Require exact canonical option IDs: no negative numbers, zero or arbitrary tokens.
    if selected not in {str(i) for i in range(1, len(options) + 1)}:
        raise InvalidClarificationReply("La opción indicada no existe en la aclaración pendiente.")
    selected_label = options[int(selected) - 1]
    context["clarification_selection"] = {
        "clarification_id": pending["id"],
        "option_id": selected,
        "selected_label": selected_label,
        "original_question": pending["original_question"],
        "clarification_message": pending["message"],
    }
    return selected_label, None


CONVERSATION_POLICY = """
POLÍTICA DE ALCANCE Y ACLARACIONES (prevalece sobre reglas de herencia automática):
- Distingue fuente, proyecto, entidad, filtros y presentación. Explicar una regla
  documental no equivale a aplicarla a registros operacionales.
- Una pregunta autónoma con alcance explícito usa ese alcance. Una modificación
  explícita cambia únicamente lo solicitado. Quitar filtros no cambia proyecto/fuente.
- Una referencia inequívoca como 'de esas' conserva la selección referida.
- Cuando haya dos interpretaciones plausibles que produzcan poblaciones distintas,
  pregunta antes de ejecutar: status=clarification_required, steps=[], message breve
  y clarification_options con 2–3 alternativas concretas y completas. Cuando falta
  un dato y no hay alternativas conocidas, usa [] y pregunta directamente por ese dato.
  Nunca inventes proyectos, prioridades ni fuentes para llenar opciones. No uses
  missing_capability para ambigüedad del usuario ni confirmation_required (Monday).
- Ejemplo contextual: después de tareas HIGH, '¿Y cuántas están en curso?' puede
  significar HIGH en curso o todas en curso. Pide elegir si el contexto no lo aclara.
  No uses una regla mecánica basada solamente en palabras; considera toda la conversación.
- Si pending_clarification.stage es specify_filters, el usuario rechazó las
  alternativas anteriores. Solicita o interpreta sus filtros específicos; no
  vuelvas a imponer aquellas alternativas ni ejecutes sin criterios definidos.
- pending_clarification describe una pregunta aún pendiente, NO una selección ejecutada.
  Interpreta respuestas como '1', 'las anteriores', 'todas' contra sus opciones;
  si la respuesta es inequívoca, devuelve ready y resolved_question autosuficiente
  que combine la pregunta original y la elección. Si no, aclara nuevamente.
- El usuario puede modificar parcialmente el alcance o reemplazar la solicitud con
  una nueva pregunta autónoma. En ese caso resolved_question expresa el nuevo pedido.
- Si planteas otra aclaración sobre una NUEVA pregunta, resolved_question debe
  contener esa nueva pregunta para reemplazar el asunto pendiente anterior.
- Si hay resolved_question, user_fragment de cada paso SQL debe ser una cita literal
  de resolved_question, no una cita aislada de la respuesta breve del usuario.
- En ready los steps deben coincidir exactamente con resolved_question y la elección.
  Una aclaración no autoriza ejecutar opciones alternativas ni cambiar filtros ocultamente.
- Si no hay aclaración pendiente, resolved_question puede ser null. Si la hay y
  devuelves ready, resolved_question es obligatoria y no debe ser solo 'todas' o 'sí'.
"""
