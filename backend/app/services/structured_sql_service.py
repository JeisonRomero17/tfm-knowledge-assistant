import copy
import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from backend.app.services.performance_service import measure_stage
from backend.app.services.selection_criteria_service import assert_selection_criteria

class SQLCompilationError(ValueError):
    """Fallo de compilación; mensaje detallado solo para reparación y diagnóstico."""

class ConditionalRuleRequired(SQLCompilationError):
    """La representación escalar propuesta perdió una dependencia documental."""


OPERATORS = {'eq': '=', 'ne': '<>', 'gt': '>', 'ge': '>=', 'lt': '<', 'le': '<='}


def quoted(value):
    return "'" + str(value).replace("'", "''") + "'"


def identifier(value):
    return '"' + value.replace('"', '""') + '"'


def numbers(text):
    return {Decimal(v.replace(',', '.')) for v in re.findall(
        r'(?<!\w)[+-]?\d+(?:[.,]\d+)?(?!\w)', text or '')}

# Constantes que el lenguaje fija sin escribir la cifra. Es un léxico cerrado
# del idioma, no de proyectos ni columnas: cada significado admite solo el
# valor 0 y los operadores que expresa. Las negaciones se reconocen primero.
SEMANTIC_CONSTANTS = (
    ('non_negative', r'no\s+(?:(?:es|sea|son|sean|resulta|resulte|resultan|resulten)\s+)?negativ[oa]s?|non-?negatives?', ('ge',)),
    ('non_positive', r'no\s+(?:(?:es|sea|son|sean|resulta|resulte|resultan|resulten)\s+)?positiv[oa]s?|non-?positives?', ('le',)),
    ('negative', r'negativ[oa]s?|negatives?', ('lt',)),
    ('positive', r'positiv[oa]s?|positives?', ('gt',)),
    ('zero', r'cero|zero', ('eq', 'ne', 'gt', 'ge', 'lt', 'le')),
)
# Una negación cercana no capturada arriba vuelve ambiguo un signo.
NEGATION_BEFORE = r'(?:\b(?:no|sin|ni|nunca|excepto|salvo|excluy\w*|distint\w*|not|without|except)\b\W+(?:\w+\W+){0,2})$'
# Periodos relativos que la vía estructurada representa. Léxico cerrado: cualquier otra expresión temporal no se acredita.
# (value_source, expresión, operador, límite inferior incluido o None, límite superior excluido), sobre el día UTC de la transacción.
_WEEK_START = "date_trunc('week', CURRENT_DATE)::date"
RELATIVE_PERIODS = (
    ('before_current_day', r'antes\s+de\s+hoy', 'lt', None, 'CURRENT_DATE'),
    ('last_seven_days', r'[uú]ltimos\s+(?:siete|7)\s+d[ií]as', 'eq', 'CURRENT_DATE - 6', 'CURRENT_DATE + 1'),
    ('current_week', r'esta\s+semana', 'eq', _WEEK_START, f'{_WEEK_START} + 7'),
    ('previous_day', r'ayer', 'eq', 'CURRENT_DATE - 1', 'CURRENT_DATE'),
    ('current_day', r'(?:el\s+d[ií]a\s+de\s+)?hoy', 'eq', 'CURRENT_DATE', 'CURRENT_DATE + 1'),
)
RELATIVE_SOURCES = {item[0] for item in RELATIVE_PERIODS}
OTHER_TIME_EXPRESSION = re.compile(
    r'(?<!\w)(?:antes|despu[eé]s|ayer|hoy|ma[nñ]ana|semanas?|mes(?:es)?|a[nñ]os?|anterior(?:es)?|posterior(?:es)?|pasad[oa]s?|'
    r'pr[oó]xim[oa]s?|[uú]ltim[oa]s?|desde|hasta|horas?|d[ií]as?|a\s+las)(?!\w)',
    re.IGNORECASE,
)
# Lectura de un periodo en la pregunta: un hecho fechado exige el periodo; «están abiertos hoy» es el estado actual.
EVENT_WORDS = re.compile(
    r'(?<!\w)(?:cre[aáeó]\w*|registr\w*|emiti\w*|emit\w*|recib\w*|cerr\w*|abri\w*|actualiz\w*|modific\w*|gener\w*|solicit\w*|ingres\w*)(?!\w)',
    re.IGNORECASE,
)
PERIOD_CONNECTORS = {'a', 'al', 'de', 'del', 'el', 'en', 'la', 'las', 'lo', 'los', 'para', 'por', 'y'}
STATE_WORDS = re.compile(r'(?<!\w)(?:est[aá]n?|hay|sigue|siguen)(?!\w)', re.IGNORECASE)
# «están cerrados hoy» describe el estado aunque el participio sea de un evento; «se están creando hoy» no.
CURRENT_STATE_PHRASE = re.compile(r'(?<!\w)(?:est[aá]n?|sigue|siguen)\s+(?!\w+ndo(?!\w))\w+\s+hoy(?!\w)', re.IGNORECASE)
# Un seguimiento que retira el periodo lo nombra sin pedirlo.
WITHDRAWN_PERIOD = re.compile(
    r'(?<!\w)(?:quita|quitar|elimina|eliminar|retira|retirar|borra|borrar|ignora|ignorar|olvida|olvidar|descarta|descartar|'
    r'sin\s+(?:contar|(?:(?:el|la|ese|esa)\s+)?(?:filtro|criterio|periodo|fecha|condici[oó]n|restricci[oó]n)))(?!\w)\W+(?:\w+\W+){0,4}$',
    re.IGNORECASE,
)
_DATE = r'\d{4}-\d{2}-\d{2}'
_TIME = r'[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?'
TEMPORAL_LITERALS = {
    'date': re.compile(_DATE),
    'timestamp': re.compile(_DATE + f'(?:{_TIME})?'),
    'timestamptz': re.compile(_DATE + f'(?:{_TIME}(?:Z|[+-]\\d{{2}}(?::\\d{{2}})?)?)?'),
}
NUMERIC_TYPE = r'\b(?:smallint|integer|bigint|int[248]?|numeric|decimal|real|double precision|float[48]?|money)\b'


