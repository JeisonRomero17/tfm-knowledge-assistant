"""Prototipo del vínculo entre valores declarados y filas de la evidencia (NO es código de producción).

Clasifica cada valor del cuerpo sin decidir nada por el caso. Solo dos clases serían defectos que bloquean:
- contradiccion_valor: la unidad nombra una entidad y el campo DECLARADO de esa fila no contiene el valor.
- contradiccion_etiqueta: la unidad nombra una clave única y una etiqueta que no pertenece a esa fila.
El resto no es una contradicción comprobada: se registra y no bloquea.

La segmentación es una protección adicional: no garantiza la atribución.
"""
import re
from collections import namedtuple

from backend.app.services.synthesis_service import SynthesisService as S

Row = namedtuple('Row', 'evidence_id index cells data')
BLOCKING = {'contradiccion_valor', 'contradiccion_etiqueta'}
# Una frase con estas expresiones puede afirmar una relación distinta de «esta entidad tiene este valor».
NOT_A_PLAIN_ASSIGNMENT = re.compile(
    r'(?<!\w)(no|sin|ning[uú]n[oa]?|excepto|salvo|distint[oa]s?|diferente|a diferencia|supera\w*|m[aá]s de|menos de|'
    r'mayor|menor|al menos|como m[aá]ximo|hasta|frente a|respecto|igual que|aproximadamente|cerca de)(?!\w)', re.IGNORECASE)
SENTENCE = re.compile(r'(?<=[.!?])\s+')
CLAUSE = re.compile(r'[,;]|\s+y\s+|\s+e\s+(?=[^\W\d_])')


def is_identity_cell(value):
    if not isinstance(value, str) or not value.strip():
        return False
    tokens = S._value_tokens(value)
    return not tokens or (len(tokens) == 1 and tokens[0][0] == 'identifier')


def tables(evidence_index, cited):
    """Filas por paso: las de una evidencia SQL o los elementos Monday del paso. Solo evidencia citada."""
    found = {}
    for evidence_id, item in evidence_index.items():
        if evidence_id not in cited:
            continue
        data = item.get('data')
        if item.get('tool') == 'sql_query' and isinstance(data, dict) and isinstance(data.get('rows'), list):
            for index, row in enumerate(data['rows']):
                if isinstance(row, dict):
                    found.setdefault(item['step_id'], []).append(Row(evidence_id, index, row, row))
        elif item.get('tool') == 'monday_search' and isinstance(data, dict) and 'name' in data:
            cells = {'name': data.get('name')}
            cells.update({column.get('id'): column.get('text') for column in data.get('column_values') or []})
            found.setdefault(item['step_id'], []).append(Row(evidence_id, None, cells, data))
    return {step: rows for step, rows in found.items() if len(rows) >= 2}


def identity_columns(rows):
    values = {}
    for row in rows:
        for column, value in row.cells.items():
            if is_identity_cell(value):
                values.setdefault(column, set()).add(value)
    return {column: found for column, found in values.items() if len(found) > 1}


def key_columns(rows, columns):
    return {column for column in columns
            if len({row.cells.get(column) for row in rows}) == len(rows) and all(row.cells.get(column) for row in rows)}


def mentions(unit, columns):
    """{columna: {valores}} con el texto más largo primero: «Ana María» no cuenta también como «Ana»."""
    by_value = {}
    for column, values in columns.items():
        for value in values:
            by_value.setdefault(value, set()).add(column)
    taken, found = [], {}
    for value in sorted(by_value, key=len, reverse=True):
        spans = [m.span() for m in re.finditer(r'(?<![\w-])' + re.escape(value) + r'(?![\w-])', unit)]
        spans = [s for s in spans if not any(s[0] < e and b < s[1] for b, e in taken)]
        if spans:
            taken.extend(spans)
            for column in by_value[value]:
                found.setdefault(column, set()).add(value)
    return found


