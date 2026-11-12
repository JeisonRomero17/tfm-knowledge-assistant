"""Hechos deterministas del SQL candidato para la revisión de operación.

No deciden la validez ni anulan al revisor: aportan datos verificados por
estructura. Cualquier construcción no soportada produce status=unknown.

- grouping_identity: linaje de cada columna del GROUP BY principal hasta una
  columna base, solo por proyecciones directas (columna sin transformar en un
  CTE sobre una sola tabla, o sobre un CTE anterior con ese mismo linaje), y la
  relación autorizada (FK del
  esquema) que la convierte en clave de una entidad. Incluye la cardinalidad
  de cada JOIN principal: "to_one" solo si la igualdad del ON coincide con una
  FK cuyo lado referenciado es la relación unida (no multiplica filas).
- ordering_context: si el ORDER BY principal solo presenta (sin LIMIT, OFFSET,
  FETCH ni DISTINCT ON que seleccionen filas según el orden).
- filter_contexts: para cada CASE booleano con residuo FALSE o NULL, si todos
  sus usos son un filtro positivo (WHERE expr o WHERE expr IS TRUE como
  conjunción), único contexto donde FALSE y NULL excluyen igual. Cada entrada
  lleva null_propagation: solo acredita que un NULL en las columnas de la rama
  aplicada (o ninguna rama) excluye la fila; nada sobre datos inconsistentes.
  Se verifica cuando el residuo es NULL, las ramas son estrictas frente a NULL y
  cada uso es `valor <op> constante` (op en = <> != < > <= >=; constante = número
  o INTERVAL '<literal>', o un CASE de constantes: sin CASE anidado ni subconsulta,
  cuyos resultados son todos constantes del mismo tipo y cuyo residuo es NULL, falta
  o es otra constante de ese tipo) en una conjunción de un WHERE positivo;
  compared_with indica la constante y residual_excluded que las filas sin rama
  aplicable quedan fuera. Con un CASE de constantes, compared_operand_can_be_null
  dice si ese operando puede ser NULL (y excluir también la fila). No acredita que
  las condiciones WHEN implementen reglas documentadas, ni que las constantes del
  CASE comparado sean las documentadas.
- temporal_context: funciones de instante actual con su semántica en
  PostgreSQL y el ejecutor, y referencias a columnas sin zona horaria con o
  sin AT TIME ZONE. No decide la dependencia de la zona de la sesión.
- row_filters: cada condición de WHERE, ON/USING, HAVING y FILTER de cada nivel
  (CTE con consumed, consulta principal, subconsulta, rama de una operación de
  conjuntos), como árbol and/or/not/group con sus líneas y el efecto de su
  cláusula y tipo de unión. Solo estructura: no acredita que una condición
  implemente una regla. Si el texto no se puede reconstruir con fiabilidad
  (LATERAL, WITH RECURSIVE, paréntesis o cláusulas vacías…), status=unknown.
"""
import re

from backend.app.services.sql_semantic_validator_service import (
    _case_frames, _sql_evidence_token_spans, _sql_evidence_tokens, _strip_parentheses,
)

_CLAUSE_END = {'where', 'group', 'order', 'limit', 'offset', 'fetch', 'having', 'window',
               'union', 'intersect', 'except', ';'}
_JOIN_WORDS = {'join', 'left', 'right', 'inner', 'full', 'cross', 'natural', 'outer'}


class _Unsupported(Exception):
    pass


def _tokens(sql):
    raw = _sql_evidence_tokens(sql)
    if raw is None:
        raise _Unsupported('el SQL no se puede leer por lexemas')
    return [token for token in raw if not token.startswith(('--', '/*'))]


def _depths(tokens):
    depth, depths = 0, []
    for token in tokens:
        if token == ')':
            depth -= 1
        depths.append(depth)
        if token == '(':
            depth += 1
    return depths


def _words(tokens):
    return [token.lower() for token in tokens]


def _split(tokens, separator=','):
    parts, current, depth = [], [], 0
    for token in tokens:
        if token == '(':
            depth += 1
        elif token == ')':
            depth -= 1
        if token == separator and depth == 0:
            parts.append(current)
            current = []
        else:
            current.append(token)
    parts.append(current)
    return parts


def _name(token):
    return token.strip('"') if token.startswith('"') else token.lower()


def _column(tokens):
    """(calificador, columna) de una referencia de columna, o None."""
    tokens = _strip_parentheses(tokens)
    if len(tokens) == 3 and tokens[1] == '.':
        return _name(tokens[0]), _name(tokens[2])
    if len(tokens) == 1 and (tokens[0][0].isalpha() or tokens[0][0] in '_"'):
        return None, _name(tokens[0])
    return None


def _ctes(tokens, depths):
    """{nombre: lexemas del cuerpo} de un WITH principal, y el índice del SELECT principal."""
    words = _words(tokens)
    if not words or words[0] != 'with':
        return {}, 0
    if len(words) > 1 and words[1] == 'recursive':
        raise _Unsupported('WITH RECURSIVE')
    ctes, index = {}, 1
    while index < len(tokens):
        name = _name(tokens[index])
        if index + 2 >= len(tokens) or words[index + 1] != 'as' or tokens[index + 2] != '(':
            raise _Unsupported('CTE con columnas declaradas u otra forma')
        start = index + 3
        end = next(i for i in range(start, len(tokens)) if tokens[i] == ')' and depths[i] == 0)
        ctes[name] = tokens[start:end]
        index = end + 1
        if index < len(tokens) and tokens[index] == ',':
            index += 1
            continue
        return ctes, index
    raise _Unsupported('WITH sin consulta principal')


def _relation(tokens):
    """Nombre calificado de una relación (`esquema.tabla` o `nombre`), o None."""
    if not tokens or tokens[0] == '(':
        return None
    if len(tokens) == 3 and tokens[1] == '.':
        return _name(tokens[0]) + '.' + _name(tokens[2])
    if len(tokens) == 1:
        return _name(tokens[0])
    return None


def _from_clause(tokens, depths, start):
    """Relaciones del FROM de un nivel: [(alias, relación, tipo, condición ON)]."""
    words = _words(tokens)
    end = next((i for i in range(start, len(tokens)) if depths[i] == depths[start] and words[i] in _CLAUSE_END),
               len(tokens))
    clause, items, index = tokens[start:end], [], 0
    clause_words = _words(clause)
    while index < len(clause):
        kind = 'from' if not items else None
        if items:
            join_start = index
            while index < len(clause) and clause_words[index] in _JOIN_WORDS:
                index += 1
            kind = ' '.join(clause_words[join_start:index])
            if 'join' not in kind or any(word in kind for word in ('cross', 'natural', 'full', 'right')):
                raise _Unsupported(f'unión no soportada: {kind or clause[index]}')
        relation_end = index
        while relation_end < len(clause) and clause_words[relation_end] not in ('as', 'on') \
                and clause_words[relation_end] not in _JOIN_WORDS and clause[relation_end] != ',':
            relation_end += 1
        relation_tokens = clause[index:relation_end]
        alias = None
        if len(relation_tokens) in (2, 4) and relation_tokens[-1] != '.':
            alias, relation_tokens = _name(relation_tokens[-1]), relation_tokens[:-1]
        index = relation_end
        if index < len(clause) and clause_words[index] == 'as':
            alias = _name(clause[index + 1])
            index += 2
        relation = _relation(relation_tokens)
        if relation is None:
            raise _Unsupported('relación no soportada (subconsulta u otra forma)')
        condition = None
        if index < len(clause) and clause_words[index] == 'on':
            on_end = index + 1
            while on_end < len(clause) and clause_words[on_end] not in _JOIN_WORDS:
                on_end += 1
            condition = clause[index + 1:on_end]
            index = on_end
        elif kind != 'from':
            raise _Unsupported('JOIN sin ON')
        if index < len(clause) and clause[index] == ',':
            raise _Unsupported('varias relaciones separadas por comas')
        items.append((alias or relation.split('.')[-1], relation, kind, condition))
    return items, end