def _plain(text):
    return ' '.join((text or '').casefold().split())


def semantic_meanings(text):
    """Significados inequívocos presentes en el texto; 'ambiguous' si hay duda."""
    remaining, found = _plain(text), set()
    for meaning, pattern, _ in SEMANTIC_CONSTANTS:
        for match in list(re.finditer(r'(?<!\w)(?:' + pattern + r')(?!\w)', remaining)):
            sign = meaning in ('negative', 'positive')
            negated = sign and re.search(NEGATION_BEFORE, remaining[:match.start()])
            found.add('ambiguous' if negated else meaning)
        remaining = re.sub(r'(?<!\w)(?:' + pattern + r')(?!\w)', lambda m: ' ' * len(m.group()), remaining)
    return found


def accredited_derivation(statement):
    """Constante que el backend acredita a partir de la statement.

    Solo si la statement expresa exactamente un significado del léxico, sin
    ambigüedad. Devuelve la cita literal, el significado, los operadores y el
    único valor admitidos, o None. No sustituye a validate_derived_constant:
    lo que proponga el modelo se sigue validando al compilar.
    """
    meanings = semantic_meanings(statement)
    if len(meanings) != 1 or 'ambiguous' in meanings:
        return None
    meaning = next(iter(meanings))
    pattern, operators = next((p, ops) for name, p, ops in SEMANTIC_CONSTANTS if name == meaning)
    match = re.search(r'(?<!\w)(?:' + pattern + r')(?!\w)', statement or '', re.I)
    if match is None:
        return None
    return {
        'value_source': 'derived',
        'derivation': {'meaning': meaning, 'expression_quote': match.group()},
        'operators': list(operators),
        'values': ['0'],
    }


def _period_mentions(text):
    """(periodo, texto, posición) de las expresiones del léxico presentes en el texto, sin juzgar si son admisibles."""
    remaining, found = text or '', []
    for source, pattern, *_ in RELATIVE_PERIODS:
        expression = re.compile(r'(?<!\w)' + pattern + r'(?!\w)', re.IGNORECASE)
        found.extend((source, match.group(), match.start()) for match in expression.finditer(remaining))
        remaining = expression.sub(lambda match: ' ' * len(match.group()), remaining)
    return found


def _requested_period_mentions(question):
    """Periodos que la pregunta pide: excluye los que un seguimiento retira."""
    return [item for item in _period_mentions(question) if not WITHDRAWN_PERIOD.search((question or '')[:item[2]])]


def temporal_reading(question):
    """Cómo se lee el periodo de la pregunta: None sin periodo, state, event o ambiguous."""
    mentions = _requested_period_mentions(question)
    if not mentions:
        return None
    if len(mentions) > 1 or mentions[0][0] != 'current_day':
        return 'event'
    phrase = CURRENT_STATE_PHRASE.search(question)
    if phrase and not EVENT_WORDS.search(question[:phrase.start()] + ' ' + question[phrase.end():]):
        return 'state'
    if EVENT_WORDS.search(question):
        return 'event'
    return 'state' if STATE_WORDS.search(question) else 'ambiguous'


def temporal_period_lost(question, scope):
    """Expresiones de periodo sin un criterio propio del usuario que las exprese en su statement y las cite. Vacío si es estado actual."""
    if temporal_reading(question) in (None, 'state'):
        return []
    held = set()
    for key, criterion in ((scope or {}).get('criteria') or {}).items():
        if key != 'population' and isinstance(criterion, dict) and criterion.get('origin') == 'user':
            cited = {item[0] for item in _period_mentions(criterion.get('evidence_quote'))}
            held |= cited & {item[0] for item in _period_mentions(criterion.get('statement'))}
    return [matched for source, matched, _ in _requested_period_mentions(question) if source not in held]


