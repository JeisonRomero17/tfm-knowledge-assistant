"""Solicitud de orden de la petición actual (Q3, revisión 12).

El plan de salida (LLM) declara una de cuatro clases y su evidencia; este
módulo decide, de forma determinista, la clase efectiva y su procedencia:

- explicit / implicit_selection: solo con una cita literal de la pregunta
  actual (USER_TEXT); si no, undetermined.
- none_by_interpretation: SIEMPRE es una interpretación del LLM. Las
  comprobaciones léxicas y de contexto solo pueden degradarla a
  undetermined; superarlas no la convierte en prueba de que el usuario no
  pidió orden.
- undetermined.

El contexto de la petición (salida de la petición anterior, salida de esta)
lo registra el orquestador por paso SQL; sin contexto, una interpretación de
«sin orden» se degrada a undetermined.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import re
import unicodedata

from backend.app.services.literal_quote_service import USER_TEXT, is_literal

ORDERING_KINDS = ("explicit", "implicit_selection", "none_by_interpretation", "undetermined")

# Lista cerrada e incompleta por naturaleza: solo degrada, nunca acredita.
_ORDERING_TERMS = re.compile(
    r"\b(orden\w*|ascendente\w*|descendente\w*|primer\w*|ultim\w*|mayor\w*|menor\w*|"
    r"top|ranking\w*|reciente\w*|antigu\w*|mas|menos)\b"
)

_STEP_CONTEXTS = ContextVar("sql_ordering_step_contexts", default=None)
_CURRENT_CONTEXT = ContextVar("sql_ordering_context", default=None)


def ordering_context_scope(function):
    """Cada petición empieza sin contextos de orden y los limpia al terminar."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        token = _STEP_CONTEXTS.set({})
        try:
            return function(*args, **kwargs)
        finally:
            _STEP_CONTEXTS.reset(token)
    return wrapped


def remember_step_context(step_id, context):
    contexts = _STEP_CONTEXTS.get()
    if contexts is not None:
        contexts[step_id] = context


@contextmanager
def step_ordering_context(step_id):
    token = _CURRENT_CONTEXT.set((_STEP_CONTEXTS.get() or {}).get(step_id))
    try:
        yield
    finally:
        _CURRENT_CONTEXT.reset(token)


def current_ordering_context():
    return _CURRENT_CONTEXT.get()


def step_context_from_state(candidate, previous, scope_id):
    """Contexto de salida de un paso: textos de la salida de esta petición y
    si la petición anterior declaró alguna salida (orden, límite o columnas)."""
    current = ((candidate or {}).get("request_output") or {}).get(scope_id) or {}
    return {
        "current_output_texts": [
            text for item in current.values() if isinstance(item, dict)
            for text in (item.get("evidence_quote"), item.get("statement")) if isinstance(text, str)
        ],
        "previous_request_output": bool((previous or {}).get("request_output")),
    }


def _ordering_terms(text):
    normalized = "".join(char for char in unicodedata.normalize("NFKD", (text or "").lower())
                         if not unicodedata.combining(char))
    return sorted({match.group(1) for match in _ORDERING_TERMS.finditer(normalized)})


def _field(item, name):
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


def ordering_decision(declared, current_question, context):
    """Decisión registrable: declarado, efectivo, base, evidencia verificada,
    comprobaciones de coherencia y motivo de degradación."""
    kind = _field(declared, "kind") if declared is not None else None
    declared_evidence = _field(declared, "evidence") if declared is not None else None
    evidence = [{"source": _field(item, "source"), "quote": _field(item, "quote")}
                for item in (declared_evidence if isinstance(declared_evidence, (list, tuple)) else [])]
    for item in evidence:
        item["verified"] = (item["source"] == "current_question" and isinstance(item["quote"], str)
                            and is_literal(item["quote"], current_question or "", USER_TEXT))
    decision = {"declared": kind, "effective": "undetermined", "basis": None, "evidence": evidence,
                "consistency_checks": None, "demoted_reason": None}

    if kind not in ORDERING_KINDS:
        decision["demoted_reason"] = "el plan de salida no declaró la solicitud de orden"
    elif kind in ("explicit", "implicit_selection"):
        if evidence and all(item["verified"] for item in evidence):
            decision.update({"effective": kind, "basis": "user_literal"})
        else:
            # Una cita heredada no se puede verificar en este paso.
            decision["demoted_reason"] = "evidencia no literal en la pregunta actual o no verificable"
    elif kind == "none_by_interpretation":
        checks = {
            "ordering_terms_in_question": _ordering_terms(current_question),
            "ordering_terms_in_current_output": sorted({
                term for text in ((context or {}).get("current_output_texts") or [])
                for term in _ordering_terms(text)}),
            "previous_request_output": (context or {}).get("previous_request_output"),
            "context_available": context is not None,
        }
        decision["consistency_checks"] = checks
        if not checks["context_available"]:
            decision["demoted_reason"] = "sin contexto de la petición"
        elif checks["ordering_terms_in_question"] or checks["ordering_terms_in_current_output"]:
            decision["demoted_reason"] = "términos de ordenación en la petición"
        elif checks["previous_request_output"]:
            decision["demoted_reason"] = "la petición anterior declaró una salida que podría heredarse"
        else:
            decision.update({"effective": "none_by_interpretation", "basis": "llm_interpretation"})
    else:
        decision["demoted_reason"] = "declarado indeterminado"
    return decision
