"""Vínculo entre los valores declarados en la síntesis y las filas de la evidencia.

Comprobación limitada, no una garantía de atribución: detecta dos contradicciones cuando la frase nombra de forma
inequívoca una fila de una evidencia SQL o Monday citada con dos o más filas. Lo que no sabe leer no lo valida ni lo
bloquea: lo cuenta como no comprobado. No interpreta lenguaje natural general.
"""
import re
from collections import Counter, namedtuple

from backend.app.services.synthesis_service import SynthesisService

Row = namedtuple("Row", "evidence_id cells data")

VALUE_CONTRADICTION = "contradiccion_valor"
LABEL_CONTRADICTION = "contradiccion_etiqueta"
BLOCKING = {VALUE_CONTRADICTION, LABEL_CONTRADICTION}
NOT_CHECKED = {"sin_entidad", "varias_entidades", "filas_no_unicas", "no_interpretable_comparacion"}

# Con estas expresiones la frase puede afirmar otra relación que «esta entidad tiene este valor».
NOT_A_PLAIN_ASSIGNMENT = re.compile(
    r"(?<!\w)(no|sin|ning[uú]n[oa]?|excepto|salvo|distint[oa]s?|diferente|a diferencia|supera\w*|m[aá]s de|menos de|"
    r"mayor|menor|al menos|como m[aá]ximo|hasta|frente a|respecto|igual que|aproximadamente|cerca de)(?!\w)",
    re.IGNORECASE,
)
SENTENCE = re.compile(r"(?<=[.!?])\s+")
CLAUSE = re.compile(r"[,;]|\s+y\s+|\s+e\s+(?=[^\W\d_])")
LIST_MARKER = re.compile(r"^\s*(?:[-*•]\s+|\d+[.)]\s+)")


def _tokens(text):
    return SynthesisService._value_tokens(text)


def _is_identity_cell(value):
    if not isinstance(value, str) or not value.strip():
        return False
    tokens = _tokens(value)
    return not tokens or (len(tokens) == 1 and tokens[0][0] == "identifier")


def _tables(evidence_index, cited):
    """Filas por paso: las de una evidencia SQL o los elementos Monday del paso, solo de evidencia citada."""
    found = {}
    for evidence_id, item in evidence_index.items():
        if evidence_id not in cited:
            continue
        data = item.get("data")
        if item.get("tool") == "sql_query" and isinstance(data, dict) and isinstance(data.get("rows"), list):
            for row in data["rows"]:
                if isinstance(row, dict):
                    found.setdefault(item["step_id"], []).append(Row(evidence_id, row, row))
        elif item.get("tool") == "monday_search" and isinstance(data, dict) and "name" in data:
            cells = {"name": data.get("name")}
            cells.update({column.get("id"): column.get("text") for column in data.get("column_values") or []})
            found.setdefault(item["step_id"], []).append(Row(evidence_id, cells, data))
    return {step: rows for step, rows in found.items() if len(rows) >= 2}


def _identity_columns(rows):
    values = {}
    for row in rows:
        for column, value in row.cells.items():
            if _is_identity_cell(value):
                values.setdefault(column, set()).add(value)
    return {column: found for column, found in values.items() if len(found) > 1}


def _key_columns(rows, columns):
    return {column for column in columns
            if len({row.cells.get(column) for row in rows}) == len(rows) and all(row.cells.get(column) for row in rows)}


def _mentions(unit, columns):
    """{columna: {valores}}, con el texto más largo primero para que un nombre no cuente como otro más corto."""
    by_value = {}
    for column, values in columns.items():
        for value in values:
            by_value.setdefault(value, set()).add(column)
    taken, found = [], {}
    for value in sorted(by_value, key=len, reverse=True):
        spans = [match.span() for match in re.finditer(r"(?<![\w-])" + re.escape(value) + r"(?![\w-])", unit)]
        spans = [span for span in spans if not any(span[0] < end and start < span[1] for start, end in taken)]
        if spans:
            taken.extend(spans)
            for column in by_value[value]:
                found.setdefault(column, set()).add(value)
    return found


def _resolve(unit, rows, columns, keys):
    found = _mentions(unit, columns)
    if not found:
        return "ninguna", None
    if any(len(values) > 1 for values in found.values()):
        return "varias", None
    sets = [{i for i, row in enumerate(rows) if row.cells.get(column) in values} for column, values in found.items()]
    current = set.intersection(*sets)
    if current:
        return "fila", current
    is_key_and_label = len(found) == 2 and any(column in keys for column in found)
    return ("conflicto_etiqueta" if is_key_and_label else "varias"), None