def temporal_periods_to_clarify(question, scope):
    """Expresiones de una lectura ambigua: no se decide por el usuario, salvo que la selección ya tenga ese periodo acreditado."""
    if temporal_reading(question) != 'ambiguous':
        return []
    contract = (scope or {}).get('selection_contract') or {}
    stored = {condition.get('value_source') for value in (contract.get('bindings') or {}).values()
              for condition in (value.get('binding') or {}).get('conditions', [])}
    return [matched for source, matched, _ in _requested_period_mentions(question) if source not in stored]


def _only_expresses_a_period(text):
    '''El texto cita un periodo y, sin él, solo quedan palabras vacías.'''
    mentions = _period_mentions(text)
    if not mentions:
        return False
    remaining = text
    for _, matched, _ in mentions:
        remaining = remaining.replace(matched, ' ', 1)
    return not (set(re.findall(r'\w+', remaining.casefold())) - PERIOD_CONNECTORS)


def temporal_state_conflicts(question, scope, previous_scope=None):
    '''Claves nuevas o cambiadas que expresan como criterio el periodo de una pregunta sobre el estado actual.

    Se juzga el significado, no el nombre: la statement expresa ese periodo o la cita no contiene otra cosa. Un filtro de
    estado cuya cita incluye el periodo es legítimo si su statement no lo expresa, y un criterio heredado no se revisa.
    '''
    if temporal_reading(question) != 'state':
        return []
    periods = {item[0] for item in _requested_period_mentions(question)}
    inherited = (previous_scope or {}).get('criteria') or {}
    conflicts = []
    for key, criterion in ((scope or {}).get('criteria') or {}).items():
        if not isinstance(criterion, dict) or criterion.get('origin') != 'user':
            continue
        if isinstance(inherited.get(key), dict) and inherited[key].get('statement') == criterion.get('statement'):
            continue
        stated = {item[0] for item in _period_mentions(criterion.get('statement'))} & periods
        if stated or _only_expresses_a_period(criterion.get('evidence_quote') or ''):
            conflicts.append(key)
    return conflicts


def period_only_keys(scope, keys):
    '''De las keys en conflicto, las que solo expresan el periodo: su cita no contiene nada más que el periodo y palabras
    vacías. Las demás (mixtas, p. ej. cita «están abiertos hoy») contienen otro criterio que hay que conservar.'''
    criteria = (scope or {}).get('criteria') or {}
    return [key for key in keys if _only_expresses_a_period((criteria.get(key) or {}).get('evidence_quote') or '')]


def temporal_state_conflict_message(question, keys, inherited=(), period_only=None):
    '''Motivo del rechazo: la corrección única lo recibe tal cual.

    Distingue, por key, retirar solo el periodo de eliminar un criterio completo. Una key cuyo único contenido es el
    periodo se omite si es nueva (nunca se guardó: action=remove no tiene nada que retirar) o se retira con remove si es
    heredada. Una key mixta contiene otro criterio: se conserva y solo se quita el periodo de su statement.
    period_only=None mantiene la forma anterior (sin clasificar), para quien no tenga el ámbito.'''
    names = ', '.join(f'«{item[1]}»' for item in _requested_period_mentions(question))
    listed = ', '.join(keys)
    only = list(keys) if period_only is None else [key for key in keys if key in set(period_only)]
    mixed = [] if period_only is None else [key for key in keys if key not in set(period_only)]
    new = [key for key in only if key not in set(inherited or ())]
    old = [key for key in only if key in set(inherited or ())]
    how = []
    if new:
        how.append(f'Las keys {", ".join(new)} son nuevas en esta petición y no están guardadas: si su único contenido es ese '
                   'periodo, no las incluyas en changes (no uses action=remove para ellas); si contienen otro criterio, '
                   'quita el periodo de su statement.')
    if old:
        how.append(f'Las keys {", ".join(old)} vienen del análisis vigente: si su único contenido es ese periodo, '
                   'retíralas con action=remove; si contienen otro criterio, quita el periodo de su statement.')
    if mixed:
        how.append(f'Las keys {", ".join(mixed)} contienen además otro criterio: consérvalas con action=set, quita solo '
                   f'{names} de su statement y cita en evidence_quote el criterio que expresan. No las elimines ni las omitas.')
    return (f'En esta pregunta {names} describe el estado actual, no un periodo. Las keys {listed} no pueden expresarlo. '
            + ' '.join(how) + ' Conserva los demás criterios.')


def removed_mixed_keys(candidate, required):
    '''(scope_id, key) mixtas que la corrección debía conservar y ya no están en el candidato.'''
    present = {(scope.get('scope_id'), key) for scope in (candidate or {}).get('scopes', []) for key in (scope.get('criteria') or {})}
    return sorted(pair for pair in required if pair not in present)


