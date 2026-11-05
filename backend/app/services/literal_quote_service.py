"""Comprobación común de citas literales, con políticas explícitas por contexto.

Una cita es literal si su contenido aparece en la fuente. Cada política fija
qué diferencias de PRESENTACIÓN se toleran; nunca se tolera una paráfrasis:
- no se cambian palabras, orden, acentos ni puntuación interior;
- una cifra no puede formar parte de un número mayor de la fuente: "4 horas"
  no es una cita de "24 horas";
- cuando la cita se conserva como dato, se devuelve el tramo exacto de la
  fuente, no la versión del modelo.

Las citas de SQL no usan este módulo. Los revisores SQL citan referencias a
líneas del candidato y el backend reconstruye el fragmento
(sql_semantic_validator_service.resolve_sql_refs); sql_fragment_matches, con
lexemas exactos, queda para comparar texto SQL cuando hace falta.
"""

import json
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class QuotePolicy:
    name: str
    # Mayúsculas: solo para texto natural del usuario.
    case_insensitive: bool
    # Comillas envolventes y cita codificada como cadena JSON.
    strip_wrappers: bool
    # ¿…? añadidos al separar una subpregunta.
    question_marks: bool
    # Escapes \n, \r y \t escritos literalmente por el modelo.
    escaped_whitespace: bool


# Texto escrito por el usuario (pregunta, fragmentos y declaraciones derivadas).
USER_TEXT = QuotePolicy("user_text", case_insensitive=True, strip_wrappers=True,
                        question_marks=True, escaped_whitespace=False)
# Evidencia documental recuperada: las mayúsculas pueden distinguir códigos.
DOCUMENT = QuotePolicy("document", case_insensitive=False, strip_wrappers=True,
                       question_marks=False, escaped_whitespace=True)
# Texto redactado por el modelo y citado por otro revisor.
MODEL_TEXT = QuotePolicy("model_text", case_insensitive=False, strip_wrappers=False,
                         question_marks=False, escaped_whitespace=False)

_WRAPPERS = {'"': '"', "'": "'", "“": "”", "‘": "’", "«": "»"}


def _candidates(quote, policy):
    text = (quote or "").strip()
    if policy.strip_wrappers and len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        try:
            decoded = json.loads(text)
            if isinstance(decoded, str):
                text = decoded.strip()
        except (ValueError, TypeError):
            pass
    if policy.escaped_whitespace:
        for escaped, whitespace in (("\\n", "\n"), ("\\r", "\r"), ("\\t", "\t")):
            text = text.replace(escaped, whitespace)
    if policy.strip_wrappers:
        while len(text) >= 2 and _WRAPPERS.get(text[0]) == text[-1]:
            text = text[1:-1].strip()
    candidates = [text]
    if policy.question_marks:
        unwrapped = text.removeprefix("¿").removesuffix("?").strip()
        if unwrapped != text:
            candidates.append(unwrapped)
    return [candidate for candidate in candidates if candidate]


def _pattern(candidate):
    """Mismas palabras y puntuación, separadas por cualquier espacio. Una cifra
    en un extremo no puede continuar un número de la fuente."""
    body = r"\s+".join(re.escape(word) for word in candidate.split())
    before = r"(?<![\d.,])" if candidate[0].isdigit() else ""
    after = r"(?![\d])(?![.,]\d)" if candidate[-1].isdigit() else ""
    return before + body + after


def _spans(quote, source, policy):
    """Tramos exactos de la fuente que coinciden, por orden de candidato."""
    if not isinstance(source, str) or not source:
        return []
    for candidate in _candidates(quote, policy):
        pattern = _pattern(candidate)
        exact = re.search(pattern, source)
        if exact:
            return [exact.group(0)]
        if policy.case_insensitive:
            spans = list(dict.fromkeys(
                match.group(0) for match in re.finditer(pattern, source, re.IGNORECASE)))
            if spans:
                return spans
    return []


def find_literal(quote, source, policy):
    """Tramo exacto de la fuente que corresponde a la cita, o None.

    Si solo coincide sin distinguir mayúsculas y hay varios tramos distintos,
    la cita es ambigua y devuelve None: no se elige uno.
    """
    spans = _spans(quote, source, policy)
    return spans[0] if len(spans) == 1 else None


def presentation_text(quote, policy):
    """La cita sin la presentación que la política tolera (comillas, cadena
    JSON, espacios repetidos), para registrarla o mostrarla."""
    candidates = _candidates(quote, policy)
    return " ".join(candidates[0].split()) if candidates else ""


def is_literal(quote, sources, policy):
    """La cita aparece en alguna de las fuentes según la política."""
    if isinstance(sources, str):
        sources = [sources]
    return any(_spans(quote, source, policy) for source in sources)
