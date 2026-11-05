"""Referencias documentales por posición (revisión 13, P2).

El revisor no copia texto documental: cita {fragment_id, fragment_hash,
sentence_from, sentence_to} sobre los fragmentos numerados que recibe, y el
backend reconstruye el texto exacto. Es el equivalente documental de
sql_lines:

- cada fragmento se identifica por su chunk_id (o una posición si no lo tiene),
  su versión y un hash SHA-256 de su texto exacto: una referencia a un
  fragmento ajeno, a otro texto (versión obsoleta) o fuera de rango se rechaza;
- las unidades se delimitan de forma determinista (saltos de línea y fin de
  frase o de elemento: '.', ';', ':', '!', '?' seguidos de espacio). El texto
  reconstruido es el tramo exacto del fragmento entre la primera y la última
  unidad citadas: literal por construcción, nunca una paráfrasis.

No interpreta el contenido: no sabe qué es una condición ni de qué dominio.
"""
import hashlib
import json
import re

from typing import Literal

from pydantic import BaseModel, Field, StrictInt

_BOUNDARY = re.compile(r'\n|(?<=[.;:!?])[ \t]+')


class DocumentRef(BaseModel):
    fragment_id: str = Field(description="fragment_id exacto del fragmento recibido.")
    fragment_hash: str = Field(description="fragment_hash exacto del fragmento recibido.")
    sentence_from: StrictInt = Field(description="Primera unidad citada (numeración del fragmento, desde 1).")
    sentence_to: StrictInt = Field(description="Última unidad citada, inclusive.")


def fragment_hash(text):
    return 'doc-' + hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]


def units(text):
    """Tramos (inicio, fin) de cada unidad, sin espacios en los extremos."""
    spans, start = [], 0
    for match in list(_BOUNDARY.finditer(text)) + [None]:
        end = match.start() if match else len(text)
        piece = text[start:end]
        if piece.strip():
            left = start + len(piece) - len(piece.lstrip())
            right = start + len(piece.rstrip())
            spans.append((left, right))
        if match:
            start = match.end()
    return spans


def _items(value, found):
    if isinstance(value, dict):
        if isinstance(value.get('text'), str):
            found.append(value)
        for child in value.values():
            if isinstance(child, (dict, list)):
                _items(child, found)
    elif isinstance(value, list):
        for child in value:
            _items(child, found)


def documentary_fragments(documentation_evidence, dependency_context):
    """Fragmentos documentales recibidos (evidencia histórica y dependencias
    actuales), sin duplicados por texto, con identidad, versión y hash."""
    found = []
    _items(documentation_evidence or [], found)
    if dependency_context:
        try:
            _items(json.loads(dependency_context), found)
        except (ValueError, TypeError):
            found.append({'text': str(dependency_context)})
    fragments, seen = [], set()
    for position, item in enumerate(found, start=1):
        text = item['text']
        digest = fragment_hash(text)
        if digest in seen:
            continue
        seen.add(digest)
        fragments.append({
            'fragment_id': str(item.get('chunk_id') or f'fragment-{position}'),
            'version': item.get('version'),
            'page_id': item.get('page_id'),
            'fragment_hash': digest,
            'text': text,
            'units': units(text),
        })
    return fragments


def render_fragments(fragments):
    """Lo que recibe el revisor: unidades numeradas de cada fragmento."""
    return [{
        'fragment_id': fragment['fragment_id'], 'version': fragment['version'],
        'fragment_hash': fragment['fragment_hash'],
        'sentences': [[number, fragment['text'][start:end]]
                      for number, (start, end) in enumerate(fragment['units'], start=1)],
    } for fragment in fragments]


