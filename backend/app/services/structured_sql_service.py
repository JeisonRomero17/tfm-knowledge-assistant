import copy
import json
import re
from decimal import Decimal, InvalidOperation
from backend.app.services.performance_service import measure_stage
from backend.app.services.selection_criteria_service import assert_selection_criteria

class SQLCompilationError(ValueError):
    """Fallo de compilación; mensaje detallado solo para reparación y diagnóstico."""


OPERATORS = {'eq': '=', 'ne': '<>', 'gt': '>', 'ge': '>=', 'lt': '<', 'le': '<='}


def quoted(value):
    return "'" + str(value).replace("'", "''") + "'"


def identifier(value):
    return '"' + value.replace('"', '""') + '"'


def numbers(text):
    return {Decimal(v.replace(',', '.')) for v in re.findall(
        r'(?<!\w)[+-]?\d+(?:[.,]\d+)?(?!\w)', text or '')}

def has_documentary_quote(quote, texts):
    # Tolerar presentación de citas, nunca paráfrasis ni cambios de contenido.
    quote = (quote or "").strip()
    if len(quote) >= 2 and quote.startswith('"') and quote.endswith('"'):
        try:
            decoded = json.loads(quote)
            if isinstance(decoded, str):
                quote = decoded.strip()
        except (ValueError, TypeError):
            pass
    pairs = {'"': '"', "'": "'", "“": "”", "‘": "’", "«": "»"}
    while len(quote) >= 2 and quote[0] in pairs and quote[-1] == pairs[quote[0]]:
        quote = quote[1:-1].strip()
    # Solo escapes de espacio: no decodificar Unicode ni otros caracteres.
    for escaped, whitespace in (("\\n", "\n"), ("\\r", "\r"), ("\\t", "\t")):
        quote = quote.replace(escaped, whitespace)
    normalized_quote = " ".join(quote.split())
    return bool(normalized_quote) and any(
        normalized_quote in " ".join(text.split())
        for text in texts
    )

def evidence_texts(scope, dependency_context):
    texts = []
    def visit(value):
        if isinstance(value, dict):
            if isinstance(value.get('text'), str):
                texts.append(value['text'])
            for child in value.values():
                if isinstance(child, (dict, list)):
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(scope.get('documentation_evidence', []))
    if dependency_context:
        try:
            visit(json.loads(dependency_context))
        except (ValueError, TypeError):
            texts.append(str(dependency_context))
    return texts

