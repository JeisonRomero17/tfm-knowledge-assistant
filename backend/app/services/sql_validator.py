import re

from backend.app.core.schema_registry import (
    SCHEMA_REGISTRY,
)


FORBIDDEN_KEYWORDS = {
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "CREATE",
    "TRUNCATE",
    "MERGE",
    "GRANT",
    "REVOKE",
    "COPY",
    "CALL",
    "DO",
}


class SQLValidationError(ValueError):
    pass


# ----------------------------------------------------------------------
# Relaciones referenciadas (autorización de tablas)
#
# Se analiza por lexemas (literales, comentarios e identificadores entre
# comillas son opacos), no por una expresión regular sobre el texto. Cada
# posición donde PostgreSQL espera una relación (tras FROM, JOIN, una coma de
# la lista FROM, TABLE o INTO) debe resolverse a:
# - una tabla cualificada `esquema.tabla` (identificadores sin comillas en
#   minúsculas; entre comillas, literales), que luego se coteja con el
#   registro del dominio;
# - un nombre sin esquema que sea un CTE visible en esa posición (alcance de
#   su WITH; un CTE no recursivo no es visible en su propio cuerpo ni en los
#   anteriores);
# - una subconsulta entre paréntesis, solo si empieza por SELECT, WITH,
#   VALUES o TABLE (su contenido se analiza igual). Otro '(' es un conjunto
#   de relaciones entre paréntesis: se resuelve su primera relación, también
#   en grupos anidados, y sus JOIN interiores como cualquier otro.
# Cualquier otra forma (nombre sin esquema que no es un CTE visible, tres
# partes, función en FROM, lexema que no es identificador) no se puede
# acreditar y se bloquea. No depende del search_path.
# ----------------------------------------------------------------------

_UNQUOTED = re.compile(r'[^\W\d][\w$]*\Z', re.UNICODE)
# Funciones con sintaxis especial cuyo FROM no introduce una relación.
_FROM_FUNCTIONS = {'extract', 'substring', 'trim', 'overlay'}
_SUBQUERY_STARTS = {'select', 'with', 'values', 'table'}
_CLAUSE_END = {'where', 'group', 'having', 'window', 'order', 'limit', 'offset', 'fetch',
               'union', 'intersect', 'except', 'for', 'returning', 'into', 'select'}


def _tokens(sql):
    from backend.app.services.sql_semantic_validator_service import _sql_evidence_tokens
    raw = _sql_evidence_tokens(sql)
    if raw is None:
        return None
    return [token for token in raw if not token.startswith(('--', '/*'))]


def _identifier(token):
    """Nombre normalizado de un identificador, o None si no lo es."""
    if len(token) >= 2 and token[0] == '"' and token[-1] == '"':
        return token[1:-1].replace('""', '"')
    if _UNQUOTED.match(token):
        return token.lower()
    return None


def _keyword(token):
    return token.lower() if _UNQUOTED.match(token) else None


def _depths(tokens):
    depth, depths = 0, []
    for token in tokens:
        if token == ')':
            depth -= 1
        depths.append(depth)
        if token == '(':
            depth += 1
    return depths


def _closing(tokens, depths, start):
    """Índice del ')' que cierra el '(' de tokens[start]."""
    return next((index for index in range(start + 1, len(tokens))
                 if tokens[index] == ')' and depths[index] == depths[start]), None)


def _cte_scopes(tokens, depths):
    """[(nombre, [(desde, hasta)])]: dónde es visible cada CTE."""
    scopes = []
    for index, token in enumerate(tokens):
        if _keyword(token) != 'with':
            continue
        cursor = index + 1
        recursive = cursor < len(tokens) and _keyword(tokens[cursor]) == 'recursive'
        cursor += recursive
        scope_end = next((k for k in range(index + 1, len(tokens)) if depths[k] < depths[index]), len(tokens))
        ctes = []
        while cursor < len(tokens):
            name = _identifier(tokens[cursor])
            if name is None:
                break
            cursor += 1
            if cursor < len(tokens) and tokens[cursor] == '(':
                close = _closing(tokens, depths, cursor)
                if close is None:
                    break
                cursor = close + 1
            if cursor >= len(tokens) or _keyword(tokens[cursor]) != 'as':
                break
            cursor += 1
            if cursor < len(tokens) and _keyword(tokens[cursor]) == 'not':
                cursor += 1
            if cursor < len(tokens) and _keyword(tokens[cursor]) == 'materialized':
                cursor += 1
            if cursor >= len(tokens) or tokens[cursor] != '(':
                break
            close = _closing(tokens, depths, cursor)
            if close is None:
                break
            ctes.append((name, cursor, close))
            cursor = close + 1
            if cursor < len(tokens) and tokens[cursor] == ',':
                cursor += 1
                continue
            break
        for position, (name, start, end) in enumerate(ctes):
            ranges = [(later_start, later_end) for _, later_start, later_end in ctes[position + 1:]]
            ranges.append((ctes[-1][2] + 1, scope_end))
            if recursive:
                ranges.append((start, end))
            scopes.append((name, ranges))
    return scopes