def resolve_document_ref(ref, fragments):
    """(texto exacto, None) o (None, motivo del rechazo)."""
    candidates = [fragment for fragment in fragments if fragment['fragment_id'] == ref.fragment_id]
    if not candidates:
        return None, f"fragmento {ref.fragment_id} ajeno a los recibidos"
    fragment = next((item for item in candidates if item['fragment_hash'] == ref.fragment_hash), None)
    if fragment is None:
        return None, f"hash {ref.fragment_hash} obsoleto o distinto del fragmento {ref.fragment_id} recibido"
    count = len(fragment['units'])
    if not 1 <= ref.sentence_from <= count or not 1 <= ref.sentence_to <= count:
        return None, f"unidades {ref.sentence_from}-{ref.sentence_to} fuera de rango (1-{count})"
    if ref.sentence_from > ref.sentence_to:
        return None, f"rango invertido {ref.sentence_from}-{ref.sentence_to}"
    start = fragment['units'][ref.sentence_from - 1][0]
    end = fragment['units'][ref.sentence_to - 1][1]
    return fragment['text'][start:end], None


def resolve_document_refs(refs, fragments):
    """(textos, None) si todas son válidas; (None, motivo) si falta alguna o una falla."""
    if not refs:
        return None, "sin referencias documentales"
    texts = []
    for ref in refs:
        text, error = resolve_document_ref(ref, fragments)
        if error:
            return None, error
        texts.append(text)
    return texts, None


# Solape mínimo, en caracteres, para tratar el final de un fragmento y el
# comienzo de otro como el mismo tramo de la página (troceado con solape).
MIN_OVERLAP = 40


def fragment_overlap(first, second):
    """Longitud del solape exacto entre el final de `first` y el comienzo de
    `second` (el sufijo más largo de uno que es prefijo del otro), o 0.

    Solo si el tramo común tiene al menos MIN_OVERLAP caracteres y los dos
    fragmentos no declaran páginas distintas. Es posicional: identifica los
    mismos caracteres de la página, no textos iguales en otro lugar."""
    if first is second or (first.get('page_id') and second.get('page_id')
                           and str(first['page_id']) != str(second['page_id'])):
        return 0
    a, b = first['text'], second['text']
    for size in range(min(len(a), len(b)) - 1, MIN_OVERLAP - 1, -1):
        if a[-size:] == b[:size]:
            return size
    return 0


def _covered_spans(refs, fragments):
    """{fragment_hash: [(inicio, fin)]} de las unidades citadas por referencias
    válidas, más los mismos caracteres en los fragmentos solapados."""
    spans = {fragment['fragment_hash']: [] for fragment in fragments}
    for ref in refs:
        if resolve_document_ref(ref, fragments)[1]:
            continue
        fragment = next(item for item in fragments if item['fragment_hash'] == ref.fragment_hash)
        spans[fragment['fragment_hash']].extend(fragment['units'][ref.sentence_from - 1:ref.sentence_to])
    direct = {key: list(value) for key, value in spans.items()}
    for first in fragments:
        for second in fragments:
            size = fragment_overlap(first, second)
            if not size:
                continue
            offset = len(first['text']) - size  # carácter i de second = carácter offset + i de first
            for start, end in direct[first['fragment_hash']]:
                start, end = max(start, offset), min(end, len(first['text']))
                if start < end:
                    spans[second['fragment_hash']].append((start - offset, end - offset))
            for start, end in direct[second['fragment_hash']]:
                end = min(end, size)
                if start < end:
                    spans[first['fragment_hash']].append((start + offset, end + offset))
    return spans


UNIT_STATUSES = ("non_condition", "implemented", "not_implemented", "not_applicable", "undetermined")


class UnitDecision(BaseModel):
    """Decisión del revisor sobre UNA unidad numerada del texto recibido."""
    status: Literal[UNIT_STATUSES] = Field(description=(
        "non_condition: no condiciona el cálculo de este criterio (título, introducción, otro tema). "
        "implemented: el SQL la aplica; evidence_ids cita el código. not_implemented: el SQL no la "
        "aplica o la contradice; evidence_ids cita el código examinado. not_applicable: regla o rama "
        "que no aplica a la selección vigente. undetermined: no puedes decidirlo."))
    evidence_ids: list[str] = Field(description=(
        "Con implemented, los evidence_id que la aplican; con not_implemented, los del código examinado "
        "que la contradice o donde tendría que aplicarse; si no, []."))
    reason: str = Field(description="Motivo breve; obligatorio salvo con non_condition.")