def _cte_lineage(body, schema_tables, earlier=None):
    """{columna del CTE: columna base} solo para proyecciones directas de un CTE
    de una sola relación, sin agregación, DISTINCT, UNION ni JOIN. La relación
    es una tabla autorizada o un CTE anterior del mismo WITH (no recursivo: solo
    puede referirse a los anteriores); entonces se encadena su linaje. Un WHERE
    filtra filas pero no cambia el valor de una columna proyectada sin
    transformar."""
    earlier = earlier or {}
    depths = _depths(body)
    words = _words(body)
    level = [w for w, d in zip(words, depths) if d == 0]
    if not level or level[0] != 'select' or any(w in level for w in (
            'join', 'group', 'having', 'distinct', 'union', 'intersect', 'except', 'window', 'limit', 'offset')):
        return {}
    from_index = next(i for i, (w, d) in enumerate(zip(words, depths)) if w == 'from' and d == 0)
    relations, _ = _from_clause(body, depths, from_index + 1)
    if len(relations) != 1 or (relations[0][1] not in schema_tables and relations[0][1] not in earlier):
        return {}
    alias, relation = relations[0][0], relations[0][1]
    lineage = {}
    for item in _split(body[1:from_index]):
        output = None
        words_item = _words(item)
        if len(item) >= 2 and words_item[-2] == 'as':
            output, item = _name(item[-1]), item[:-2]
        reference = _column(item)
        if reference is None or reference[0] not in (None, alias):
            continue
        base = (earlier[relation].get(reference[1]) if relation in earlier
                else relation + '.' + reference[1])
        if base:
            lineage[output or reference[1]] = base
    return lineage


def _foreign_keys(schema):
    keys = {}
    for table in (schema or {}).get('tables', []):
        for fk in table.get('foreign_keys', []) or []:
            keys[table['qualified_name'] + '.' + fk['column']] = fk['references']
    return keys


def _resolve(reference, aliases, lineages):
    """Columna base de una referencia `alias.col`, o None."""
    if reference is None or reference[0] is None or reference[0] not in aliases:
        return None
    relation = aliases[reference[0]]
    if relation in lineages:
        return lineages[relation].get(reference[1])
    return relation + '.' + reference[1]


_COMPARISONS = {'=', '<>', '!=', '<', '>', '<=', '>=', 'like', 'ilike', 'in', 'between'}


def _references(tokens, alias):
    return any(tokens[i] == '.' and _name(tokens[i - 1]) == alias for i in range(1, len(tokens)))


def _conjunct_on_unmatched(conjunct, alias):
    """Efecto de una conjunción del WHERE sobre las filas sin relación (todas
    las columnas de `alias` NULL): True las conserva, False las elimina, None
    no demostrado. Solo formas simples; el resto es None."""
    conjunct = _strip_parentheses(conjunct)
    if not _references(conjunct, alias):
        return True
    words = _words(conjunct)
    disjuncts = [_strip_parentheses(part) for part in _split_words(conjunct, words, 'or')]
    for part in disjuncts:
        part_words = _words(part)
        if len(part) == 5 and part_words[3:] == ['is', 'null'] and _column(part[:3]) \
                and _column(part[:3])[0] == alias:
            return True  # `alias.col IS NULL` es TRUE en las filas sin relación
    if len(disjuncts) == 1 and len(conjunct) >= 4 and _column(conjunct[:3]) \
            and _column(conjunct[:3])[0] == alias:
        rest = words[3:]
        if rest[:3] == ['is', 'not', 'null'] and len(rest) == 3:
            return False
        if rest and rest[0] in _COMPARISONS and not any(w in ('is', 'or', 'coalesce', 'case') for w in rest[1:]):
            return False  # una comparación con NULL nunca es TRUE
    return None


def _split_words(tokens, words, separator):
    parts, current, depth = [], [], 0
    for token, word in zip(tokens, words):
        if token == '(':
            depth += 1
        elif token == ')':
            depth -= 1
        if word == separator and depth == 0:
            parts.append(current)
            current = []
        else:
            current.append(token)
    parts.append(current)
    return parts


def _unmatched_in_result(tokens, depths, end, alias, relations):
    """Si las filas sin relación de un LEFT JOIN llegan al resultado final.

    True solo si se demuestra: ninguna unión posterior interna las descarta y
    cada conjunción del WHERE principal que menciona el alias las conserva.
    False si alguna las elimina con seguridad (una unión interna posterior solo
    cuenta si su ON es una comparación simple sobre una columna del alias).
    None (no demostrado) con HAVING, LIMIT, OFFSET, FETCH, OR al nivel del
    WHERE, un ON compuesto sobre el alias, subconsultas sobre el alias o
    cualquier forma no soportada.
    """
    position = [name for name, _, _, _ in relations].index(alias)
    later_unknown = False
    for _, _, kind, condition in relations[position + 1:]:
        if condition and _references(condition, alias) and not kind.startswith('left'):
            # Solo una comparación simple sobre una columna del alias rechaza
            # con seguridad las filas sin relación (NULL nunca da TRUE); una
            # condición compuesta (p. ej. `… OR a.id IS NULL`) no se demuestra.
            if _rejects_null_simple(condition, alias):
                return False
            later_unknown = True
    words = _words(tokens)
    main = {words[i] for i in range(end, len(tokens)) if depths[i] == 0}
    if main & {'having', 'limit', 'offset', 'fetch', 'union', 'intersect', 'except'}:
        return None
    if end >= len(tokens) or words[end] != 'where':
        return None if later_unknown else True
    clause_end = next((i for i in range(end + 1, len(tokens))
                       if depths[i] == 0 and words[i] in _CLAUSE_END - {'where'}), len(tokens))
    clause = tokens[end + 1:clause_end]
    clause_words = _words(clause)
    if 'or' in [w for w, d in zip(clause_words, _depths(clause)) if d == 0]:
        return None if later_unknown or _references(clause, alias) else True
    results = [_conjunct_on_unmatched(part, alias) for part in _split_words(clause, clause_words, 'and')]
    if False in results:
        return False
    return None if later_unknown or None in results else True


def _rejects_null_simple(condition, alias):
    """True solo si la condición es exactamente una comparación simple
    (`=`, `<>`, `!=`, `<`, `>`, `<=`, `>=`) entre columnas o literales, con una
    columna de `alias` en un lado, o `alias.col IS NOT NULL`. Cualquier otra
    forma (AND, OR, funciones, CASE…) no se demuestra: False."""
    condition = _strip_parentheses(condition)
    words = _words(condition)
    if 'and' in words or 'or' in words:
        return False
    if len(condition) == 6 and words[3:] == ['is', 'not', 'null']:
        column = _column(condition[:3])
        return bool(column and column[0] == alias)
    operators = [i for i, word in enumerate(words) if word in ('=', '<>', '!=', '<', '>', '<=', '>=')]
    if len(operators) != 1:
        return False
    left, right = condition[:operators[0]], condition[operators[0] + 1:]

    def operand(side):
        return _column(side) is not None or (len(side) == 1 and (side[0][0] in "'0123456789"))
    if not (operand(left) and operand(right)):
        return False
    return any((_column(side) or (None, None))[0] == alias for side in (left, right))