@measure_stage("sql.compile")
def compile_structured_query(query, scope, schema, dependency_context=None):
    if scope:
        assert_selection_criteria(scope.get('criteria', {}))
    # Validar también si se recibe una instancia construida sin validación.
    # El límite modifica únicamente la presentación de esta operación.
    limit = query.limit
    if limit is not None and (type(limit) is not int or limit <= 0):
        raise ValueError('El límite del listado debe ser un entero positivo.')
    if query.operation == 'count' and limit is not None:
        raise ValueError('El conteo estructurado no admite límite de listado.')
    if not scope or scope.get('domain') != schema.get('domain'):
        raise ValueError('La vía estructurada requiere un ámbito del dominio actual.')
    table = next((t for t in schema['tables']
                  if t['qualified_name'] == scope.get('entity')), None)
    if table is None:
        raise ValueError('La entidad estructurada no está autorizada.')
    parts = table['qualified_name'].split('.')
    if len(parts) != 2:
        raise ValueError('La entidad debe tener formato esquema.tabla.')
    # Los nombres proceden del catálogo; el modelo no proporciona FROM.
    table_sql = '.'.join(parts) if all(re.fullmatch(r'[a-z_][a-z0-9_]*', p) for p in parts) else '.'.join(map(identifier, parts))
    columns = {c['name']: c for c in table['columns']}
    categories = table.get('categorical_values', {})
    def column(name):
        if name not in columns:
            raise ValueError(
                f'Columna no autorizada: {name}. No pertenece a la entidad base '
                f"{table['qualified_name']}. La vía estructurada solo admite esa tabla. "
                'Si el dato solicitado pertenece a otra tabla autorizada y existe '
                'una relación autorizada, devuelve structured_query=null y SQL '
                'con el JOIN correspondiente. No elimines el campo solicitado '
                'para superar la validación. Si no existe el dato o la relación, '
                'declara answerable=false; no inventes columnas ni relaciones.'
            )
        return identifier(name)
    def enum_values(name, values):
        allowed = categories.get(name)
        if allowed and any(v not in map(str, allowed) for v in values):
            raise ValueError(f'Valor no autorizado para {name}.')

    criteria = {k: v for k, v in scope.get('criteria', {}).items() if k != 'output'}
    offered = {}
    for binding in query.criteria:
        if binding.key in offered or binding.key not in criteria:
            raise ValueError('Claves estructuradas duplicadas o desconocidas.')
        offered[binding.key] = binding.model_dump()
    old = scope.get('selection_contract') or {}
    cached = old.get('bindings', {}) if old.get('version') == 1 and old.get('domain') == scope['domain'] and old.get('entity') == scope['entity'] else {}
    missing = []

    for key, criterion in criteria.items():
        previous = cached.get(key, {})
        snapshot = {
            name: criterion.get(name)
            for name in ("statement", "origin")
        }

        reusable = (
            previous.get("criterion") == snapshot
            and previous.get("binding") is not None
        )

        if key not in offered and not reusable:
            missing.append(key)

    if missing:
        raise ValueError(
            "Representación estructurada incompleta. "
            "Claves faltantes: "
            + json.dumps(missing, ensure_ascii=False)
            + ". Devuelve un binding independiente para cada clave de "
            + json.dumps(list(criteria), ensure_ascii=False)
            + ". No agrupes todos los filtros dentro de population. "
            "Asigna cada condición al criterio que la respalda. "
            "Si population solo repite condiciones cubiertas por los otros "
            "bindings, usa conditions=[] para population. "
            "Conserva todas las condiciones de selección."
        )
    texts = evidence_texts(scope, dependency_context)
    bindings, checks, all_predicates = {}, [], []
    all_values = set()

    for key, criterion in criteria.items():
        snapshot = {k: criterion.get(k) for k in ('statement', 'origin')}
        previous = cached.get(key, {})
        reuse = previous.get('criterion') == snapshot
        binding = previous.get('binding') if reuse else offered.get(key)
        if binding is None:
            raise ValueError(f'Falta la representación estructurada de {key}.')
        # Validar también lo recuperado del estado; nunca confiar en SQL almacenado.
        from backend.app.models.sql_models import SQLCriterionBinding
        binding = SQLCriterionBinding.model_validate(binding).model_dump()
        predicates, literal_numbers, literal_values = [], set(), set()
        for condition in binding['conditions']:
            values = condition['values']
            literal_values.update(values)
            if condition['kind'] == 'column':
                if condition['duration'] is not None:
                    raise ValueError('Una condición de columna no admite duración.')
                name = condition['column']
                expression = column(name)
                enum_values(name, values)
                for value in values:
                    literal_numbers.update(numbers(value))
            else:
                d = condition['duration']
                if condition['column'] is not None or not d:
                    raise ValueError('Definición de duración inválida.')
                if not has_documentary_quote(d['evidence_quote'], texts):
                    raise ValueError('La fórmula de duración necesita una cita documental literal.')
                start, end, status = (column(d[n]) for n in ('start_column', 'end_column', 'status_column'))
                for name in (d['start_column'], d['end_column']):
                    kind = str(columns[name]['type']).lower()
                    if 'timestamp' not in kind and kind != 'date':
                        raise ValueError('Una duración necesita columnas temporales.')
                if str(columns[d['start_column']]['type']).lower() == 'date':
                    start += '::timestamp'
                if str(columns[d['end_column']]['type']).lower() == 'date':
                    end += '::timestamp'
                units = {
                    'hours': r'\b(?:horas?|hours?)\b',
                    'minutes': r'\b(?:minutos?|minutes?)\b',
                    'days': r'\b(?:días?|dias?|days?)\b',
                }
                unit_text = criterion.get('statement', '') if criterion.get('origin') == 'user' else d['evidence_quote']
                explicit_units = {unit for unit, pattern in units.items() if re.search(pattern, unit_text, re.I)}
                if len(explicit_units) == 1 and d['unit'] not in explicit_units:
                    raise ValueError(f'{key}: la unidad no coincide con la definición vigente.')
                finished, running = d['finished_values'], d['running_values']
                if not finished or set(finished) & set(running):
                    raise ValueError('Estados de duración vacíos o incompatibles.')
                enum_values(d['status_column'], finished + running)
                allowed_states = categories.get(d['status_column'])
                if allowed_states and set(finished + running) != set(map(str, allowed_states)):
                    raise ValueError('La duración debe cubrir los estados del catálogo; no omitas la rama de casos abiertos.')
                divisor = {'hours': '3600.0', 'minutes': '60.0', 'days': '86400.0'}[d['unit']]
                expression = (
                    f'(CASE WHEN {status} IN ({", ".join(map(quoted, finished))}) '
                    f'AND {end} >= {start} THEN EXTRACT(EPOCH FROM ({end} - {start})) / {divisor}'
                )
                if running:
                    expression += (
                        f' WHEN {status} IN ({", ".join(map(quoted, running))}) '
                        f'AND CURRENT_TIMESTAMP >= {start} THEN '
                        f'EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - {start})) / {divisor}'
                    )
                expression += ' ELSE NULL END)'
                numeric = []
                for value in values:
                    if not re.fullmatch(r'[+-]?\d+(?:[.,]\d+)?', value):
                        raise ValueError('El umbral debe ser un decimal explícito.')
                    try:
                        number = Decimal(value.replace(',', '.'))
                    except InvalidOperation as exc:
                        raise ValueError('Umbral de duración no numérico.') from exc
                    if not number.is_finite() or number < 0:
                        raise ValueError('Umbral de duración inválido.')
                    literal_numbers.add(number)
                    numeric.append(format(number, 'f'))
                values = numeric

            op = condition['operator']
            if op in ('is_null', 'not_null'):
                if values or condition['kind'] != 'column':
                    raise ValueError('Comprobación de nulos inválida.')
                predicate = expression + (' IS NULL' if op == 'is_null' else ' IS NOT NULL')
            else:
                if not values or (op in OPERATORS and len(values) != 1):
                    raise ValueError('Cantidad de valores incompatible con el operador.')
                rendered = values if condition['kind'] == 'duration' else list(map(quoted, values))
                if op in ('in', 'not_in'):
                    predicate = f'{expression} {"IN" if op == "in" else "NOT IN"} ({", ".join(rendered)})'
                else:
                    predicate = f'{expression} {OPERATORS[op]} {rendered[0]}'
            if criterion.get('origin') == 'documentation':
                values_numbers = set().union(*(numbers(v) for v in condition['values']))
                quote = condition['value_quote']
                if values_numbers and (
                    not has_documentary_quote(quote, texts)
                    or not values_numbers <= numbers(quote)
                ):
                    raise ValueError(f'{key}: el valor numérico carece de cita documental literal.')
            predicates.append(predicate)

        # Este control no acredita por sí solo toda la semántica del lenguaje.
        # Impide sustituir u omitir cantidades explícitas del criterio vigente.
        expected_numbers = numbers(criterion.get("statement"))

        if (
            criterion.get("origin") == "user"
            and expected_numbers != literal_numbers
        ):
            expected = sorted(str(value) for value in expected_numbers)
            received = sorted(str(value) for value in literal_numbers)

            raise ValueError(
                f"{key}: las cantidades estructuradas no coinciden "
                f"con el criterio vigente. "
                f"Esperadas={expected}; recibidas={received}."
            )
        all_values.update(literal_values)
        if not predicates and key != 'population':
            raise ValueError(f'{key}: un criterio de selección no puede quedar sin condiciones.')
        all_predicates.extend(predicates)
        checks.append({'key': key, 'covered': True,
                       'sql_fragments': predicates or [f'FROM {table_sql}'],
                       'reason': 'Construido por el backend desde la representación estructurada.'})
        bindings[key] = {'criterion': snapshot, 'binding': binding}

    for key, criterion in criteria.items():
        for options in categories.values():
            for option in map(str, options):
                if re.search(r'(?<!\w)' + re.escape(option) + r'(?!\w)', criterion.get('statement', '')) and option not in all_values:
                    raise ValueError(f'{key}: falta el valor explícito {option}.')

    if query.operation == 'count':
        if query.columns or query.order_by:
            raise ValueError('El conteo estructurado no admite columnas ni ordenación.')
        projection = 'COUNT(*) AS count'
    else:
        if not query.columns:
            raise ValueError('El listado requiere columnas explícitas.')
        projection = ', '.join(column(name) for name in query.columns)
    sql = f'SELECT {projection}\nFROM {table_sql}'
    if all_predicates:
        sql += '\nWHERE ' + '\n  AND '.join(f'({p})' for p in all_predicates)
    if query.operation == 'list' and query.order_by:
        sql += '\nORDER BY ' + ', '.join(column(name) for name in query.order_by)
    if query.operation == 'list' and limit is not None:
        sql += f'\nLIMIT {limit}'
    sql += ';'
    return {'sql': sql, 'tables': [table['qualified_name']], 'checks': checks,
            'selection_contract': {'version': 1, 'domain': scope['domain'], 'entity': scope['entity'], 'bindings': copy.deepcopy(bindings)}}