def lost_period_message(periods):
    """Mensaje único del periodo perdido: lo comparten la corrección del estado y la guarda final."""
    names = ', '.join(f'«{item}»' for item in periods)
    return (f'La pregunta indica {names}, pero ese periodo no quedó en los criterios de la selección. '
            'No se ejecuta la consulta para no publicar un resultado sin ese periodo.')


def temporal_period_hint(question):
    """Orientación para la corrección única del estado: no añade intentos. Una lectura ambigua no se orienta: se aclara."""
    if temporal_reading(question) != 'event':
        return ''
    names = ', '.join(f'«{item[1]}»' for item in _requested_period_mentions(question))
    return (f'La pregunta indica el periodo {names}: consérvalo en una key propia, distinta de population, '
            'con un evidence_quote literal que lo contenga. No lo elimines. ')


def validate_temporal_literals(key, name, column_type, values):
    """Sobre una columna temporal, un literal debe ser una fecha o un instante explícitos y válidos para su tipo."""
    kind = str(column_type or '').lower()
    family = ('date' if kind == 'date' else 'timestamptz' if 'timestamp' in kind and 'with time zone' in kind else
              'timestamp' if 'timestamp' in kind else None)
    if family is None:
        return
    for value in values:
        text = str(value).strip()
        valid = TEMPORAL_LITERALS[family].fullmatch(text) is not None
        if valid:
            try:
                datetime.fromisoformat(text.replace('Z', '+00:00'))
            except ValueError:
                valid = False
        if not valid:
            raise ValueError(
                f'{key}: {name} solo admite fechas o instantes explícitos válidos para su tipo; «{value}» no lo es. '
                'Un periodo relativo no se escribe como literal. Si no puede representarse, declara answerable=false.'
            )


def _relative_period(text, strict=True):
    """(value_source, expresión) si el texto contiene exactamente un periodo admitido, sin negación ni otra expresión temporal."""
    original, remaining, found = text or '', text or '', []
    for source, pattern, *_ in RELATIVE_PERIODS:
        expression = re.compile(r'(?<!\w)' + pattern + r'(?!\w)', re.IGNORECASE)
        found.extend((source, match.group(), match.start()) for match in expression.finditer(remaining))
        remaining = expression.sub(lambda match: ' ' * len(match.group()), remaining)
    if len(found) != 1 or OTHER_TIME_EXPRESSION.search(remaining) or (strict and re.search(r'\d', remaining)):
        return None
    source, matched, start = found[0]
    return None if re.search(NEGATION_BEFORE, original[:start].casefold()) else (source, matched)


def accredited_temporal_bound(key, criterion, question):
    """Periodo relativo acreditado por el backend, o None.

    Solo desde texto del usuario: un criterio origin=user, distinto de population, cuya statement y cuya cita literal
    de la pregunta contienen el mismo periodo una vez, sin negación ni otra expresión temporal. Una declaración del
    modelo no lo activa. question=None solo se admite al reutilizar un binding ya acreditado.
    """
    from backend.app.services.literal_quote_service import USER_TEXT, is_literal
    if key == 'population' or not isinstance(criterion, dict) or criterion.get('origin') != 'user':
        return None
    if question is not None and temporal_reading(question) in (None, 'state'):
        return None
    statement, evidence = criterion.get('statement') or '', criterion.get('evidence_quote') or ''
    in_statement, in_evidence = _relative_period(statement), _relative_period(evidence)
    if in_statement is None or in_evidence is None or in_statement[0] != in_evidence[0]:
        return None
    if question is not None:
        in_question = _relative_period(question, strict=False)
        if in_question is None or in_question[0] != in_statement[0] or not is_literal(evidence, question, USER_TEXT):
            return None
    source, matched = in_statement
    operator = next(item[2] for item in RELATIVE_PERIODS if item[0] == source)
    return {
        'value_source': source, 'operator': operator, 'values': [], 'value_quote': matched,
        'instruction': ('Para esta clave usa una condición kind=column sobre la columna temporal autorizada que indica la '
                        'solicitud, con estos value_source, operator, values y value_quote. El backend compila el intervalo '
                        'en UTC. No declares answerable=false por este periodo.'),
    }


def accredited_bound_for_request(key, criterion, scope, question):
    """Periodo acreditado para esta solicitud: un seguimiento que conserva un periodo ya acreditado no necesita repetirlo."""
    contract = (scope or {}).get('selection_contract') or {}
    previous = contract.get('bindings', {}).get(key, {}) if contract.get('version') == 1 else {}
    snapshot = {name: (criterion or {}).get(name) for name in ('statement', 'origin')}
    kept = previous.get('criterion') == snapshot and any(
        condition.get('value_source') in RELATIVE_SOURCES for condition in (previous.get('binding') or {}).get('conditions', []))
    return accredited_temporal_bound(key, criterion, None if kept else question)