def _grouping_identity(tokens, depths, schema):
    tables = {table['qualified_name'] for table in (schema or {}).get('tables', [])}
    fks = _foreign_keys(schema)
    referenced = set(fks.values())
    ctes, main_start = _ctes(tokens, depths)
    lineages = {}
    for name, body in ctes.items():  # en orden de declaración
        lineages[name] = _cte_lineage(body, tables, lineages)
    words = _words(tokens)
    from_index = next((i for i in range(main_start, len(tokens)) if words[i] == 'from' and depths[i] == 0), None)
    if from_index is None:
        raise _Unsupported('consulta principal sin FROM')
    relations, end = _from_clause(tokens, depths, from_index + 1)
    aliases = {alias: relation for alias, relation, _, _ in relations}
    for relation in aliases.values():
        if relation not in tables and relation not in lineages:
            raise _Unsupported(f'relación no autorizada o desconocida: {relation}')

    joins = []
    for alias, relation, kind, condition in relations[1:]:
        cardinality = 'unknown'
        parts = _split(condition or [], '=')
        if len(parts) == 2 and 'and' not in _words(condition) and 'or' not in _words(condition):
            sides = [_column(part) for part in parts]
            joined = [s for s in sides if s and s[0] == alias]
            other = [s for s in sides if s and s[0] != alias]
            if len(joined) == 1 and len(other) == 1:
                joined_base = _resolve(joined[0], aliases, lineages)
                other_base = _resolve(other[0], aliases, lineages)
                if joined_base and other_base:
                    if fks.get(other_base) == joined_base:
                        cardinality = 'to_one'
                    elif fks.get(joined_base) == other_base:
                        cardinality = 'to_many'
        left = kind.startswith('left')
        joins.append({'alias': alias, 'relation': relation, 'kind': kind, 'cardinality': cardinality,
                      # En la operación JOIN: un LEFT conserva las filas sin relación.
                      'keeps_unmatched_in_join': left,
                      # En el resultado final: solo si nada posterior las elimina.
                      'keeps_unmatched_in_result': (
                          _unmatched_in_result(tokens, depths, end, alias, relations) if left else False)})

    group_index = next((i for i in range(end, len(tokens) - 1)
                        if depths[i] == 0 and words[i] == 'group' and words[i + 1] == 'by'), None)
    if group_index is None:
        return {'status': 'no_grouping', 'joins': joins}
    group_end = next((i for i in range(group_index + 2, len(tokens))
                      if depths[i] == 0 and words[i] in ('having', 'order', 'limit', 'offset', 'fetch', ';', 'window')),
                     len(tokens))
    keys = []
    for item in _split(tokens[group_index + 2:group_end]):
        reference = _column(item)
        base = _resolve(reference, aliases, lineages)
        entry = {'group_by': ' '.join(item), 'base_column': base}
        if reference and reference[0] in aliases and aliases[reference[0]] in lineages and base:
            entry['via'] = aliases[reference[0]] + '.' + reference[1]
        if base and base in fks:
            entry.update({'references': fks[base], 'entity': fks[base].rsplit('.', 1)[0]})
        elif base and base in referenced:
            entry.update({'references': base, 'entity': base.rsplit('.', 1)[0]})
        keys.append(entry)
    return {
        'status': 'verified' if any('entity' in key for key in keys) else 'unknown',
        'group_by': keys,
        # DISTINCT u operaciones de conjuntos del nivel principal pueden fusionar
        # filas de grupos distintos después de agrupar.
        'output_dedup': sorted({words[i] for i in range(len(tokens)) if depths[i] == 0
                                and words[i] in ('distinct', 'union', 'intersect', 'except')}),
        'joins': joins,
        'joins_multiply_rows': (False if all(join['cardinality'] == 'to_one' for join in joins)
                                else True if any(join['cardinality'] == 'to_many' for join in joins)
                                else None),
    }


def _ordering_context(tokens, depths):
    words = _words(tokens)
    main = [i for i, d in enumerate(depths) if d == 0]
    level = [words[i] for i in main]
    ordered = any(level[i] == 'order' and level[i + 1] == 'by' for i in range(len(level) - 1))
    selecting = [word for word in ('limit', 'offset', 'fetch') if word in level]
    distinct_on = any(words[i] == 'distinct' and i + 1 < len(words) and words[i + 1] == 'on' for i in range(len(words)))
    nested_selecting = any(words[i] in ('limit', 'offset', 'fetch') and depths[i] > 0 for i in range(len(words)))
    return {
        'order_by': ordered,
        'row_selecting_clauses': selecting + (['distinct on'] if distinct_on else [])
                                 + (['limit/offset anidado'] if nested_selecting else []),
        'presentation_only': ordered and not selecting and not distinct_on and not nested_selecting,
    }


def _positive_filter(tokens, depths, start, end):
    """Si tokens[start:end] es una conjunción completa de un WHERE, a su misma
    profundidad, con forma `expr` o `expr IS TRUE`, en un WHERE sin OR a ese
    nivel. Conservador: cualquier otra forma no es filtro positivo."""
    words = _words(tokens)
    after = end
    while start > 0 and tokens[start - 1] == '(' and after < len(tokens) and tokens[after] == ')':
        start, after = start - 1, after + 1
    if after + 1 < len(tokens) and words[after] == 'is' and words[after + 1] == 'true':
        after += 2
    level = depths[start]
    if start == 0 or words[start - 1] not in ('where', 'and') or depths[start - 1] != level:
        return False
    if after < len(tokens) and depths[after] == level and words[after] not in {'and'} | (_CLAUSE_END - {'where'}):
        return False
    where = start - 1
    while where >= 0 and not (words[where] == 'where' and depths[where] == level):
        if depths[where] < level:
            return False
        where -= 1
    if where < 0:
        return False
    clause_end = where + 1
    while clause_end < len(tokens) and depths[clause_end] >= level and not (
            depths[clause_end] == level and words[clause_end] in _CLAUSE_END - {'where'}):
        clause_end += 1
    return not any(words[i] == 'or' and depths[i] == level for i in range(where + 1, clause_end))


_NUMBER = re.compile(r'\d+(\.\d+)?')
_IDENTIFIER = re.compile(r'[A-Za-z_][\w$]*|"[^"]*(""[^"]*)*"')
_NULL_REJECTING = {'=', '<>', '!=', '<', '>', '<=', '>='}


def _null_strict_columns(expression):
    """Columnas cualificadas de una expresión que es NULL si cualquiera de
    ellas lo es, o None fuera del subconjunto: columnas `alias.col`, números,
    + - * /, paréntesis, EXTRACT(EPOCH FROM …), CURRENT_TIMESTAMP, x AT TIME ZONE '<zona>' y
    timezone('<zona>', x) (STRICT en pg_catalog; no cualificada por otro esquema)."""
    columns, index = [], 0
    while index < len(expression):
        token, word = expression[index], expression[index].lower()
        if token in ('(', ')', '+', '-', '*', '/') or _NUMBER.fullmatch(token) or word == 'current_timestamp':
            index += 1
        elif word == 'extract' and _words(expression[index + 1:index + 4]) == ['(', 'epoch', 'from']:
            index += 4
        elif (_words(expression[index:index + 3]) == ['at', 'time', 'zone'] and index + 3 < len(expression)
              and expression[index + 3].startswith("'")):
            index += 4  # x AT TIME ZONE '<zona>' es NULL si x es NULL
        elif (word == 'timezone' and (index == 0 or expression[index - 1] != '.') and index + 3 < len(expression)
              and expression[index + 1] == '(' and expression[index + 2].startswith("'") and expression[index + 3] == ','):
            index += 4  # timezone('<zona>', x): función STRICT de pg_catalog, NULL si x es NULL; queda «x )»
        elif (index + 2 < len(expression) and expression[index + 1] == '.'
              and _IDENTIFIER.fullmatch(token) and _IDENTIFIER.fullmatch(expression[index + 2])
              and (index + 3 >= len(expression) or expression[index + 3] not in ('(', '.'))):
            columns.append(_name(token) + '.' + _name(expression[index + 2]))
            index += 3
        else:
            return None
    return columns or None


def _plain_string_literal(token):
    """Literal de cadena simple ('…'), sin prefijos E'', U&'' ni $$."""
    return len(token) >= 2 and token[0] == "'" and token[-1] == "'"


