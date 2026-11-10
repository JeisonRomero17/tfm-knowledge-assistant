"""Evaluador de E6 por nombre de columna: nunca toma el recuento por posición ni por ser el primer entero (sin red ni LLM).

La salida de E6 debe tener exactamente una columna de recuento y una de etiqueta, reconocidas por su nombre; un identificador no es ninguna de las dos.
Si falta o es ambigua, se informa con un error explícito. Las herramientas de contraste históricas no se modifican: son la evidencia de las ejecuciones
pasadas. Reciben el SQL envuelto en una proyección con esas dos columnas, de modo que solo pueden leer la columna identificada por su nombre.
"""
import copy
import re

IDENTIFIER_NAME = re.compile(r'(?:^|_)(?:id|uuid|pk|codigo|code)(?:_|$)', re.IGNORECASE)
COUNT_NAME = re.compile(r'caso|recuento|total|cantidad|count|incumpl', re.IGNORECASE)
LABEL_NAME = re.compile(r'agent|nombre|asignad|etiqueta', re.IGNORECASE)
NORMALIZED_LABEL, NORMALIZED_COUNT = 'etiqueta', 'recuento'


class E6ColumnError(ValueError):
    """La salida no permite identificar por su nombre la columna de recuento o la de etiqueta."""


def _unique(names, role):
    if not names:
        raise E6ColumnError(f'Falta la columna de {role}.')
    if len(names) > 1:
        raise E6ColumnError(f'Columna de {role} ambigua: {sorted(names)}.')
    return names[0]


def resolve_columns(names):
    """(etiqueta, recuento) por nombre. Un identificador nunca cuenta, aunque su nombre contenga una palabra reconocida."""
    candidates = [name for name in names if not IDENTIFIER_NAME.search(name)]
    counts = [name for name in candidates if COUNT_NAME.search(name)]
    labels = [name for name in candidates if LABEL_NAME.search(name) and name not in counts]
    return _unique(labels, 'etiqueta'), _unique(counts, 'recuento')


def by_label(rows):
    """{etiqueta: recuento} por nombre de columna. Exige un recuento entero en cada fila."""
    if not rows:
        return {}
    label, count = resolve_columns(list(rows[0]))
    result = {}
    for row in rows:
        value = row[count]
        if not isinstance(value, int) or isinstance(value, bool):
            raise E6ColumnError(f'El recuento «{count}» no es entero: {value!r}.')
        if row[label] in result:
            raise E6ColumnError(f'Etiqueta repetida en el resultado: {row[label]!r}.')
        result[row[label]] = value
    return result


def _identifier(name):
    return '"' + name.replace('"', '""') + '"'


def normalized_sql(sql, label, count):
    return (f'SELECT {_identifier(label)} AS {NORMALIZED_LABEL}, {_identifier(count)} AS {NORMALIZED_COUNT}\n'
            f'FROM (\n{sql.strip().rstrip(";")}\n) AS resultado_e6')


def evaluate_e3a_by_name(evaluate_e3a, result, out):
    """evaluate_e3a sobre la proyección normalizada. Sin columnas identificables, no hay contraste y el error queda escrito."""
    from_step = next((step for step in ((result.get('response') or {}).get('steps') or {}).values() if step.get('tool') == 'sql_query'), None)
    data = (from_step or {}).get('result') or {}
    copied = copy.deepcopy(result)
    target = next((step for step in ((copied.get('response') or {}).get('steps') or {}).values() if step.get('tool') == 'sql_query'), None)
    try:
        rows = data.get('rows') or []
        if not rows:
            raise E6ColumnError('El resultado no tiene filas: no se pueden identificar sus columnas.')
        label, count = resolve_columns(list(rows[0]))
    except E6ColumnError as exc:
        (out / 'error_columnas.txt').write_text(str(exc), encoding='utf-8')
        if target is not None and isinstance(target.get('result'), dict):
            target['result']['generated_sql'] = None
        checks, contrast, returned = evaluate_e3a({**copied, 'rules_extracted_pages': copied.get('rules_extracted_pages', [])}, out)
        checks['columnas_identificadas_por_nombre'] = False
        return checks, contrast, returned
    (out / 'sql_original.sql').write_text(data['generated_sql'], encoding='utf-8')
    target['result']['generated_sql'] = normalized_sql(data['generated_sql'], label, count)
    checks, contrast, returned = evaluate_e3a(copied, out)
    checks['columnas_identificadas_por_nombre'] = True
    return checks, contrast, returned