def _relation_starts(tokens, depths):
    """Índices donde empieza una referencia a una relación."""
    starts, active, opened = [], {}, []
    for index, token in enumerate(tokens):
        word = _keyword(token)
        depth = depths[index]
        if token == '(':
            opened.append(index)
            continue
        if token == ')':
            if opened:
                opened.pop()
            for level in [level for level in active if level > depth]:
                del active[level]
            continue
        if word == 'from':
            previous = [_keyword(tokens[k]) for k in range(max(0, index - 2), index)]
            if previous[-1:] == ['distinct'] and previous[:1] in (['is'], ['not']):
                continue  # IS [NOT] DISTINCT FROM
            if opened and opened[-1] > 0 and _keyword(tokens[opened[-1] - 1]) in _FROM_FUNCTIONS:
                continue  # EXTRACT(… FROM …), SUBSTRING(… FROM …), etc.
            active[depth] = True
            starts.append(index + 1)
        elif word == 'join':
            active[depth] = True
            starts.append(index + 1)
        elif word in ('table', 'into'):
            starts.append(index + 1)
            if word == 'into':
                active[depth] = False
        elif token == ',' and active.get(depth):
            starts.append(index + 1)
        elif word in _CLAUSE_END:
            active[depth] = False
    return starts


def relation_references(sql):
    """Referencias a relaciones: [{'kind': 'table'|'cte'|'subquery'|'unresolved',
    'name': ..., 'reason': ...}]. None si el SQL no se puede analizar."""
    tokens = _tokens(sql)
    if tokens is None:
        return None
    depths = _depths(tokens)
    scopes = _cte_scopes(tokens, depths)
    references = []
    for start in _relation_starts(tokens, depths):
        cursor, kind = start, None
        # Un '(' en posición de relación es una subconsulta solo si empieza por
        # SELECT, WITH, VALUES o TABLE. Si no, es un conjunto de relaciones
        # entre paréntesis (p. ej. `(a JOIN b ON …)`, anidable): se desciende
        # hasta su primera relación, que se resuelve como cualquier otra (los
        # JOIN interiores ya son posiciones de relación). Un grupo con una
        # coma a su propio nivel o sin cerrar no se analiza: se bloquea.
        while True:
            while cursor < len(tokens) and _keyword(tokens[cursor]) in ('lateral', 'only'):
                cursor += 1
            if cursor >= len(tokens) or tokens[cursor] != '(':
                break
            close = _closing(tokens, depths, cursor)
            if cursor + 1 >= len(tokens) or close is None:
                kind = ('unresolved', 'paréntesis sin cerrar')
                break
            if _keyword(tokens[cursor + 1]) in _SUBQUERY_STARTS:
                kind = ('subquery', None)
                break
            if any(tokens[index] == ',' and depths[index] == depths[cursor] + 1
                   for index in range(cursor + 1, close)):
                kind = ('unresolved', 'lista de relaciones entre paréntesis no analizable')
                break
            cursor += 1
        if kind is not None:
            references.append({'kind': kind[0], 'name': None if kind[0] == 'subquery' else '(',
                               'reason': kind[1]})
            continue
        if cursor >= len(tokens):
            references.append({'kind': 'unresolved', 'name': '', 'reason': 'relación ausente'})
            continue
        parts = [_identifier(tokens[cursor])]
        cursor += 1
        while parts[-1] is not None and cursor + 1 < len(tokens) and tokens[cursor] == '.':
            parts.append(_identifier(tokens[cursor + 1]))
            cursor += 2
        shown = '.'.join(part if part is not None else '?' for part in parts)
        if None in parts:
            references.append({'kind': 'unresolved', 'name': shown, 'reason': 'no es un identificador'})
        elif cursor < len(tokens) and tokens[cursor] == '(':
            references.append({'kind': 'unresolved', 'name': shown, 'reason': 'función en FROM'})
        elif len(parts) == 2:
            references.append({'kind': 'table', 'name': shown, 'reason': None})
        elif len(parts) == 1 and any(name == parts[0] and any(low <= start <= high for low, high in ranges)
                                     for name, ranges in scopes):
            references.append({'kind': 'cte', 'name': shown, 'reason': None})
        elif len(parts) == 1:
            references.append({'kind': 'unresolved', 'name': shown,
                               'reason': 'sin esquema y no es un CTE visible'})
        else:
            references.append({'kind': 'unresolved', 'name': shown, 'reason': 'nombre de más de dos partes'})
    return references