def _constant_after(tokens, index):
    """(longitud, tipo) de una constante no nula que empieza en tokens[index], o None.

    Solo dos formas: un número, o `INTERVAL '<literal>'` (constante de intervalo; un
    literal inválido es un error de la consulta, no un NULL). Los operadores de
    comparación de interval (=, <>, <, >, <=, >=) son STRICT en PostgreSQL
    (pg_proc.proisstrict; comprobado en latencia_e6/semantica_pg.json)."""
    if index < len(tokens) and _NUMBER.fullmatch(tokens[index]):
        return 1, 'number'
    if (index + 1 < len(tokens) and tokens[index].lower() == 'interval'
            and _plain_string_literal(tokens[index + 1])):
        return 2, 'interval_literal'
    return None


def _constant_before(tokens, index):
    """(inicio, tipo) de una constante no nula que termina en tokens[index], o None."""
    if index >= 0 and _NUMBER.fullmatch(tokens[index]):
        return index, 'number'
    if index >= 1 and _plain_string_literal(tokens[index]) and tokens[index - 1].lower() == 'interval':
        return index - 1, 'interval_literal'
    return None


def _constant_case(tokens, frame, frames):
    """(tipo, puede ser NULL) de un CASE de constantes, o None.

    Forma cerrada: sin CASE anidado ni subconsulta; cada resultado THEN es exactamente
    una constante de _constant_after (entre paréntesis o no), todas del mismo tipo; el
    residuo falta, es NULL o es otra constante de ese tipo. Su tipo es el de esas
    constantes (número o interval), así que la comparación usa un operador de
    comparación incorporado, STRICT en PostgreSQL: un NULL en el otro operando da NULL
    sea cual sea la rama del CASE. Las condiciones WHEN solo eligen la constante; el
    hecho no dice nada de ellas."""
    if any(other is not frame and frame['start'] < other['start'] < frame['end'] for other in frames):
        return None
    words = _words(tokens)
    if 'select' in words[frame['start']:frame['end']]:
        return None
    bounds = sorted(frame['whens'] + ([frame['else']] if frame['else'] else []) + [frame['end']])
    results = [tokens[then + 1:next(b for b in bounds if b > then)]
               for then in range(frame['start'], frame['end']) if words[then] == 'then']
    residual = _strip_parentheses(tokens[frame['else'] + 1:frame['end']]) if frame['else'] else None
    can_be_null = residual is None or (len(residual) == 1 and residual[0].lower() == 'null')
    if not can_be_null:
        results.append(residual)
    kinds = set()
    for result in results:
        result = _strip_parentheses(result)
        constant = _constant_after(result, 0)
        if not result or constant is None or constant[0] != len(result):
            return None
        kinds.add(constant[1])
    if len(kinds) != 1:
        return None
    return 'case_of_' + kinds.pop() + 's', can_be_null


def _case_operand_after(tokens, index, frames):
    """(longitud, tipo, puede ser NULL) de un CASE de constantes que empieza en tokens[index],
    entre paréntesis equilibrados o no, o None."""
    opened = 0
    while index + opened < len(tokens) and tokens[index + opened] == '(':
        opened += 1
    frame = next((f for f in frames if f['start'] == index + opened), None)
    if frame is None:
        return None
    end = frame['end'] + 1
    if tokens[end:end + opened] != [')'] * opened:
        return None
    case = _constant_case(tokens, frame, frames)
    return (end + opened - index, *case) if case else None


def _case_operand_before(tokens, index, frames):
    """(inicio, tipo, puede ser NULL) de un CASE de constantes que termina en tokens[index],
    entre paréntesis equilibrados o no, o None."""
    closed = 0
    while index - closed >= 0 and tokens[index - closed] == ')':
        closed += 1
    frame = next((f for f in frames if f['end'] == index - closed), None)
    if frame is None:
        return None
    start = frame['start'] - closed
    if start < 0 or tokens[start:frame['start']] != ['('] * closed:
        return None
    case = _constant_case(tokens, frame, frames)
    return (start, *case) if case else None


def _comparison_span(tokens, start, end, frames=()):
    """Tramo `valor <op> constante` o `constante <op> valor` del valor tokens[start:end],
    con <op> en _NULL_REJECTING y la constante de _constant_after/_constant_before o un
    CASE de constantes (_constant_case, solo si se pasan los CASE del SQL).
    Devuelve (inicio, fin, tipo de constante, el operando puede ser NULL) o None. Cualquier
    otra forma (columna, función, cast, IS DISTINCT FROM, aritmética alrededor) no se reconoce."""
    while start > 0 and end < len(tokens) and tokens[start - 1] == '(' and tokens[end] == ')':
        start, end = start - 1, end + 1
    if end < len(tokens) and tokens[end] in _NULL_REJECTING:
        constant = _constant_after(tokens, end + 1)
        if constant:
            return start, end + 1 + constant[0], constant[1], False
        case = _case_operand_after(tokens, end + 1, frames)
        if case:
            return start, end + 1 + case[0], case[1], case[2]
    if start >= 2 and tokens[start - 1] in _NULL_REJECTING:
        constant = _constant_before(tokens, start - 2)
        if constant:
            return constant[0], end, constant[1], False
        case = _case_operand_before(tokens, start - 2, frames)
        if case:
            return case[0], end, case[1], case[2]
    return None


def _cte_spans(tokens, depths):
    """{nombre: (inicio, fin)} de los cuerpos de un WITH principal no recursivo."""
    words = _words(tokens)
    if not words or words[0] != 'with' or (len(words) > 1 and words[1] == 'recursive'):
        return {}
    spans, index = {}, 1
    while index + 2 < len(tokens) and words[index + 1] == 'as' and tokens[index + 2] == '(':
        start = index + 3
        end = next((i for i in range(start, len(tokens)) if tokens[i] == ')' and depths[i] == 0), None)
        if end is None:
            return {}
        spans[_name(tokens[index])] = (start, end)
        index = end + 1
        if index >= len(tokens) or tokens[index] != ',':
            return spans
        index += 1
    return {}


def _alias_use_spans(tokens, depths, frame, alias):
    """Usos del alias de un CASE proyectado por un CTE, solo en la consulta
    principal y referidos a ese CTE; None si no se puede atribuir alguno.

    El CTE debe leerse UNA sola vez en toda la consulta: con otra lectura
    (autounión, subconsulta u otro CTE) sus filas pueden llegar al resultado
    sin pasar por el filtro, y el hecho sería falso (revisión 16)."""
    owner = next((name for name, (start, end) in _cte_spans(tokens, depths).items()
                  if start <= frame['start'] and frame['end'] < end), None)
    if owner is None:
        return None
    words = _words(tokens)
    definition = next((i for i, token in enumerate(tokens) if _name(token) == owner and i + 2 < len(tokens)
                       and words[i + 1] == 'as' and tokens[i + 2] == '('), None)
    reads = [i for i, token in enumerate(tokens) if _name(token) == owner and i != definition
             and not (i + 1 < len(tokens) and tokens[i + 1] == '.')]  # `cte.col` es una columna, no una lectura
    if len(reads) != 1:
        return None
    _, main_start = _ctes(tokens, depths)
    from_index = next((i for i in range(main_start, len(tokens)) if words[i] == 'from' and depths[i] == 0), None)
    if from_index is None:
        return None
    relations = {name: relation for name, relation, _, _ in _from_clause(tokens, depths, from_index + 1)[0]}
    qualifiers = {name for name, relation in relations.items() if relation == owner}
    if not qualifiers:
        return _consumer_use_spans(tokens, depths, frame, alias, owner)
    spans = []
    for index, token in enumerate(tokens):
        if _name(token) != alias or index == frame['end'] + 2:
            continue
        if depths[index] != 0:
            return None
        if index >= 2 and tokens[index - 1] == '.' and _name(tokens[index - 2]) in qualifiers:
            spans.append((index - 2, index + 1))
        elif tokens[index - 1] != '.' and len(relations) == 1:
            spans.append((index, index + 1))
        else:
            return None
    return spans