def resolve(unit, rows, columns, keys):
    """('ninguna', None) | ('varias', None) | ('conflicto_etiqueta', None) | ('fila', filas)"""
    found = mentions(unit, columns)
    if not found:
        return 'ninguna', None
    if any(len(values) > 1 for values in found.values()):
        return 'varias', None
    sets = {column: {i for i, row in enumerate(rows) if row.cells.get(column) in values} for column, values in found.items()}
    current = set.intersection(*sets.values())
    if current:
        return 'fila', current
    key_found = [column for column in found if column in keys]
    return ('conflicto_etiqueta' if key_found and len(found) == 2 else 'varias'), None


def units(body):
    for line in body.splitlines():
        line = line.replace('|', ' ').replace('**', '').strip().lstrip('-*• ').strip()
        for sentence in SENTENCE.split(line):
            if sentence.strip():
                yield sentence.strip()


def split_if_needed(sentence, rows, columns, keys):
    status, _ = resolve(sentence, rows, columns, keys)
    if status == 'varias' or (status == 'fila' and len(resolve(sentence, rows, columns, keys)[1]) > 1):
        parts = [part.strip() for part in CLAUSE.split(sentence) if part and part.strip()]
        # Solo se separa si cada parte con valor nombra su entidad y viceversa. «A y B tienen 1 y 2» no se puede
        # repartir por posición: queda como no interpretable.
        coherent = all(bool(S._answer_values(part)) == bool(mentions(part, columns)) for part in parts)
        if len(parts) > 1 and coherent:
            return parts
    return [sentence]


def field_matches(row, field, token):
    value = row.data.get(field) if isinstance(row.data, dict) else None
    if value is None or isinstance(value, bool):
        return False
    return any(S._same_token(item, token) for item in S._value_tokens(str(value)))


def analyze(body, generation, evidence_index):
    """Lista de hallazgos {clase, unidad, valor, evidencia, campo}."""
    cited = set(generation.used_evidence_ids) | {e for op in generation.operations for e in op.evidence_ids}
    findings = []
    for step, rows in tables(evidence_index, cited).items():
        columns = identity_columns(rows)
        keys = key_columns(rows, columns)
        evidence_ids = {row.evidence_id for row in rows}
        for sentence in units(body):
            for unit in split_if_needed(sentence, rows, columns, keys):
                tokens = S._answer_values(unit)
                status, bound = resolve(unit, rows, columns, keys)
                negated = bool(NOT_A_PLAIN_ASSIGNMENT.search(unit))
                if status == 'conflicto_etiqueta':
                    findings.append({'clase': 'no_interpretable_comparacion' if negated else 'contradiccion_etiqueta',
                                     'unidad': unit, 'valor': None, 'evidencia': step, 'campo': None})
                for token in tokens:
                    claims = [c for c in generation.value_claims if any(S._same_token(t, token) for t in S._value_tokens(c.text))]
                    if any(c.source == 'derivation' for c in claims):
                        kind = 'derivado'
                    elif any(c.source == 'question_parameter' for c in claims):
                        kind = 'parametro'
                    else:
                        claims = [c for c in claims if c.reference and c.reference.evidence_id in evidence_ids
                                  and not c.reference.field.startswith('result_summary.')]
                        if not claims:
                            # Declarado sobre otra fuente (documento, tamaño del resultado): no es un valor de estas filas.
                            findings.append({'clase': 'otra_fuente', 'unidad': unit, 'valor': token[2], 'evidencia': step, 'campo': None})
                            continue
                        if status == 'ninguna':
                            kind = 'sin_entidad'
                        elif status != 'fila':
                            kind = 'varias_entidades'
                        elif any(field_matches(rows[i], c.reference.field, token) for i in bound for c in claims):
                            kind = 'vinculado'
                        elif negated:
                            kind = 'no_interpretable_comparacion'
                        else:
                            kind = 'contradiccion_valor'
                    findings.append({'clase': kind, 'unidad': unit, 'valor': token[2], 'evidencia': step,
                                     'campo': claims[0].reference.field if claims and claims[0].reference else None})
    return findings


def blocking(findings):
    return [item for item in findings if item['clase'] in BLOCKING]