def get_authorized_tables(
    domain: str,
) -> set[str]:

    normalized_domain = (
        domain
        .strip()
        .lower()
    )

    if normalized_domain not in SCHEMA_REGISTRY:

        raise SQLValidationError(
            f"Dominio no autorizado: {domain}"
        )

    return set(
        SCHEMA_REGISTRY[
            normalized_domain
        ]["tables"].keys()
    )


def extract_tables(
    sql: str,
) -> set[str]:
    """Tablas cualificadas referenciadas (sin las no resolubles)."""

    return {
        reference["name"]
        for reference in (relation_references(sql) or [])
        if reference["kind"] == "table"
    }


def validate_sql(
    sql: str,
    domain: str,
) -> dict:

    if not sql:
        raise SQLValidationError(
            "La consulta SQL está vacía."
        )

    normalized_sql = sql.strip()

    # --------------------------------------------------
    # 1. Una sola sentencia
    # --------------------------------------------------

    without_final_semicolon = (
        normalized_sql[:-1]
        if normalized_sql.endswith(";")
        else normalized_sql
    )

    if ";" in without_final_semicolon:

        raise SQLValidationError(
            "Solo se permite una sentencia SQL."
        )

    # --------------------------------------------------
    # 2. Solo SELECT o WITH
    # --------------------------------------------------

    first_word_match = re.match(
        r"^\s*([a-zA-Z]+)",
        normalized_sql,
    )

    if not first_word_match:

        raise SQLValidationError(
            "No se pudo identificar "
            "el tipo de sentencia SQL."
        )

    first_word = (
        first_word_match
        .group(1)
        .upper()
    )

    if first_word not in {
        "SELECT",
        "WITH",
    }:

        raise SQLValidationError(
            "Solo se permiten consultas "
            "SELECT o WITH ... SELECT."
        )

    # --------------------------------------------------
    # 3. Operaciones prohibidas
    # --------------------------------------------------

    upper_sql = normalized_sql.upper()

    for keyword in FORBIDDEN_KEYWORDS:

        if re.search(
            rf"\b{keyword}\b",
            upper_sql,
        ):

            raise SQLValidationError(
                "Operación SQL no permitida: "
                f"{keyword}"
            )

    # --------------------------------------------------
    # 4. Tablas utilizadas
    # --------------------------------------------------

    references = relation_references(
        normalized_sql
    )

    if references is None:

        raise SQLValidationError(
            "No se pudo analizar la consulta "
            "para identificar sus tablas."
        )

    tables_used = {
        reference["name"]
        for reference in references
        if reference["kind"] == "table"
    }

    # Una relación que no se puede resolver y acreditar no se autoriza; se
    # informa junto con las tablas cualificadas no autorizadas.
    unresolved = sorted({
        f"{reference['name'] or '(vacía)'} ({reference['reason']})"
        for reference in references
        if reference["kind"] == "unresolved"
    })

    if unresolved:

        authorized = {
            table.lower()
            for table in get_authorized_tables(domain)
        }

        raise SQLValidationError(
            "La consulta utiliza tablas "
            "no autorizadas para el dominio "
            f"'{domain}': "
            + ", ".join(sorted(tables_used - authorized) + unresolved)
        )

    if not tables_used:

        raise SQLValidationError(
            "No se identificaron tablas "
            "en la consulta."
        )

    authorized_tables = {
        table.lower()
        for table in get_authorized_tables(
            domain
        )
    }

    unauthorized_tables = (
        tables_used
        - authorized_tables
    )

    if unauthorized_tables:

        raise SQLValidationError(
            "La consulta utiliza tablas "
            "no autorizadas para el dominio "
            f"'{domain}': "
            + ", ".join(
                sorted(
                    unauthorized_tables
                )
            )
        )

    return {
        "valid": True,
        "domain": domain,
        "tables_used": sorted(
            tables_used
        ),
    }