UNITS_DESCRIPTION = (
    "Una decisión por CADA unidad numerada de CADA fragmento de document_fragments. Las unidades que "
    "forman una misma regla (p. ej. la etiqueta y el valor de una fila de tabla) llevan la decisión de "
    "esa regla; las repetidas por solape entre fragmentos, la misma decisión en ambos.")


def unit_checklist_model(fragments):
    """Modelo estricto con una propiedad OBLIGATORIA por unidad (fragment_<n>.u<k>)
    cuyo valor es una UnitDecision: el esquema impide omitir unidades y no hay
    una segunda representación (rangos) que pueda contradecirla. El backend no
    decide ningún valor. Las descripciones van en los modelos, no en los
    campos: un $ref con claves hermanas haría que el SDK incrustara la
    definición."""
    from pydantic import create_model
    fields = {}
    for position, fragment in enumerate(fragments, start=1):
        units_model = create_model(
            f"UnitsFragment{position}",
            __doc__=f"{fragment['fragment_id']} ({fragment['fragment_hash']}): u<n> decide la unidad n.",
            **{f"u{number}": (UnitDecision, ...) for number in range(1, len(fragment['units']) + 1)})
        fields[f"fragment_{position}"] = (units_model, ...)
    return create_model("UnitChecklist", __doc__=UNITS_DESCRIPTION, **fields)


def unit_decisions(checklist, fragments):
    """{fragment_hash: [UnitDecision de u1, u2, …]} de una lista por unidad."""
    return {fragment['fragment_hash']: [getattr(getattr(checklist, f"fragment_{position}"), f"u{number}")
                                        for number in range(1, len(fragment['units']) + 1)]
            for position, fragment in enumerate(fragments, start=1)}


def overlapping_units(fragments):
    """Pares de unidades que son los MISMOS caracteres de la página en dos
    fragmentos solapados (fragment_overlap): unidad completa en ambos, mismo
    tramo. Las unidades cortadas por el troceado no forman pareja."""
    pairs = []
    for first in fragments:
        for second in fragments:
            size = fragment_overlap(first, second)
            if not size:
                continue
            offset = len(first['text']) - size
            first_units = {span: number for number, span in enumerate(first['units'], start=1)}
            for number, (start, end) in enumerate(second['units'], start=1):
                if end <= size and (start + offset, end + offset) in first_units:
                    pairs.append((first, first_units[(start + offset, end + offset)], second, number))
    return pairs


def _inside(fragment, start, end, spans):
    text = fragment['text'][start:end]
    return all(character.isspace() or any(a <= start + i < b for a, b in spans) for i, character in enumerate(text))


def uncovered_units(fragment_hashes, refs, fragments):
    """Unidades de los fragmentos indicados que ninguna referencia cubre.

    La cobertura es POSICIONAL: una unidad queda cubierta si cada carácter no
    blanco de su tramo está dentro de una unidad citada del mismo fragmento o,
    en un solape exacto con otro fragmento (fragment_overlap), dentro de una
    unidad citada de ese otro fragmento en los mismos caracteres de la página.
    Un texto igual en otra posición (p. ej. una etiqueta repetida de una
    tabla) no cubre nada. Una unidad cortada por el troceado queda cubierta por
    la unidad completa del otro fragmento, nunca al revés."""
    spans = _covered_spans(refs, fragments)
    missing = []
    for fragment in fragments:
        if fragment['fragment_hash'] not in fragment_hashes:
            continue
        covered = spans[fragment['fragment_hash']]
        for number, (start, end) in enumerate(fragment['units'], start=1):
            text = fragment['text'][start:end]
            if any(not character.isspace() and not any(a <= start + i < b for a, b in covered)
                   for i, character in enumerate(text)):
                missing.append((fragment['fragment_id'], number, text))
    return missing