def validate_current_day_bound(key, condition, criterion, columns, question, reused, source):
    """Un periodo relativo solo se compila si el backend lo acredita y su forma es exactamente la acreditada."""
    if not reused and question is None:
        raise ValueError(f'{key}: {source} requiere la pregunta actual para acreditarse.')
    accredited = accredited_temporal_bound(key, criterion, None if reused else question)
    if accredited is None or accredited['value_source'] != source:
        raise ValueError(
            f'{key}: {source} no está acreditado por el texto del usuario. '
            'Si el periodo no puede representarse, declara answerable=false.'
        )
    if condition['kind'] != 'column' or condition['duration'] is not None:
        raise ValueError(f'{key}: {source} requiere una condición de columna.')
    quoted = _relative_period(condition.get('value_quote') or '')
    if condition['operator'] != accredited['operator'] or condition['values'] or quoted is None or quoted[0] != source:
        raise ValueError(f'{key}: {source} solo admite operator={accredited["operator"]}, values=[] y value_quote con la expresión acreditada.')
    kind = str(columns[condition['column']].get('type', '')).lower()
    if 'timestamp' not in kind and kind != 'date':
        raise ValueError(f'{key}: {source} solo se compara con columnas temporales.')


def validate_derived_constant(key, condition, criterion, columns):
    """Una constante derivada debe estar citada, ser inequívoca y coincidir con su significado."""
    derivation = condition.get('derivation')
    if criterion.get('origin') != 'user':
        raise ValueError(
            f'{key}: un criterio origin=documentation toma sus valores de la '
            'documentación (value_source=documentation), no de una derivación.'
        )
    if not derivation or condition['kind'] != 'column':
        raise ValueError(f'{key}: value_source=derived requiere derivation en una condición de columna.')
    column_type = str(columns[condition['column']].get('type', ''))
    if not re.search(NUMERIC_TYPE, column_type, re.I):
        raise ValueError(f'{key}: una constante derivada solo se compara con columnas numéricas.')
    from backend.app.services.literal_quote_service import USER_TEXT, is_literal
    meaning, quote = derivation['meaning'], _plain(derivation['expression_quote'])
    statement = criterion.get('statement', '')
    if not is_literal(derivation['expression_quote'], statement, USER_TEXT):
        raise ValueError(
            f'{key}: expression_quote debe ser un fragmento literal de la statement del criterio.'
        )
    if semantic_meanings(quote) != {meaning} or meaning not in semantic_meanings(statement):
        raise ValueError(
            f'{key}: la cita no expresa de forma inequívoca el significado {meaning}. '
            'No derives constantes de expresiones negadas o ambiguas; declara '
            'answerable=false si la condición no puede representarse.'
        )
    operators = next(ops for name, _, ops in SEMANTIC_CONSTANTS if name == meaning)
    values = condition['values']
    if (condition['operator'] not in operators or len(values) != 1
            or not re.fullmatch(r'[+-]?\d+(?:[.,]\d+)?', values[0])
            or Decimal(values[0].replace(',', '.')) != 0):
        raise ValueError(
            f'{key}: {meaning} solo admite el valor 0 con el operador '
            + '/'.join(operators) + '. No uses otra constante.'
        )


def order_items(order_by):
    """(columna, dirección) de cada elemento; un nombre simple es asc."""
    items = []
    for item in order_by or []:
        if isinstance(item, str):
            items.append((item, 'asc'))
        elif isinstance(item, dict):
            items.append((item.get('column'), item.get('direction') or 'asc'))
        else:
            items.append((item.column, item.direction))
    for name, direction in items:
        if not isinstance(name, str) or direction not in ('asc', 'desc'):
            raise ValueError('Ordenación estructurada inválida.')
    return items


def _unique_span(quote, question):
    """(inicio, fin) del tramo literal único de la cita en la pregunta, o None (no literal, ambigua o repetida)."""
    from backend.app.services.literal_quote_service import USER_TEXT, find_literal
    span = find_literal(quote, question, USER_TEXT) if isinstance(quote, str) and quote.strip() else None
    if not span:
        return None
    starts = [match.start() for match in re.finditer(re.escape(span), question)]
    return (starts[0], starts[0] + len(span)) if len(starts) == 1 else None