def _consumer_use_spans(tokens, depths, frame, alias, owner):
    """Usos del alias cuando el CTE que lo proyecta (owner) solo se lee en UN
    CTE posterior, como relación única de su FROM, y en ningún otro sitio: así
    toda fila de owner que llega al resultado pasa por ese CTE. None si no."""
    spans = _cte_spans(tokens, depths)
    words = _words(tokens)
    definition = next((i for i, token in enumerate(tokens) if _name(token) == owner and i + 2 < len(tokens)
                       and words[i + 1] == 'as' and tokens[i + 2] == '('), None)
    references = [i for i, token in enumerate(tokens) if _name(token) == owner and i != definition]
    if owner not in spans or len(references) != 1 or words[references[0] - 1] != 'from':
        return None
    reference = references[0]
    consumer = next((name for name, (start, end) in spans.items() if start <= reference < end and name != owner), None)
    if consumer is None or spans[consumer][0] <= spans[owner][0]:
        return None
    start, end = spans[consumer]
    position, qualifier = reference + 1, owner
    if position < end and words[position] == 'as':
        position += 1
    if (position < end and _IDENTIFIER.fullmatch(tokens[position])
            and words[position] not in _CLAUSE_END | _JOIN_WORDS | {'on'}):
        qualifier, position = _name(tokens[position]), position + 1
    if position < end and (words[position] in _JOIN_WORDS or tokens[position] == ','):
        return None
    uses = []
    for index, token in enumerate(tokens):
        if _name(token) != alias or index == frame['end'] + 2:
            continue
        if not start <= index < end:
            return None
        if index >= 2 and tokens[index - 1] == '.':
            if _name(tokens[index - 2]) not in (owner, qualifier):
                return None
            uses.append((index - 2, index + 1))
        else:
            uses.append((index, index + 1))
    return uses


def _null_propagation(tokens, depths, frame, frames, residual, alias):
    """Acredita solo la propagación de NULL: cada rama no residual es estricta
    frente a NULL, el residuo es NULL y cada uso es una comparación con un
    número en una conjunción de un WHERE positivo. Así, un NULL en una columna
    de la rama aplicada da NULL y la fila no pasa el filtro."""
    def unknown(reason):
        return {'status': 'unknown', 'reason': reason}
    if residual[0].lower() != 'null':
        return unknown('residuo distinto de NULL')
    if any(other is not frame and frame['start'] < other['start'] < frame['end'] for other in frames):
        return unknown('CASE anidado')
    words = _words(tokens)
    bounds = sorted(frame['whens'] + ([frame['else']] if frame['else'] else []) + [frame['end']])
    branches = []
    for then in (i for i in range(frame['start'], frame['end']) if words[i] == 'then'):
        columns = _null_strict_columns(tokens[then + 1:next(b for b in bounds if b > then)])
        if columns is None:
            return unknown('rama fuera del subconjunto estricto frente a NULL')
        branches.append(columns)
    spans = (_alias_use_spans(tokens, depths, frame, alias) if alias
             else [(frame['start'], frame['end'] + 1)])
    if not spans:
        return unknown('uso del alias no atribuible a la consulta principal')
    compared_with, operand_null = [], []
    for start, end in spans:
        comparison = _comparison_span(tokens, start, end, frames)
        if comparison is None or not _positive_filter(tokens, depths, comparison[0], comparison[1]):
            return unknown('uso distinto de una comparación con un número o un INTERVAL literal en un WHERE '
                           'positivo')
        compared_with.append(comparison[2])
        operand_null.append(comparison[3])
    # Solo la exclusión por NULL: no acredita que las condiciones WHEN implementen
    # las reglas documentadas ni nada sobre datos inconsistentes que cumplan una rama.
    verified = {'status': 'verified', 'branch_columns': branches, 'uses': len(spans),
                'compared_with': compared_with, 'residual_excluded': True}
    if any(kind.startswith('case_of_') for kind in compared_with):
        # El CASE comparado puede ser NULL (sin residuo o con ELSE NULL): esa fila tampoco pasa el filtro.
        verified['compared_operand_can_be_null'] = any(operand_null)
    return verified


def _filter_contexts(tokens, depths):
    words = _words(tokens)
    contexts = []
    frames = _case_frames(tokens)
    for frame in frames:
        residual = _strip_parentheses(tokens[frame['else'] + 1:frame['end']]) if frame['else'] else ['NULL']
        if len(residual) != 1 or residual[0].lower() not in ('false', 'null'):
            continue
        start, end = frame['start'], frame['end'] + 1
        entry = {'case': ' '.join(tokens[start:start + 6]) + ' …', 'residual': residual[0].upper()}
        alias = _name(tokens[end + 1]) if end + 1 < len(tokens) and words[end] == 'as' else None
        if alias:
            # Resultado proyectado con alias: cuenta cada uso fuera de su definición.
            uses = [i for i, token in enumerate(tokens) if _name(token) == alias and not (start <= i <= end + 1)]
            positive = bool(uses) and all(
                _positive_filter(tokens, depths, i - 2 if i >= 2 and tokens[i - 1] == '.' else i, i + 1)
                for i in uses)
            entry.update({'alias': alias, 'uses': len(uses)})
        else:
            positive = _positive_filter(tokens, depths, start, end)
        entry['context'] = 'positive_filter' if positive else 'other'
        try:
            entry['null_propagation'] = _null_propagation(tokens, depths, frame, frames, residual, alias)
        except Exception as exc:  # informativo: nunca bloquea
            entry['null_propagation'] = {'status': 'unknown', 'reason': str(exc) or type(exc).__name__}
        entry['_span'] = (frame['start'], frame['end'] + (3 if alias else 1))
        contexts.append(entry)
    # Una columna de las ramas usada fuera de los CASE acreditados puede
    # tratar los datos ausentes de otra forma (p. ej. COALESCE en otra condición).
    verified = [entry for entry in contexts if entry['null_propagation']['status'] == 'verified']
    for entry in verified:
        names = {column.rsplit('.', 1)[1] for branch in entry['null_propagation']['branch_columns']
                 for column in branch}
        entry['null_propagation']['branch_columns_used_elsewhere'] = sorted({
            _name(token) for index, token in enumerate(tokens) if _name(token) in names
            and not any(start <= index < end for start, end in (item['_span'] for item in verified))})
    for entry in contexts:
        del entry['_span']
    return contexts


# Semántica documentada de PostgreSQL de las funciones de fecha y hora actual.
# El ejecutor (sql_executor) abre una transacción de solo lectura por consulta:
# SET TRANSACTION READ ONLY es su primera sentencia y la consulta va en ella.
_TIME_FUNCTIONS = {
    'current_timestamp': ('transaction_start', 'timestamp with time zone'),
    'now': ('transaction_start', 'timestamp with time zone'),
    'transaction_timestamp': ('transaction_start', 'timestamp with time zone'),
    'statement_timestamp': ('statement_start', 'timestamp with time zone'),
    'clock_timestamp': ('wall_clock_changes_during_execution', 'timestamp with time zone'),
    'timeofday': ('wall_clock_changes_during_execution', 'text'),
    'localtimestamp': ('transaction_start_in_session_time_zone', 'timestamp without time zone'),
    'current_date': ('transaction_start_date_in_session_time_zone', 'date'),
    'current_time': ('transaction_start_time_of_day', 'time with time zone'),
    'localtime': ('transaction_start_time_of_day_in_session_time_zone', 'time without time zone'),
}
_CALLED_ONLY = {'now', 'transaction_timestamp', 'statement_timestamp', 'clock_timestamp', 'timeofday'}