def cached_count_query(sql, scope):
    from backend.app.models.sql_models import SQLStructuredQuery

    if not isinstance(scope, dict):
        return None

    criteria = {
        key: value
        for key, value in scope.get("criteria", {}).items()
        if key != "output"
    }
    contract = scope.get("selection_contract") or {}

    if (
        not criteria
        or contract.get("version") != 1
        or contract.get("domain") != scope.get("domain")
        or contract.get("entity") != scope.get("entity")
    ):
        return None

    # Reutilizar únicamente criterios que siguen vigentes sin cambios.
    for key, criterion in criteria.items():
        previous = contract.get("bindings", {}).get(key, {})
        snapshot = {
            name: criterion.get(name)
            for name in ("statement", "origin")
        }
        if (
            previous.get("criterion") != snapshot
            or not previous.get("binding")
        ):
            return None

    # Reconocer solo conteos simples sobre la entidad autorizada.
    entity = scope.get("entity", "")
    if not re.fullmatch(
        r"[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*",
        entity,
    ):
        return None

    candidate = sql.strip().removesuffix(";").strip()
    remaining = re.sub(
        r"^SELECT\b", "", candidate, count=1, flags=re.I
    )
    if re.search(
        r";|--|/\*|\b(select|join|union|intersect|except|group|"
        r"having|order|limit|offset|window|for)\b",
        remaining,
        re.I,
    ):
        return None

    pattern = (
        r"SELECT\s+COUNT\s*\(\s*\*\s*\)"
        r"(?:\s+AS\s+[a-z_][a-z0-9_]*)?\s+FROM\s+"
        + re.escape(entity)
        + r"(?:\s+(?:AS\s+)?(?!WHERE\b)[a-z_][a-z0-9_]*)?"
        + r"(?:\s+WHERE\s+.+)?"
    )
    if not re.fullmatch(pattern, candidate, flags=re.I | re.S):
        return None

    # El compilador recupera y valida las condiciones guardadas.
    # Las claves eliminadas del estado quedan fuera.
    return SQLStructuredQuery(
        operation="count",
        columns=[],
        order_by=[],
        criteria=[],
    )

def is_simple_count_query(sql, scope):
    if not isinstance(scope, dict):
        return False

    entity = scope.get("entity", "")
    if not re.fullmatch(
        r"[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*",
        entity,
    ):
        return False

    candidate = sql.strip().removesuffix(";").strip()
    remaining = re.sub(
        r"^SELECT\b", "", candidate, count=1, flags=re.I
    )

    if re.search(
        r";|--|/\*|\b(select|join|union|intersect|except|group|"
        r"having|order|limit|offset|window|for)\b",
        remaining,
        re.I,
    ):
        return False

    pattern = (
        r"SELECT\s+COUNT\s*\(\s*\*\s*\)"
        r"(?:\s+AS\s+[a-z_][a-z0-9_]*)?\s+FROM\s+"
        + re.escape(entity)
        + r"(?:\s+(?:AS\s+)?(?!WHERE\b)[a-z_][a-z0-9_]*)?"
        + r"(?:\s+WHERE\s+.+)?"
    )

    return re.fullmatch(
        pattern, candidate, flags=re.I | re.S
    ) is not None
