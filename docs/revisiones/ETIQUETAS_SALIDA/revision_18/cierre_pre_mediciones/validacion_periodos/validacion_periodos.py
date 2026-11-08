"""Validación real de los periodos relativos de referencia_r11 por POST /api/query (NO EJECUTADA sin autorización expresa). Casos: PREPARACION.md.

Reutiliza sin cambios la infraestructura de revalidacion_r8 (servidor registrado, registrador, contabilidad, congelación) y añade los criterios de estos casos.
Un recuento de 0 no basta: se comprueban el SQL generado, los límites realmente aplicados y su presentación.

Uso, desde prototype/ (el lanzador carga .env sin mostrarlo), con PostgreSQL activo:
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> congelar
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('revalidacion_base', HERE.parent / 'revalidacion_r8' / 'revalidacion_r8.py')
rv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rv)
vh, e3, e4 = rv.vh, rv.e3, rv.e4
from backend.app.services.structured_sql_service import RELATIVE_PERIODS  # noqa: E402

D_UTC = "(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date"
WEEK_UTC = f"date_trunc('week', ({D_UTC})::timestamp)::date"
HIGH = ('"priority" = \'HIGH\'', '"priority" IN (\'HIGH\')')
OPEN = ('"status" = \'OPEN\'', '"status" IN (\'OPEN\')')
NOTICE = 'public.invoices.created_at'
LABELS = {'before_current_day': 'antes de hoy', 'current_day': 'hoy', 'previous_day': 'ayer', 'current_week': 'esta semana', 'last_seven_days': 'últimos siete días'}


def _case(id_, question, domain, entity, period, expected, sql, filters=(), after=None, notice=False, operation='count', columns=(), limit=None, reply=None):
    return {'id': id_, 'kind': 'periodo', 'question': question, 'domain': domain, 'entity': entity, 'period': period, 'column': 'created_at' if period else None,
            'expected': expected, 'reference_sql': sql, 'filters': [list(item) for item in filters], 'after': after, 'notice': notice, 'operation': operation,
            'columns': list(columns), 'limit': limit, 'fixed_reply': reply, **({'requires_passed': after} if after else {})}


C = 'support.cases c'
A = 'public.invoices i'
CASES = [
    _case('P1', '¿Cuántos casos de Cobalto se crearon hoy?', 'cobalto', 'support.cases', 'current_day', 'count',
          f'SELECT count(*) FROM {C} WHERE c.created_at >= {D_UTC} AND c.created_at < {D_UTC} + 1'),
    _case('P2', '¿Cuántas facturas de Atlas se crearon ayer?', 'atlas', 'public.invoices', 'previous_day', 'count',
          f'SELECT count(*) FROM {A} WHERE i.created_at >= {D_UTC} - 1 AND i.created_at < {D_UTC}', notice=True),
    _case('P3', '¿Cuántos casos de Cobalto se crearon esta semana?', 'cobalto', 'support.cases', 'current_week', 'count',
          f'SELECT count(*) FROM {C} WHERE c.created_at >= {WEEK_UTC} AND c.created_at < {WEEK_UTC} + 7'),
    _case('P3b', '¿Y de prioridad HIGH?', 'cobalto', 'support.cases', 'current_week', 'count',
          f"SELECT count(*) FROM {C} WHERE c.priority = 'HIGH' AND c.created_at >= {WEEK_UTC} AND c.created_at < {WEEK_UTC} + 7", filters=[HIGH], after='P3',
          reply='Contar los casos creados esta semana con prioridad HIGH'),
    _case('P4', '¿Cuántas facturas de Atlas se crearon en los últimos siete días?', 'atlas', 'public.invoices', 'last_seven_days', 'count',
          f'SELECT count(*) FROM {A} WHERE i.created_at >= {D_UTC} - 6 AND i.created_at < {D_UTC} + 1', notice=True),
    _case('P5', '¿Cuántos casos de Cobalto se crearon antes de hoy?', 'cobalto', 'support.cases', 'before_current_day', 'count',
          f'SELECT count(*) FROM {C} WHERE c.created_at < {D_UTC}'),
    _case('P6', '¿Y de prioridad HIGH?', 'cobalto', 'support.cases', 'before_current_day', 'count',
          f"SELECT count(*) FROM {C} WHERE c.priority = 'HIGH' AND c.created_at < {D_UTC}", filters=[HIGH], after='P5',
          reply='Contar los casos creados antes de hoy con prioridad HIGH'),
    _case('P7', 'Muéstrame 3 facturas de Atlas creadas antes de hoy, con su número y su estado.', 'atlas', 'public.invoices', 'before_current_day', 'listing',
          f'SELECT invoice_number, status FROM {A} WHERE i.created_at < {D_UTC}', notice=True, operation='list', columns=('invoice_number', 'status'), limit=3),
    _case('P8', '¿Cuántos casos de Cobalto están abiertos hoy?', 'cobalto', 'support.cases', None, 'count',
          f"SELECT count(*) FROM {C} WHERE c.status = 'OPEN'", filters=[OPEN]),
]
# El primer caso que no pase detiene los siguientes, también dentro de la fase.
for _previous, _case_item in zip(CASES, CASES[1:]):
    _case_item['requires_passed'] = _previous['id']
PERIOD_CRITERIA = ['sin_error', 'estado_success', 'sin_paso_fallido', 'herramienta_y_dominio_esperados', 'sin_llamadas_documentales', 'resultado_igual_referencia',
                   'respuesta_contiene_el_valor', 'sql_forma_exacta', 'filtros_conservados', 'periodo_tipado_en_la_seleccion', 'limites_aplicados_correctos', 'dia_utc_comprobado',
                   'limites_visibles_en_la_respuesta', 'aviso_de_columna_coherente', 'no_presenta_como_utc', 'respuesta_http_publicada']
FOLLOW_CRITERIA = PERIOD_CRITERIA + ['historial_persistido', 'limites_de_una_nueva_transaccion']
CONTROL_CRITERIA = ['sin_error', 'estado_success', 'sin_paso_fallido', 'herramienta_y_dominio_esperados', 'sin_llamadas_documentales', 'resultado_igual_referencia',
                    'respuesta_contiene_el_valor', 'sql_forma_exacta', 'filtros_conservados', 'sin_filtro_temporal', 'respuesta_http_publicada']

rv.FROZEN = HERE / 'congelado' / 'indice.json'
rv.GLOBAL_LIMITS = {'budget_usd': 2.50, 'max_attempts': 110, 'max_requests': 11}
rv.PHASES = [{'id': 'F_periodos', 'budget_usd': 2.50, 'max_attempts': 110, 'turns': CASES}]
rv.CRITERIA = {'periodo': PERIOD_CRITERIA, 'seguimiento': FOLLOW_CRITERIA, 'control': CONTROL_CRITERIA, 'comunes': rv.COMMON_CRITERIA}
_base_files = rv.harness_files
CHECKS = [rv.DAY_CHECK, rv.CIERRE / 'zona' / 'comprobar_antes_de_hoy.py', rv.CIERRE / 'zona' / 'comprobar_periodos.py']
rv.harness_files = lambda: [Path(__file__), Path(_spec.origin), *CHECKS[1:], *[p for p in _base_files() if p.resolve() != Path(_spec.origin).resolve()]]
_base_plan = rv.plan
rv.plan = lambda: {**_base_plan(), 'reference_sql': {case['id']: case['reference_sql'] for case in CASES}}


def references_now():
    rows = e4._read_only([(case['reference_sql'], None) for case in CASES] + [
        ('SELECT md5(string_agg(c::text, chr(10) ORDER BY c.case_id)) FROM support.cases c', None),
        ('SELECT md5(string_agg(i::text, chr(10) ORDER BY i.invoice_id)) FROM public.invoices i', None)])
    references = {}
    for case, found in zip(CASES, rows):
        references[case['id']] = sorted([str(a), str(b)] for a, b in found) if case['expected'] == 'listing' else int(found[0][0])
    references.update({'md5_support_cases': rows[-2][0][0], 'md5_public_invoices': rows[-1][0][0]})
    return references


rv.references_now = references_now


def temporal_checks(out):
    results = []
    for script in CHECKS:
        done = subprocess.run([sys.executable, '-X', 'utf8', str(script)], capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=e3.ROOT,
                              env={**os.environ, 'PYTHONUTF8': '1'})
        (out / f'{Path(script).stem}.txt').write_text(done.stdout + done.stderr, encoding='utf-8')
        results.append(done.returncode == 0)
    return all(results)


rv.default_temporal_check = temporal_checks


def expected_interval(period, day):
    monday = day - dt.timedelta(days=day.weekday())
    return {'before_current_day': (None, day), 'current_day': (day, day + dt.timedelta(days=1)), 'previous_day': (day - dt.timedelta(days=1), day),
            'current_week': (monday, monday + dt.timedelta(days=7)), 'last_seven_days': (day - dt.timedelta(days=6), day + dt.timedelta(days=1))}[period]


def expected_conjunct(period, column):
    lower, upper = next(item[3:] for item in RELATIVE_PERIODS if item[0] == period)
    name = f'"{column}"'
    return f'{name} >= {lower} AND {name} < {upper}' if lower else f'{name} < {upper}'


def sql_shape(sql):
    match = re.fullmatch(r'SELECT (?P<projection>.+?)\nFROM (?P<table>\S+)(?:\nWHERE (?P<where>.+?))?(?:\nORDER BY (?P<order>.+?))?(?:\nLIMIT (?P<limit>\d+))?;?', (sql or '').strip(), re.S)
    if match is None:
        return None
    conjuncts = [part.strip()[1:-1] for part in (match['where'] or '').split('\n  AND ')] if match['where'] else []
    return {'projection': match['projection'], 'table': match['table'], 'conjuncts': conjuncts, 'limit': int(match['limit']) if match['limit'] else None}


def shape_matches(case, shape):
    if shape is None or shape['table'] != case['entity']:
        return False
    if case['operation'] == 'count':
        if shape['projection'] != 'COUNT(*) AS count' or shape['limit'] is not None:
            return False
    elif ({item.strip().strip('"') for item in shape['projection'].split(',')} != set(case['columns'])) or shape['limit'] != case['limit']:
        return False
    expected = len(case['filters']) + (1 if case['period'] else 0)
    if len(shape['conjuncts']) != expected:
        return False
    remaining = list(shape['conjuncts'])
    if case['period']:
        conjunct = expected_conjunct(case['period'], case['column'])
        if conjunct not in remaining:
            return False
        remaining.remove(conjunct)
    return all(any(option in remaining for option in options) for options in case['filters'])


def bound_line(case, start, end):
    name, label = LABELS[case['period']], case['column']
    finish = f'{end.isoformat()} 00:00 UTC (excluido)'
    return f'{label}, {name}: anterior a {finish}' if start is None else f'{label}, {name}: desde {start.isoformat()} 00:00 UTC (incluido) hasta {finish}'


def value_is_stated(reference, answer):
    body = (answer or '').split('**Criterios aplicados**')[0]
    if reference == 0:
        return bool(re.search(r'(?<![\d:-])0(?![\d:-])|\b(?:ningun[oa]?|ningún|no hay|no se|cero)\b', body, re.IGNORECASE))
    return bool(re.search(rf'(?<![\d-]){reference}(?![\d-])', body))


def evaluate_case(case, exchange, reference, previous_instant=None):
    result, response = exchange['result'], exchange['internal'] or {}
    steps, data = e3.sql_result(response)
    answer = response.get('answer') or ''
    temporal = data.get('temporal_reference') or {}
    sql = data.get('generated_sql') or ''
    shape = sql_shape(sql)
    rows = data.get('rows') or []
    checks = {'sin_error': result['error'] is None, 'estado_success': response.get('status') == 'success',
              'sin_paso_fallido': bool(steps) and all(s.get('status') == 'success' for s in steps.values()),
              'herramienta_y_dominio_esperados': bool(steps) and all(s.get('tool') == 'sql_query' and s.get('domain') == case['domain'] for s in steps.values()),
              'sin_llamadas_documentales': not any(r.get('format') in e3.DOCUMENTARY_FORMATS for r in exchange['calls'].records),
              'sql_forma_exacta': shape_matches(case, shape),
              'filtros_conservados': bool(shape) and all(any(option in shape['conjuncts'] for option in options) for options in case['filters']),
              'respuesta_http_publicada': vh.published(exchange['status'], exchange['body'], exchange['internal'])}
    if case['expected'] == 'listing':
        pairs = [[str(r.get('invoice_number')), str(r.get('status'))] for r in rows]
        checks['resultado_igual_referencia'] = len(pairs) == case['limit'] and all(pair in reference for pair in pairs)
        checks['respuesta_contiene_el_valor'] = bool(pairs) and all(a in answer and b in answer for a, b in pairs)
    else:
        values = [v for row in rows for v in row.values() if isinstance(v, int) and not isinstance(v, bool)]
        checks['resultado_igual_referencia'] = len(rows) == 1 and values == [reference]
        checks['respuesta_contiene_el_valor'] = value_is_stated(reference, answer)
    if case['period'] is None:
        checks['sin_filtro_temporal'] = not re.search(r'CURRENT_DATE|CURRENT_TIMESTAMP|now\(\)|created_at|updated_at|closed_at', sql, re.IGNORECASE) and not temporal.get('relative_bounds')
        return checks
    bounds = temporal.get('relative_bounds') or []
    instant = temporal.get('instant_utc') or ''
    day = dt.date.fromisoformat(instant[:10]) if len(instant) >= 10 else None
    start, end = expected_interval(case['period'], day) if day else (None, None)
    bound = bounds[0] if len(bounds) == 1 else {}
    checks['periodo_tipado_en_la_seleccion'] = any(
        condition.get('value_source') == case['period'] and condition.get('column') == case['column']
        for value in (data.get('selection_contract') or {}).get('bindings', {}).values() for condition in value.get('binding', {}).get('conditions', []))
    checks['limites_aplicados_correctos'] = bool(day) and len(bounds) == 1 and bound.get('period') == case['period'] and bound.get('column') == case['column'] \
        and bound.get('to') == end.isoformat() and bound.get('from') == (start.isoformat() if start else None)
    checks['dia_utc_comprobado'] = temporal.get('day_basis') == 'utc_transaction_day' and temporal.get('day_verified') is True
    checks['limites_visibles_en_la_respuesta'] = bool(day) and bound_line(case, start, end) in answer
    undocumented = temporal.get('columns_without_documented_zone') or []
    checks['aviso_de_columna_coherente'] = (undocumented == [NOTICE] and 'Sin zona documentada' in answer and NOTICE in answer) if case['notice'] else undocumented == []
    checks['no_presenta_como_utc'] = 'están en UTC' not in answer
    if case['after']:
        checks['limites_de_una_nueva_transaccion'] = bool(previous_instant) and instant > previous_instant
    return checks


def clarification_checks(case, body):
    clarification = (body or {}).get('clarification') or {}
    options = [str(option.get('label') or '') for option in clarification.get('options') or []]
    text = ' '.join([str(clarification.get('message') or ''), *options]).lower()
    return {'aclaracion_con_identificador': bool(clarification.get('id')),
            'aclaracion_pertinente': bool(options) and any(word in text for word in ('high', 'prioridad', 'filtro', LABELS[case['period']]))}


def run_turn(phase, turn, conversations, references, turns, out, dependencies):
    server_log = phase.server.log_text
    conversation = conversations.get(turn['after']) if turn['after'] else None
    before = phase.state(conversation)
    payload = {'question': turn['question'], **({'conversation_id': conversation} if conversation else {})}
    exchange = phase.exchange(payload, out / turn['id'])
    route = 'directa'
    if turn['after'] and isinstance(exchange['body'], dict) and exchange['body'].get('status') == 'clarification_required':
        checks = {**clarification_checks(turn, exchange['body']), **rv.common_checks(exchange, server_log(), include_binding=False), 'historial_persistido': before['conversation_turns'] >= 1}
        turns[f"{turn['id']}_aclaracion"] = rv.summarize(exchange, checks, route='aclaracion', clarification=exchange['body'].get('clarification'))
        if not all(checks.values()):
            return
        reply = {'question': turn['fixed_reply'], 'conversation_id': conversation, 'clarification_id': exchange['body']['clarification']['id']}
        exchange = phase.exchange(reply, out / f"{turn['id']}_respuesta_fijada")
        route = 'aclaracion'
    conversations[turn['id']] = exchange['conversation']
    previous = turns.get(turn['after'], {}).get('instant_utc') if turn['after'] else None
    checks = evaluate_case(turn, exchange, references[turn['id']], previous)
    checks.update(rv.common_checks(exchange, server_log()))
    if turn['after']:
        checks['historial_persistido'] = before['conversation_turns'] >= 1
    _, data = e3.sql_result(exchange['internal'])
    turns[turn['id']] = rv.summarize(exchange, checks, route=route, instant_utc=(data.get('temporal_reference') or {}).get('instant_utc'), generated_sql=data.get('generated_sql'),
                                     relative_bounds=(data.get('temporal_reference') or {}).get('relative_bounds'),
                                     limite='Con estos datos un recuento de 0 no distingue un día de diferencia: la frontera la acredita zona/comprobar_periodos.py.' if turn['period'] else None)


rv.run_turn = run_turn

if __name__ == '__main__':
    if sys.argv[1:] == ['congelar']:
        rv.congelar()
    elif len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        rv.ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: validacion_periodos.py congelar | ejecutar --autorizado <dir_salida>. Sin autorización no se arranca ni se llama a nada.')
