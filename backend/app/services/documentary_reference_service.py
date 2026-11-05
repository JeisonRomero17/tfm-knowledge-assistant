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


# Revisión 18: la lista de decisiones por unidad (UnitDecision, unit_checklist_model, unit_decisions) y la
# cobertura por fragmento (uncovered_units) se retiraron con la revisión documental unidad a unidad. Las
# reglas se extraen de la estructura de la página (documentary_rule_service). Se conservan las referencias
# por posición y el solape entre fragmentos.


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