def removable_output_columns(failed_query, issues, requested_output, scope, question):
    """Columnas del intento fallido que la única reparación puede retirar sin cambiar la salida pedida.

    Determinista y genérico. Una columna c es retirable solo si se cumplen todas estas condiciones:
    - la revisión de la operación la identifica: un issue tipificado `output_fields`, no refutado, cuyo motivo
      nombra c como identificador exacto;
    - el plan de salida la respalda con exactamente un campo, cuyas columnas son solo esa columna de la entidad;
    - la cita de ese campo es un tramo único de la pregunta, no se solapa con la cita de otro campo y cada uno de
      sus caracteres alfanuméricos cae en tramos de selección (citas únicas de criterios de pertenencia del
      contrato) o en el valor del límite del intento fallido, escrito como número en la pregunta.

    Si la cita también pide el campo (texto fuera de selección o límite), es ambigua o el revisor no nombra la
    columna, se conserva. No usa palabras de la pregunta ni reglas de dominio.
    """
    if not isinstance(failed_query, dict) or not isinstance(scope, dict) or not isinstance(question, str):
        return []
    entity = scope.get('entity')
    fields = [field for field in ((requested_output or {}).get('fields') or []) if isinstance(field, dict)]
    spans = []
    for key, criterion in (scope.get('criteria') or {}).items():
        if key != 'output' and isinstance(criterion, dict) and criterion.get('kind', 'membership') == 'membership':
            position = _unique_span(criterion.get('evidence_quote'), question)
            if position:
                spans.append(position)
    limit = failed_query.get('limit')
    if type(limit) is int:
        found = [(m.start(), m.end()) for m in re.finditer(rf'(?<!\d){limit}(?!\d)', question)]
        if len(found) == 1:
            spans.append(found[0])
    field_spans = [(field, _unique_span(field.get('request_quote'), question)) for field in fields]
    removable = []
    for column in failed_query.get('columns') or []:
        named = any(isinstance(issue, dict) and issue.get('aspect') == 'output_fields'
                    and re.search(rf'(?<!\w){re.escape(column)}(?!\w)', issue.get('reason') or '')
                    for issue in issues or [])
        qualified = f'{entity}.{column}'
        supporting = [(field, span) for field, span in field_spans if qualified in (field.get('columns') or [])]
        if not named or len(supporting) != 1 or supporting[0][0].get('columns') != [qualified]:
            continue
        field, own = supporting[0]
        if own is None or any(span and other is not field and span[0] < own[1] and own[0] < span[1]
                              for other, span in field_spans):
            continue
        covered = [index for index in range(*own) if question[index].isalnum()]
        if covered and all(any(start <= index < end for start, end in spans) for index in covered):
            removable.append(column)
    return removable


def assert_repair_preserves_output(failed_query, repaired_query=None, repaired_sql=None,
                                   check_filters=True, allowed_removals=()):
    """Una reparación puede cambiar de representación, no la salida pedida.

    Conserva los campos, las columnas de ordenación y el límite del intento
    fallido; la dirección puede corregirse. Con SQL libre es una comprobación
    de presencia, no una prueba de equivalencia: la revisión semántica sigue.
    check_filters=False cuando el backend ya rechazó esos bindings como
    representación infiel (regla condicional): sus columnas no son la condición.
    """
    failed_query = failed_query or {}
    # allowed_removals: solo las columnas acreditadas por removable_output_columns.
    columns = [name for name in (failed_query.get('columns') or []) if name not in set(allowed_removals or ())]
    order_columns = [name for name, _ in order_items(failed_query.get('order_by'))]
    limit = failed_query.get('limit')
    if repaired_query is not None:
        kept_columns = set(repaired_query.get('columns') or [])
        kept_order = {name for name, _ in order_items(repaired_query.get('order_by'))}
        problems = (
            [f'campo {name}' for name in columns if name not in kept_columns]
            + [f'orden por {name}' for name in order_columns if name not in kept_order]
            + (['límite'] if limit is not None and repaired_query.get('limit') != limit else [])
        )
    else:
        text = ' '.join(re.sub(r"'(?:[^']|'')*'", "''", (repaired_sql or '').casefold()).split())
        def mentions(name, part):
            return re.search(r'(?<![\w$])"?' + re.escape(name.casefold()) + r'"?(?![\w$])', part)
        select_part = text.split(' from ', 1)[0] if ' from ' in text else text
        order_part = text.rsplit('order by', 1)[1] if 'order by' in text else ''
        final_limit = re.search(r'\blimit\s+(\d+)\s*;?\s*$', text)
        where_part = text.split(' where ', 1)[1] if ' where ' in text else ''
        filter_columns = sorted({
            name
            for binding in failed_query.get('criteria') or []
            for condition in binding.get('conditions') or []
            for name in (
                [condition.get('column')] if condition.get('kind') == 'column'
                else [(condition.get('duration') or {}).get(key)
                      for key in ('start_column', 'end_column', 'status_column')]
            )
            if name
        }) if check_filters else []
        problems = (
            [f'filtro sobre {name}' for name in filter_columns if not mentions(name, where_part)] +
            [f'campo {name}' for name in columns
             if '*' not in select_part and not mentions(name, select_part)]
            + [f'orden por {name}' for name in order_columns if not mentions(name, order_part)]
            + (['límite'] if limit is not None
               and (final_limit is None or int(final_limit.group(1)) != limit) else [])
        )
    if problems:
        raise SQLCompilationError(
            'La reparación cambió la salida solicitada: ' + ', '.join(problems) + '. '
            'Cambiar de representación debe conservar campos, orden y límite.'
        )