def _units(answer):
    for line in (answer or "").splitlines():
        line = LIST_MARKER.sub("", line.replace("|", " ").replace("**", "").strip()).strip()
        for sentence in SENTENCE.split(line):
            if sentence.strip():
                yield sentence.strip()


def _split(sentence, rows, columns, keys):
    status, bound = _resolve(sentence, rows, columns, keys)
    if status == "varias" or (status == "fila" and len(bound) > 1):
        parts = [part.strip() for part in CLAUSE.split(sentence) if part and part.strip()]
        # Solo se separa si cada parte con valor nombra su entidad y viceversa: «A y B tienen 1 y 2» no se reparte.
        if len(parts) > 1 and all(bool(SynthesisService._answer_values(p)) == bool(_mentions(p, columns)) for p in parts):
            return parts
    return [sentence]


def _field_matches(row, field, token):
    value = row.data.get(field)
    if value is None or isinstance(value, bool):
        return False
    return any(SynthesisService._same_token(item, token) for item in _tokens(str(value)))


def _classify(token, claims, evidence_ids, status, bound, rows, negated):
    """(clase, declaración de referencia o None)."""
    if any(claim.source == "derivation" for claim in claims):
        return "derivado", None
    if any(claim.source == "question_parameter" for claim in claims):
        return "parametro", None
    claims = [claim for claim in claims if claim.reference and claim.reference.evidence_id in evidence_ids
              and not claim.reference.field.startswith("result_summary.")]
    if not claims:
        return "otra_fuente", None
    # Una referencia que ya no acredita el valor (campo inexistente u otro valor) la rechaza su comprobación propia.
    claims = [claim for claim in claims if any(_field_matches(row, claim.reference.field, token) for row in rows)]
    if not claims:
        return "referencia_invalida", None
    if status == "ninguna":
        return "sin_entidad", claims[0]
    if status != "fila":
        return "varias_entidades", claims[0]
    matched = any(_field_matches(rows[i], claim.reference.field, token) for i in bound for claim in claims)
    if len(bound) > 1:
        return "filas_no_unicas", claims[0]  # la frase no identifica una sola fila: no es inequívoca
    if matched:
        return "vinculado", claims[0]
    return ("no_interpretable_comparacion" if negated else VALUE_CONTRADICTION), claims[0]


def analyze(generation, evidence_index):
    """Hallazgos {clase, unidad, valor, evidence_id, campo, step_id} del cuerpo de la síntesis."""
    cited = set(generation.used_evidence_ids) | {e for operation in generation.operations for e in operation.evidence_ids}
    findings = []
    for step, rows in _tables(evidence_index, cited).items():
        columns = _identity_columns(rows)
        keys = _key_columns(rows, columns)
        evidence_ids = {row.evidence_id for row in rows}
        for sentence in _units(generation.answer):
            for unit in _split(sentence, rows, columns, keys):
                status, bound = _resolve(unit, rows, columns, keys)
                negated = bool(NOT_A_PLAIN_ASSIGNMENT.search(unit))
                if status == "conflicto_etiqueta":
                    findings.append({"clase": "no_interpretable_comparacion" if negated else LABEL_CONTRADICTION, "unidad": unit,
                                     "valor": None, "evidence_id": None, "campo": None, "step_id": step})
                for token in SynthesisService._answer_values(unit):
                    claims = [claim for claim in generation.value_claims
                              if any(SynthesisService._same_token(item, token) for item in _tokens(claim.text))]
                    kind, claim = _classify(token, claims, evidence_ids, status, bound, rows, negated)
                    findings.append({"clase": kind, "unidad": unit, "valor": token[2], "step_id": step,
                                     "evidence_id": claim.reference.evidence_id if claim else None,
                                     "campo": claim.reference.field if claim else None})
    return findings


def summary(findings):
    """Recuentos para el log: nunca valores ni texto de la respuesta."""
    counts = Counter(item["clase"] for item in findings)
    return {"clases": dict(sorted(counts.items())),
            "contradicciones": sum(counts[name] for name in BLOCKING),
            "no_comprobados": sum(counts[name] for name in NOT_CHECKED)}