def _temporal_context(tokens, schema):
    """Funciones de instante actual del candidato y columnas sin zona horaria.

    Solo lexemas y el esquema: qué función aparece y su semántica en
    PostgreSQL, y cada referencia a una columna `timestamp without time zone`
    con o sin `AT TIME ZONE` inmediatamente después. No decide si la consulta
    depende de la zona de la sesión ni qué exige la documentación."""
    words = _words(tokens)
    functions = {}
    for index, word in enumerate(words):
        if word not in _TIME_FUNCTIONS or (index > 0 and tokens[index - 1] == '.'):
            continue
        called = index + 1 < len(tokens) and tokens[index + 1] == '('
        if word in _CALLED_ONLY and not called:
            continue
        semantics, kind = _TIME_FUNCTIONS[word]
        precision = (tokens[index + 2] if called and word not in _CALLED_ONLY and index + 3 < len(tokens)
                     and _NUMBER.fullmatch(tokens[index + 2]) and tokens[index + 3] == ')' else None)
        entry = functions.setdefault((word, precision), {
            'function': word.upper() if word not in _CALLED_ONLY else word + '()', 'semantics': semantics,
            'type': kind, 'occurrences': 0, 'conversions': []})
        if precision is not None:
            entry['precision'] = int(precision)  # redondea a esa precisión fraccionaria
        entry['occurrences'] += 1
        end = _call_end(tokens, index) if called else index
        form = _zone_form(tokens, words, index, end) if end is not None else None
        zone = _zone_text(tokens, words, index, end, form)
        conversion = next((c for c in entry['conversions'] if (c['form'], c['zone']) == (form, zone)), None)
        if conversion is None:
            conversion = {'form': form, 'zone': zone, 'result_type': _converted_type(kind, form), 'occurrences': 0}
            entry['conversions'].append(conversion)
        conversion['occurrences'] += 1
    naive = {}
    for table in (schema or {}).get('tables', []):
        for column in table.get('columns', []):
            if str(column.get('type') or column.get('data_type')) == 'timestamp without time zone':
                naive.setdefault(column['name'].lower(), set()).add(table['qualified_name'] + '.' + column['name'])
    references = {}
    for index, token in enumerate(tokens):
        name = _name(token)
        if (name not in naive or (index + 1 < len(tokens) and tokens[index + 1] in ('.', '('))
                or (index > 0 and words[index - 1] == 'as')):  # alias declarado, no una referencia
            continue
        start = index - 2 if index >= 2 and tokens[index - 1] == '.' else index
        reference = ' '.join(tokens[start:index + 1])
        form = _zone_form(tokens, words, start, index)
        zone = _zone_text(tokens, words, start, index, form)
        entry = references.setdefault((reference, form, zone), {
            'reference': reference, 'columns_with_this_name': sorted(naive[name]),
            'followed_by_at_time_zone': form == 'AT TIME ZONE', 'zone_applied': form is not None,
            'zone_form': form, 'zone': zone, 'result_type': _converted_type('timestamp without time zone', form),
            'occurrences': 0})
        entry['occurrences'] += 1
    return {
        'current_time_functions': list(functions.values()),
        'executor': {
            'transaction': 'una transacción de solo lectura por consulta; la consulta se ejecuta en ella',
            'transaction_start': ('CURRENT_TIMESTAMP, now() y transaction_timestamp() devuelven el inicio de '
                                  'esa transacción: un único valor, igual para todas las filas y constante '
                                  'durante la ejecución'),
            'session_time_zone_fixed_by_executor': True,
            'session_time_zone': 'UTC',
        },
        'naive_timestamp_references': list(references.values()),
        'postgresql_rule': ('Comparar o restar un valor timestamp without time zone con uno timestamp with time '
                            'zone convierte el primero con la zona horaria de la sesión. Entre dos valores sin '
                            'zona no interviene la zona. x AT TIME ZONE \'<zona>\' y timezone(\'<zona>\', x) son '
                            'equivalentes: sobre timestamp without time zone interpretan x en esa zona y dan '
                            'timestamp with time zone (zone_applied); sobre timestamp with time zone (p. ej. '
                            'CURRENT_TIMESTAMP) dan la hora de esa zona como timestamp without time zone. '
                            'timezone(x) con un solo argumento usa la zona de la sesión. result_type es el tipo de '
                            'cada operando tras su conversión; estos hechos no dicen qué zona exige la documentación '
                            'ni si la consulta es correcta.'),
    }


_CONVERTED = {'timestamp without time zone': 'timestamp with time zone',
              'timestamp with time zone': 'timestamp without time zone'}


def _converted_type(kind, form):
    """Tipo de PostgreSQL tras la conversión de zona (sin conversión, el mismo); 'unknown' fuera de timestamp."""
    if form is None:
        return kind
    return _CONVERTED.get(kind, 'unknown')


def _call_end(tokens, index):
    """Índice del ')' que cierra la llamada tokens[index](…), o None si no se cierra."""
    depth = 0
    for cursor in range(index + 1, len(tokens)):
        if tokens[cursor] == '(':
            depth += 1
        elif tokens[cursor] == ')':
            depth -= 1
            if depth == 0:
                return cursor
    return None


def _zone_text(tokens, words, start, index, form):
    """Texto exacto del argumento de zona de la conversión `form` de tokens[start:index + 1], o None."""
    if form == 'AT TIME ZONE':
        return tokens[index + 4] if index + 4 < len(tokens) else None
    if form == 'timezone()':
        depth, cursor = 0, start - 2
        while cursor >= 0 and not (tokens[cursor] == '(' and depth == 0):
            depth += tokens[cursor] == ')'
            depth -= tokens[cursor] == '(' and depth > 0
            cursor -= 1
        return ' '.join(tokens[cursor + 1:start - 1]) or None
    return None


def _zone_form(tokens, words, start, index):
    """Cómo se fija la zona de la referencia tokens[start:index + 1]: 'AT TIME ZONE' si la sigue; 'timezone()'
    si es el segundo y último argumento completo de timezone(<zona>, x) de pg_catalog (equivalente en
    PostgreSQL para timestamp without time zone); None en otro caso (también timezone(x) de un argumento, que
    usa la zona de la sesión, la columna como argumento de zona, la columna dentro de otra expresión o una
    función timezone de otro esquema)."""
    if words[index + 1:index + 4] == ['at', 'time', 'zone']:
        return 'AT TIME ZONE'
    if not (start >= 3 and tokens[start - 1] == ',' and index + 1 < len(tokens) and tokens[index + 1] == ')'):
        return None
    depth, cursor = 0, start - 2
    while cursor >= 0:
        if tokens[cursor] == ')':
            depth += 1
        elif tokens[cursor] == '(':
            if depth == 0:
                break
            depth -= 1
        elif tokens[cursor] == ',' and depth == 0:
            return None  # más de dos argumentos
        cursor -= 1
    if cursor < 1 or cursor + 1 > start - 2 or words[cursor - 1] != 'timezone':
        return None
    if cursor >= 2 and tokens[cursor - 2] == '.' and not (cursor >= 3 and words[cursor - 3] == 'pg_catalog'):
        return None
    return 'timezone()'


# ---------------------------------------------------------------- row_filters

_SET_OPERATIONS = {'union', 'intersect', 'except'}
_LEVEL_CLAUSE_END = {'where', 'group', 'order', 'limit', 'offset', 'fetch', 'having', 'window', ';'}
_FILTER_GUARANTEE = (
    "Estructura reconstruida del texto: cada condición conserva su contexto lógico (and, or, not; group = "
    "paréntesis), su nivel (CTE, consulta principal, subconsulta) y su cláusula. No acredita que una condición "
    "implemente una regla documental ni su efecto sobre los datos. Una condición solo actúa en su nivel y en su "
    "contexto lógico (una rama de un or no se cumple sola), y un CTE con consumed=false no llega al resultado.")
_FILTER_NOT_INCLUDED = ("Condiciones de CASE (ver filter_contexts), LIMIT/OFFSET/FETCH/DISTINCT ON (ver "
                        "ordering_context) y restricciones implícitas de tipos o claves.")


def _positioned(sql):
    spans = _sql_evidence_token_spans(sql)
    if spans is None:
        raise _Unsupported('el SQL no se puede leer por lexemas')
    kept = [(token, start, end) for token, start, end in spans if not token.startswith(('--', '/*'))]
    return [token for token, _, _ in kept], [(start, end) for _, start, end in kept]