def assert_repair_preserves_conditions(failed_query, repaired_query):
    """Una reparación estructurada no puede retirar comparaciones ni sus operandos."""
    def comparisons(query):
        found = {}
        for binding in (query or {}).get('criteria', []):
            found[binding.get('key')] = [
                condition for condition in binding.get('conditions', [])
                if condition.get('operator') not in ('is_null', 'not_null')
            ]
        return found
    before, after = comparisons(failed_query), comparisons(repaired_query)
    for key, conditions in before.items():
        kept = [c for c in after.get(key, []) if c.get('values') or c.get('value_source') in RELATIVE_SOURCES]
        if len(kept) < len(conditions):
            raise SQLCompilationError(
                f'{key}: la reparación eliminó una comparación o su operando. '
                'Quitar un operando indispensable no es una reparación válida; '
                'la condición solicitada debe conservarse.'
            )


def has_documentary_quote(quote, texts):
    # Política DOCUMENT: presentación de la cita (comillas, cadena JSON,
    # escapes de espacio y espacios), nunca paráfrasis, mayúsculas ni cifras
    # truncadas.
    from backend.app.services.literal_quote_service import DOCUMENT, is_literal

    return is_literal(quote, texts, DOCUMENT)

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
def compile_structured_query(query, scope, schema, dependency_context=None, question=None):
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
    relative_bounds = []
    all_values = set()

    for key, criterion in criteria.items():
        snapshot = {k: criterion.get(k) for k in ('statement', 'origin')}
        previous = cached.get(key, {})
        reuse = previous.get('criterion') == snapshot
        binding = previous.get('binding') if reuse else offered.get(key)
        if binding is None:
            raise ValueError(f'Falta la representación estructurada de {key}.')
        # Validar también lo recuperado del estado; nunca confiar en SQL almacenado.
        from backend.app.models.sql_models import SQLTemporalCriterionBinding
        # Admite periodos relativos; solo se compilan si validate_current_day_bound los acredita.
        binding = SQLTemporalCriterionBinding.model_validate(binding).model_dump()
        if key == 'population' and criterion.get('origin') == 'user':
            # population identifica la entidad: su statement puede incluir la
            # descripción autorizada del catálogo, que no restringe. Una
            # condición dentro de population se acredita solo con el texto
            # literal del usuario (evidence_quote), nunca con su statement.
            from backend.app.services.literal_quote_service import USER_TEXT, find_literal, is_literal
            evidence = criterion.get('evidence_quote') or ''
            for condition in binding['conditions']:
                if not condition.get('values'):
                    continue
                quote = condition.get('value_quote') or ''
                if not is_literal(quote, evidence, USER_TEXT):
                    raise ValueError(
                        'population: una condición no está respaldada por el texto literal '
                        'del usuario (value_quote en evidence_quote). La descripción de la '
                        'entidad identifica, no restringe. Escribe en value_quote el '
                        'fragmento literal de evidence_quote que respalda el valor. Si '
                        'ningún fragmento del usuario lo respalda, declara answerable=false. '
                        'Usa solo las keys del contrato vigente; no crees keys nuevas ni '
                        'retires la condición.'
                    )
                # Una cita literal no basta si el usuario la niega: "no están
                # rechazadas" no respalda status = 'REJECTED'.
                span = find_literal(quote, evidence, USER_TEXT)
                position = evidence.find(span) if span else -1
                if condition.get('operator') in ('eq', 'in') and position >= 0 and re.search(
                        NEGATION_BEFORE, evidence[:position].casefold()):
                    raise ValueError(
                        'population: el usuario niega el valor citado; una condición positiva '
                        'invertiría la selección. Conserva la condición en la misma key con '
                        'un operador de exclusión (ne o not_in) y su cita literal. Usa solo '
                        'las keys del contrato vigente.'
                    )
        predicates, literal_numbers, literal_values = [], set(), set()
        for condition in binding['conditions']:
            values = condition['values']
            literal_values.update(values)
            # Procedencia de los valores: literal (cifras de la statement),
            # derived (constante de una expresión inequívoca) o documentation.
            source = condition.get('value_source') or (
                'documentation' if criterion.get('origin') == 'documentation' else 'literal'
            )
            if source != 'derived' and condition.get('derivation') is not None:
                raise ValueError(f'{key}: derivation solo corresponde a value_source=derived.')
            if source == 'documentation' and criterion.get('origin') != 'documentation':
                raise ValueError(
                    f'{key}: un criterio origin=user no toma valores de la documentación; '
                    'usa sus cifras literales o una constante derivada justificada.'
                )
            if source == 'literal' and criterion.get('origin') == 'documentation':
                raise ValueError(
                    f'{key}: los valores de un criterio documental proceden de la '
                    'documentación (value_source=documentation).'
                )
            if source in RELATIVE_SOURCES:
                expression = column(condition['column'] or '')
                validate_current_day_bound(key, condition, criterion, columns, question, bool(reuse), source)
                lower, upper = next(item[3:] for item in RELATIVE_PERIODS if item[0] == source)
                predicates.append(f'{expression} >= {lower} AND {expression} < {upper}' if lower else f'{expression} < {upper}')
                relative_bounds.append({'key': key, 'column': condition['column'], 'period': source, 'lower': lower, 'upper': upper})
                continue
            if condition['kind'] == 'column':
                if condition['duration'] is not None:
                    raise ValueError('Una condición de columna no admite duración.')
                name = condition['column']
                expression = column(name)
                enum_values(name, values)
                validate_temporal_literals(key, name, columns[name].get('type'), values)
                if source == 'derived':
                    validate_derived_constant(key, condition, criterion, columns)
                else:
                    for value in values:
                        literal_numbers.update(numbers(value))
            elif source == 'derived':
                raise ValueError(f'{key}: value_source=derived requiere una condición de columna.')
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
                    if (len(values) > 1 and op in OPERATORS
                            and criterion.get('origin') == 'documentation'):
                        raise ConditionalRuleRequired(
                            'Cantidad de valores incompatible con el operador. '
                            'Una comparación documental con varios objetivos no cabe '
                            'en un binding escalar. Usa structured_query=null y SQL '
                            'completo que conserve las condiciones de aplicación de '
                            'cada valor. No reduzcas la lista a un único valor ni '
                            'añadas filtros para evitar la dependencia. Si no puedes '
                            'acreditar la asociación, declara answerable=false.'
                        )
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
        if question is not None and not reuse:
            required = accredited_temporal_bound(key, criterion, question)
            if required and not any(c.get('value_source') == required['value_source'] for c in binding['conditions']):
                raise ValueError(f'{key}: el periodo acreditado debe representarse con value_source={required["value_source"]}.')
        expected_numbers = numbers(criterion.get("statement"))
        for condition in binding['conditions']:
            if condition.get('value_source') in RELATIVE_SOURCES:  # el 7 de «últimos 7 días» es parte del periodo
                expected_numbers -= numbers(condition.get('value_quote'))

        if (
            criterion.get("origin") == "user"
            and expected_numbers != literal_numbers
        ):
            expected = sorted(str(value) for value in expected_numbers)
            received = sorted(str(value) for value in literal_numbers)

            raise ValueError(
                f"{key}: las cantidades estructuradas no coinciden "
                f"con el criterio vigente. "
                f"Esperadas={expected}; recibidas={received}. "
                "Las cifras literales deben figurar en la statement. Si una "
                "constante la fija una expresión inequívoca de la statement, "
                "declárala con value_source=derived y derivation (meaning y "
                "expression_quote literal). No elimines el valor ni la "
                "condición: quitar un operando indispensable no la repara."
                + (
                    " Derivación acreditada por el backend para esta clave: "
                    + json.dumps(accredited_derivation(criterion.get("statement")),
                                 ensure_ascii=False)
                    + ". Solo se acepta esa constante, con uno de esos operadores."
                    if accredited_derivation(criterion.get("statement")) else ""
                )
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
        # Dos claves pueden compartir la misma condición: repetirla no selecciona nada distinto.
        sql += '\nWHERE ' + '\n  AND '.join(f'({p})' for p in dict.fromkeys(all_predicates))
    if query.operation == 'list' and query.order_by:
        # La dirección es un campo explícito; el nombre se autoriza tal cual,
        # sin interpretar fragmentos SQL dentro de él.
        sql += '\nORDER BY ' + ', '.join(
            column(name) + (' DESC' if direction == 'desc' else '')
            for name, direction in order_items(query.order_by)
        )
    if query.operation == 'list' and limit is not None:
        sql += f'\nLIMIT {limit}'
    sql += ';'
    return {'sql': sql, 'tables': [table['qualified_name']], 'checks': checks, 'relative_bounds': relative_bounds,
            'selection_contract': {'version': 1, 'domain': scope['domain'], 'entity': scope['entity'], 'bindings': copy.deepcopy(bindings)}}

def cached_count_query(sql, scope):
    from backend.app.models.sql_models import SQLStructuredQuery

    if not is_simple_count_query(sql, scope):
        return None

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
    # Alternativas y comparaciones contra expresiones condicionales no son
    # representables como bindings escalares unidos por AND.
    from backend.app.services.sql_semantic_validator_service import _sql_evidence_tokens
    tokens = _sql_evidence_tokens(candidate)
    for index, token in enumerate(tokens):
        if token.casefold() == "or":
            return False
        if token.casefold() == "case" and index:
            prior = index - 1
            while prior >= 0 and tokens[prior] == "(":
                prior -= 1
            if prior >= 0 and tokens[prior] in ("=", ">", "<", "!", ">=", "<=", "<>", "!="):
                return False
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
