"""Lecturas por nombre de columna de E3b y asociación agente-recuento en la respuesta de E6. Sin red, LLM ni base.

Corrige las dos lecturas posicionales que quedaban en los evaluadores (RESULTADO.md, «Limitaciones»):
- E3b, `resultado_igual_referencia`: tomaba el primer texto y el primer entero de cada fila. Ahora el estado y el recuento se
  identifican por el nombre de la columna; un identificador nunca es el recuento.
- E6, `respuesta_contiene_cada_fila`: bastaba con que la respuesta contuviera algún entero de cada fila. Ahora cada agente debe ir
  con su recuento, leído por nombre, en la misma cláusula de la respuesta. El emparejamiento es el de E3b
  (`validar_e3b_r7.state_total_pairs_match`), que se recibe como parámetro.
Las preguntas, las referencias y las herramientas históricas no cambian.
"""
import importlib.util
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('evaluador_e6_por_nombre', HERE / 'evaluador_e6.py')
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)

ColumnError = ev.E6ColumnError
E3B_LABEL_NAME = re.compile(r'estado|status', re.IGNORECASE)
CHECK = 'columnas_identificadas_por_nombre'


def resolve_e3b_columns(names):
    """(estado, recuento) por nombre. Un identificador nunca cuenta."""
    candidates = [name for name in names if not ev.IDENTIFIER_NAME.search(name)]
    counts = [name for name in candidates if ev.COUNT_NAME.search(name)]
    labels = [name for name in candidates if E3B_LABEL_NAME.search(name) and name not in counts]
    return ev._unique(labels, 'estado'), ev._unique(counts, 'recuento')


def e3b_rows_by_name(rows):
    """[[estado, recuento], ...] ordenado, leído por nombre. Exige filas y un recuento entero en cada una."""
    if not rows:
        raise ColumnError('El resultado no tiene filas: no se pueden identificar sus columnas.')
    label, count = resolve_e3b_columns(list(rows[0]))
    pairs = []
    for row in rows:
        value = row[count]
        if not isinstance(value, int) or isinstance(value, bool):
            raise ColumnError(f'El recuento «{count}» no es entero: {value!r}.')
        pairs.append([str(row[label]), value])
    return sorted(pairs)


def evaluate_e3b_by_name(evaluate_e3b, result, reference_rows, guard):
    """evaluate_e3b con `resultado_igual_referencia` recalculado por nombre de columna y el criterio de columnas añadido."""
    checks, data = evaluate_e3b(result, reference_rows, guard)
    try:
        executed = e3b_rows_by_name(data.get('rows') or [])
    except ColumnError:
        checks[CHECK] = False
        checks['resultado_igual_referencia'] = False
        return checks, data
    checks[CHECK] = True
    checks['resultado_igual_referencia'] = executed == sorted([str(state), total] for state, total in reference_rows)
    return checks, data


def sql_rows(response):
    step = next((step for step in ((response or {}).get('steps') or {}).values() if step.get('tool') == 'sql_query'), None)
    return ((step or {}).get('result') or {}).get('rows') or []


def answer_associates_rows(response, pairs_match):
    """Cada agente de las filas publicadas aparece con su recuento, leído por nombre, en la misma cláusula de la respuesta."""
    try:
        pairs = list(ev.by_label(sql_rows(response)).items())
    except ColumnError:
        return False
    if not pairs or any(not isinstance(label, str) or not label.strip() for label, _ in pairs):
        return False
    return bool(pairs_match((response or {}).get('answer') or '', pairs))


def evaluate_e3a_with_association(evaluate_e3a, pairs_match, result, out):
    """evaluate_e3a por nombre de columna, con `respuesta_contiene_cada_fila` como asociación agente-recuento. La clave existe siempre."""
    checks, contrast, data = ev.evaluate_e3a_by_name(evaluate_e3a, result, out)
    checks['respuesta_contiene_cada_fila'] = answer_associates_rows(result.get('response'), pairs_match)
    return checks, contrast, data