def _top_split(words, depths, start, end, depth, separator):
    """Partes de [start, end) separadas por `separator` (and/or) en `depth`,
    sin partir dentro de CASE … END ni el AND de BETWEEN."""
    parts, first, case, between = [], start, 0, 0
    for index in range(start, end):
        if depths[index] != depth:
            continue
        word = words[index]
        if word == 'case':
            case += 1
        elif word == 'end' and case:
            case -= 1
        elif case:
            continue
        elif word == 'between':
            between += 1
        elif word == 'and' and between:
            between -= 1
        elif word == separator:
            parts.append((first, index))
            first = index + 1
    parts.append((first, end))
    if any(a >= b for a, b in parts):
        raise _Unsupported(f'condición vacía junto a {separator.upper()}')
    return parts


class _FilterReader:
    def __init__(self, sql):
        self.sql = sql
        self.tokens, self.spans = _positioned(sql)
        self.words = _words(self.tokens)
        self.depths = _depths(self.tokens)
        if (self.depths and min(self.depths) < 0) or self.tokens.count('(') != self.tokens.count(')'):
            raise _Unsupported('paréntesis desequilibrados')

    def line(self, offset):
        return self.sql.count('\n', 0, offset) + 1

    def lines(self, start, end):
        return [self.line(self.spans[start][0]), self.line(self.spans[end - 1][1] - 1)]

    def text(self, start, end):
        return self.sql[self.spans[start][0]:self.spans[end - 1][1]]

    def closing(self, index):
        return next((j for j in range(index + 1, len(self.tokens))
                     if self.tokens[j] == ')' and self.depths[j] == self.depths[index]), None)

    def node(self, start, end, depth):
        parts = _top_split(self.words, self.depths, start, end, depth, 'or')
        if len(parts) > 1:
            return {'or': [self.conjunction(a, b, depth) for a, b in parts]}
        return self.conjunction(start, end, depth)

    def conjunction(self, start, end, depth):
        parts = _top_split(self.words, self.depths, start, end, depth, 'and')
        if len(parts) > 1:
            return {'and': [self.negation(a, b, depth) for a, b in parts]}
        return self.negation(start, end, depth)

    def negation(self, start, end, depth):
        if self.words[start] == 'not' and end - start > 1:
            return {'not': self.negation(start + 1, end, depth)}
        if self.tokens[start] == '(' and self.closing(start) == end - 1 and end - start > 2 \
                and self.words[start + 1] not in ('select', 'with', 'values'):
            return {'group': self.node(start + 1, end - 1, depth + 1)}
        return {'condition': self.text(start, end), 'lines': self.lines(start, end),
                'contains_subquery': any(self.words[i] == 'select' for i in range(start, end))}


def _join_effect(kind, relation):
    if 'left' in kind:
        return (f"No descarta filas de la relación izquierda: las que no tienen ninguna combinación TRUE con "
                f"{relation} se conservan con NULL en sus columnas.")
    if 'right' in kind:
        return f"No descarta filas de {relation}; sí las de la relación izquierda sin combinación TRUE."
    if 'full' in kind:
        return "No descarta filas de ninguna de las dos relaciones."
    return "Conserva solo las combinaciones para las que la condición completa es TRUE."


def _row_filters(sql):
    reader = _FilterReader(sql)
    tokens, words, depths = reader.tokens, reader.words, reader.depths
    if 'lateral' in words:
        raise _Unsupported('LATERAL')
    if words and words[0] == 'with' and (len(words) < 2 or words[1] == 'recursive'):
        raise _Unsupported('WITH RECURSIVE')
    ctes = _cte_spans(tokens, depths)
    if words and words[0] == 'with' and not ctes:
        raise _Unsupported('WITH no reconstruible')
    opener, stack = [], []
    for token in tokens:
        if token == ')':
            stack.pop()
        opener.append(stack[-1] if stack else -1)
        if token == '(':
            stack.append(len(opener) - 1)

    # Consumo de cada CTE: lectura tras FROM/JOIN desde la consulta principal o
    # desde otro CTE consumido. Otra aparición del nombre deja consumed=null.
    def container(index):
        return next((name for name, (start, end) in ctes.items() if start <= index < end), None)
    reads, ambiguous = {name: set() for name in ctes}, set()
    definitions = {start - 3 for start, _ in ctes.values()}
    for index, token in enumerate(tokens):
        name = _name(token)
        if name not in ctes or index in definitions or (index + 1 < len(tokens) and tokens[index + 1] == '.'):
            continue
        if index and words[index - 1] in ('from', 'join'):
            reads[name].add(container(index))
        else:
            ambiguous.add(name)
    consumed, frontier = set(), [None]
    while frontier:
        reader_name = frontier.pop()
        for name, readers in reads.items():
            if reader_name in readers and name not in consumed:
                consumed.add(name)
                frontier.append(name)

    def consumption(name, seen=()):
        """True si llega al resultado; False si nadie lo lee o solo lo leen CTE
        que no llegan; None si hay una aparición que no se sabe clasificar."""
        if name in consumed:
            return True
        if name in ambiguous or name in seen or None in reads[name]:
            return None
        verdicts = [consumption(reader_name, seen + (name,)) for reader_name in reads[name]]
        return False if all(verdict is False for verdict in verdicts) else None

    levels = []
    for index, word in enumerate(words):
        if word != 'select':
            continue
        depth = depths[index]
        end = next((j for j in range(index + 1, len(tokens))
                    if depths[j] < depth or (depths[j] == depth and words[j] in _SET_OPERATIONS)), len(tokens))
        levels.append({'start': index, 'end': end, 'depth': depth, 'opener': opener[index]})
    branches = {}
    for level in levels:
        key = level['opener']
        branches.setdefault(key, []).append(level)
    scopes = []
    for level in levels:
        start, end, depth = level['start'], level['end'], level['depth']
        cte = container(start)
        siblings = branches[level['opener']]
        branch = (f" [rama {siblings.index(level) + 1} de {len(siblings)} de una operación de conjuntos]"
                  if len(siblings) > 1 else '')
        if depth == 0:
            label, scope_consumed = 'consulta principal', True
        elif cte and depth == 1:
            label, scope_consumed = f'CTE {cte}', consumption(cte)
        else:
            parent = max((other for other in levels if other['start'] < start < other['end']
                          and other['depth'] < depth), key=lambda other: other['start'])
            clause = next((words[j] for j in range(opener[start], parent['start'], -1)
                           if depths[j] == parent['depth'] and words[j] in
                           ('select', 'from', 'join', 'on', 'where', 'having', 'group', 'order')), 'select')
            where = {'select': 'la proyección', 'from': 'FROM', 'join': 'JOIN', 'on': 'ON', 'where': 'WHERE',
                     'having': 'HAVING', 'group': 'GROUP BY', 'order': 'ORDER BY'}[clause]
            label = f"subconsulta en {where} de {parent['label']} (línea {reader.line(reader.spans[start][0])})"
            scope_consumed = parent['consumed']
        level.update({'label': label + branch, 'consumed': scope_consumed})
        filters = []
        clause_start = {}
        for j in range(start, end):
            if depths[j] == depth and words[j] in ('from', 'where', 'having') and words[j] not in clause_start:
                clause_start[words[j]] = j
        if 'from' in clause_start:
            j = clause_start['from'] + 1
            stop = next((k for k in range(j, end) if depths[k] == depth and words[k] in _LEVEL_CLAUSE_END), end)
            while j < stop:
                if depths[j] != depth or words[j] not in ('join', 'left', 'right', 'inner', 'full', 'cross',
                                                           'natural'):
                    j += 1
                    continue
                kind_start = j
                while j < stop and words[j] in _JOIN_WORDS:
                    j += 1
                kind = ' '.join(words[kind_start:j])
                relation_end = next((k for k in range(j, stop) if depths[k] == depth and (
                    words[k] in ('on', 'using') or words[k] in _JOIN_WORDS or tokens[k] == ',')), stop)
                relation = reader.text(j, relation_end) if relation_end > j else '?'
                if words[j] == '(' or tokens[j] == '(':
                    relation = '(subconsulta) ' + ' '.join(tokens[reader.closing(j) + 1:relation_end])
                j = relation_end
                if j < stop and words[j] in ('on', 'using'):
                    condition_end = next((k for k in range(j + 1, stop) if depths[k] == depth and (
                        words[k] in _JOIN_WORDS or tokens[k] == ',')), stop)
                    if condition_end <= j + 1:
                        raise _Unsupported('ON vacío')
                    entry = {'clause': words[j].upper(), 'join': kind, 'joined_relation': relation.strip(),
                             'lines': reader.lines(j, condition_end)}
                    if words[j] == 'on':
                        entry['condition'] = reader.node(j + 1, condition_end, depth)
                    else:
                        entry['condition'] = {'condition': reader.text(j + 1, condition_end),
                                              'lines': reader.lines(j + 1, condition_end),
                                              'contains_subquery': False}
                    entry['effect'] = _join_effect(kind, relation.strip())
                    filters.append(entry)
                    j = condition_end
        for clause in ('where', 'having'):
            if clause not in clause_start:
                continue
            j = clause_start[clause] + 1
            stop = next((k for k in range(j, end) if depths[k] == depth and words[k] in _LEVEL_CLAUSE_END
                         and words[k] != clause), end)
            if stop <= j:
                raise _Unsupported(f'{clause.upper()} vacío')
            filters.append({
                'clause': clause.upper(), 'lines': reader.lines(clause_start[clause], stop),
                'condition': reader.node(j, stop, depth),
                'effect': ("Conserva solo las filas del nivel para las que la condición completa es TRUE; FALSE y "
                           "NULL las descartan." if clause == 'where' else
                           "Conserva solo los grupos para los que la condición completa es TRUE.")})
        level['filters'] = filters
    # FILTER (WHERE …) de un agregado: pertenece al nivel más interno que lo contiene.
    for index, word in enumerate(words):
        if word == 'filter' and index + 2 < len(tokens) and tokens[index + 1] == '(' \
                and words[index + 2] == 'where':
            close = reader.closing(index + 1)
            owner = max((level for level in levels if level['start'] < index < level['end']),
                        key=lambda level: level['start'])
            owner['filters'].append({
                'clause': 'FILTER', 'lines': reader.lines(index, close + 1),
                'condition': reader.node(index + 3, close, depths[index + 2]),
                'effect': "Solo las filas para las que la condición es TRUE entran en ese agregado; no descarta "
                          "filas del nivel."})
    for level in levels:
        scopes.append({'scope': level['label'], 'lines': reader.lines(level['start'], level['end']),
                       'consumed': level['consumed'], 'filters': level['filters']})
    return {'status': 'verified', 'guarantee': _FILTER_GUARANTEE, 'not_included': _FILTER_NOT_INCLUDED,
            'scopes': scopes}


_DAY_SOURCES = {'current_timestamp', 'now', 'transaction_timestamp', 'localtimestamp'}


def _day_expressions(tokens):
    """Formas soportadas de «día actual»: CURRENT_DATE y el instante de la transacción reducido a fecha con ::date,
    CAST(... AS date), date(...) o date_trunc('day', ...), con o sin AT TIME ZONE. Otras formas no se reconocen."""
    words = _words(tokens)
    found = []
    for index, word in enumerate(words):
        if index > 0 and tokens[index - 1] == '.':
            continue
        if word == 'current_date':
            found.append({'expression': 'CURRENT_DATE', 'zone': None})
            continue
        if word not in _DAY_SOURCES:
            continue
        called = index + 1 < len(tokens) and tokens[index + 1] == '('
        if word in _CALLED_ONLY and not called:
            continue
        end = _call_end(tokens, index) if called else index
        if end is None:
            continue
        start, zone = index, None
        if words[end + 1:end + 4] == ['at', 'time', 'zone'] and end + 4 < len(tokens):
            zone, end = tokens[end + 4], end + 4
        if start > 0 and tokens[start - 1] == '(' and end + 1 < len(tokens) and tokens[end + 1] == ')' and (
                start < 2 or words[start - 2] not in ('cast', 'date')):
            start, end = start - 1, end + 1
        before = words[max(0, start - 4):start]
        after = words[end + 1:end + 4]
        is_day = (after[:2] == ['::', 'date'] or (before[-2:] == ['cast', '('] and after[:3] == ['as', 'date', ')'])
                  or (before[-2:] == ['date', '('] and after[:1] == [')'])
                  or (before[-4:] == ['date_trunc', '(', "'day'", ','] and after[:1] == [')']))
        if is_day:
            found.append({'expression': ' '.join(tokens[index:index + 1]), 'zone': zone})
    return found


def uses_current_time(sql):
    """True si el SQL llama a una función de instante actual. Un SQL no analizable no se considera temporal."""
    try:
        return bool(_temporal_context(_tokens(sql), None)['current_time_functions'])
    except Exception:
        return False


def temporal_reference(sql, instant, schema, current_date=None, relative_bounds=None):
    """Referencia temporal de una consulta que usa el instante actual, o None.

    Solo describe: el instante de la transacción, las zonas que el SQL aplica, las columnas sin zona que usa cuya
    zona no está documentada y, en las formas soportadas, si el día actual del SQL es el día UTC de la transacción
    (comprobado con el CURRENT_DATE leído en ella). No afirma que esas columnas estén en UTC, que la conversión sea
    la pedida ni que la pregunta quisiera ese día.
    """
    if not instant:
        return None
    from backend.app.core.schema_registry import TEMPORAL_COLUMN_ZONES
    tokens = _tokens(sql)
    context = _temporal_context(tokens, schema)
    days = _day_expressions(tokens)
    zones, undocumented = set(), set()
    for function in context['current_time_functions']:
        zones.update(item['zone'] for item in function['conversions'] if item['zone'])
    for reference in context['naive_timestamp_references']:
        if reference['zone']:
            zones.add(reference['zone'])
        undocumented.update(name for name in reference['columns_with_this_name'] if name not in TEMPORAL_COLUMN_ZONES)
    applied = sorted({zone.strip("'") for zone in zones} - {'UTC'})
    day_zones = {(item['zone'] or 'UTC').strip("'").upper() for item in days}
    day_basis = None if not days else ('utc_transaction_day' if day_zones == {'UTC'} else 'other_zone')
    return {'instant_utc': instant, 'session_time_zone': 'UTC', 'zones_applied_by_sql': applied,
            'day_basis': day_basis, 'transaction_day_utc': instant[:10], 'relative_bounds': relative_bounds or [],
            'day_verified': day_basis == 'utc_transaction_day' and current_date == instant[:10],
            'columns_without_documented_zone': sorted(undocumented), 'schema_available': schema is not None}


def operation_facts(sql, schema):
    """Hechos deterministas; ningún fallo de análisis se propaga."""
    facts = {}
    try:
        tokens = _tokens(sql)
        depths = _depths(tokens)
    except Exception as exc:
        return {'status': 'unknown', 'reason': str(exc)}
    for key, function in (('grouping_identity', lambda: _grouping_identity(tokens, depths, schema)),
                          ('ordering_context', lambda: _ordering_context(tokens, depths)),
                          ('filter_contexts', lambda: _filter_contexts(tokens, depths)),
                          ('temporal_context', lambda: _temporal_context(tokens, schema)),
                          ('row_filters', lambda: _row_filters(sql))):
        try:
            facts[key] = function()
        except Exception as exc:  # hechos informativos: un fallo nunca bloquea la revisión
            facts[key] = {'status': 'unknown', 'reason': str(exc) or type(exc).__name__}
    return facts
