"""Revalidación de referencia_r8 por POST /api/query (NO EJECUTADA sin autorización expresa). Plan: PREPARACION.md.

Reutiliza sin cambios el servidor registrado y el registrador de validacion_http: cada fase es un servidor nuevo cuyo presupuesto es
mín(tope de la fase, tope global − gasto registrado). El registrador cuenta cada intento HTTP a OpenAI, reintentos del SDK incluidos.

Uso, desde prototype/ (el lanzador carga .env sin mostrarlo), con PostgreSQL activo:
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> congelar
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
CIERRE = HERE.parent
R18 = CIERRE.parent
INTEGRACION = R18 / 'integracion'
VALIDACION = INTEGRACION / 'validacion_http'
FROZEN = HERE / 'congelado' / 'indice.json'
DAY_CHECK = CIERRE / 'zona' / 'comprobar_dia_utc.py'
R7_SQL = INTEGRACION / 'latencia_e6' / 'medicion_r7' / 'salida' / 'E6_r1' / 'sql_ejecutado.sql'


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


vh = _load('validar_http', VALIDACION / 'validar_http.py')
ve = _load('validar_e3b_r7', INTEGRACION / 'validacion_e3b' / 'validar_e3b_r7.py')
e3, e4 = vh.e3, vh.e4

GLOBAL_LIMITS = {'budget_usd': 5.00, 'max_attempts': 135, 'max_requests': 9}
# Un intento de Sol reserva hasta ≈ 1,54 USD: con menos margen la fase no podría terminar y no se empieza.
MIN_PHASE_BUDGET = 1.60
FIXED_CLARIFICATION_REPLY = 'Contar solo las facturas de Atlas que no estén rechazadas'
T1 = {'question': '¿Cuántos casos de Cobalto se crearon antes de hoy?', 'domain': 'cobalto',
      'sql': "SELECT count(*) FROM support.cases c WHERE c.created_at < (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date"}
T2 = {'question': '¿Cuántas facturas de Atlas se crearon antes de hoy?', 'domain': 'atlas',
      'sql': "SELECT count(*) FROM public.invoices i WHERE i.created_at < (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date"}
TEMPORAL_LIMIT = ('Los datos son de septiembre de 2026: este recuento sería el mismo con un día de diferencia. No demuestra la frontera entre días; '
                  'esa la comprueban zona/comprobar_dia_utc.py y DiaActualTests.')
C5A, C5B = 'C5a_seguimiento_listado', 'C5b_seguimiento_total'
E6_RUNS = ['E6_r1', 'E6_r2', 'E6_r3']
PHASES = [
    {'id': 'F1_e3b', 'budget_usd': 2.00, 'max_attempts': 15, 'turns': [
        {'id': 'E3b', 'kind': 'e3b', 'question': ve.QUESTION}]},
    {'id': 'F2_c5', 'budget_usd': 3.00, 'max_attempts': 30, 'turns': [
        {'id': 'C5a', 'kind': 'e4', 'case': C5A, 'question': vh.CASES[C5A]['question']},
        {'id': 'C5b', 'kind': 'c5b', 'case': C5B, 'after': 'C5a', 'question': vh.CASES[C5B]['question']}]},
    {'id': 'F3_temporal', 'budget_usd': 2.50, 'max_attempts': 30, 'turns': [
        {'id': 'T1', 'kind': 'temporal', 'question': T1['question'], 'domain': T1['domain']},
        {'id': 'T2', 'kind': 'temporal', 'question': T2['question'], 'domain': T2['domain'], 'requires_passed': 'T1'}]},
    {'id': 'F4_e6', 'budget_usd': 3.50, 'max_attempts': 60, 'turns': [
        {'id': run, 'kind': 'e6', 'question': e3.QUESTION_E6, **({'requires_passed': E6_RUNS[i - 1]} if i else {})}
        for i, run in enumerate(E6_RUNS)]},
]
COMMON_CRITERIA = ['perfil_modelos_validated', 'sin_missing_not_excluded', 'reglas_sin_cambios', 'sin_contradiccion_publicada']
CRITERIA = {
    'e3b': COMMON_CRITERIA + ['sin_error', 'estado_success', 'sin_paso_fallido', 'sin_llamadas_documentales', 'resultado_igual_referencia',
                              'respuesta_empareja_estado_total', 'respuesta_http_publicada'],
    'e4': COMMON_CRITERIA + ['criterios_de_comprobar_e4', 'respuesta_http_publicada'],
    'c5b_directa': COMMON_CRITERIA + ['criterios_de_comprobar_e4', 'historial_persistido_del_turno_anterior', 'respuesta_http_publicada'],
    'c5b_aclaracion': COMMON_CRITERIA[:3] + ['http_200', 'aclaracion_con_identificador', 'aclaracion_pertinente', 'sin_sql_en_la_aclaracion',
                                             'historial_persistido_del_turno_anterior'],
    'c5b_respuesta_fijada': COMMON_CRITERIA + ['criterios_de_comprobar_e4', 'historial_persistido_con_la_aclaracion', 'conserva_el_filtro',
                                               'respuesta_http_publicada'],
    'temporal': COMMON_CRITERIA + ['sin_error', 'estado_success', 'sin_paso_fallido', 'herramienta_y_dominio_esperados', 'sin_llamadas_documentales',
                                   'resultado_igual_referencia', 'respuesta_contiene_el_valor', 'dia_utc_de_la_transaccion', 'dia_comprobado',
                                   'dia_visible_en_la_respuesta', 'aviso_de_columnas_coherente', 'no_presenta_como_utc', 'respuesta_http_publicada'],
    'e6': COMMON_CRITERIA + ['sin_error', 'estado_success', 'sin_paso_fallido', 'sin_error_parcial', 'sql_ejecutado', 'comprobacion_documental_aceptada',
                             'sin_escritura_en_la_base', 'datos_actuales_igual_referencia', 'respuesta_contiene_cada_fila',
                             'contrato_utc_matriz_30_30', 'contrato_utc_complementos_7_7', 'contrato_utc_identidad', 'contrato_utc_contraejemplos_e2',
                             'ejecutor_utc_igual_referencia', 'ejecutor_lima_igual_utc', 'referencia_temporal_presente', 'instante_visible_en_la_respuesta',
                             'respuesta_http_publicada'],
}


# ---------------------------------------------------------------- congelación (solo lectura, sin LLM)

def plan():
    return {'global': GLOBAL_LIMITS, 'min_phase_budget': MIN_PHASE_BUDGET, 'phases': PHASES, 'fixed_clarification_reply': FIXED_CLARIFICATION_REPLY,
            'criteria': CRITERIA, 'expected_rules': vh.EXPECTED_RULES, 'reference_sql': {'T1': T1['sql'], 'T2': T2['sql']}}


def harness_files():
    return [Path(__file__), DAY_CHECK, VALIDACION / 'validar_http.py', VALIDACION / 'registrador.py', VALIDACION / 'servidor_registrado.py',
            VALIDACION / 'codigo.py', R18 / 'e3' / 'comprobar_e3.py', R18 / 'e4' / 'comprobar_e4.py', INTEGRACION / 'validacion_e3b' / 'validar_e3b_r7.py',
            *e3.TOOLS.values()]


def harness_sha256():
    return {p.resolve().relative_to(e3.ROOT).as_posix(): vh.codigo.lf_sha256(p) for p in harness_files()}


def e6_reference_by_label():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        code, report = e3.tool(e3.TOOLS['matriz'], R7_SQL, Path(folder) / 'r.json')
    if code != 0 or not report:
        raise SystemExit('No se pudo leer la referencia independiente de E6.')
    return report['current_data']['reference_by_label']


def references_now():
    rows = e4._read_only([(T1['sql'], None), (T2['sql'], None),
                          ('SELECT md5(string_agg(c::text, chr(10) ORDER BY c.case_id)) FROM support.cases c', None),
                          ('SELECT md5(string_agg(i::text, chr(10) ORDER BY i.invoice_id)) FROM public.invoices i', None)])
    return {'E3b': sorted(e3.reference_plain()), 'atlas': vh.atlas_references(), 'T1': int(rows[0][0][0]), 'T2': int(rows[1][0][0]),
            'md5_support_cases': rows[2][0][0], 'md5_public_invoices': rows[3][0][0], 'E6_reference_by_label': e6_reference_by_label()}


def congelar(references=None):
    if FROZEN.exists():
        raise SystemExit(f'{FROZEN} ya existe: la congelación no se sobrescribe.')
    index = {'plan': plan(), 'code_sha256': vh.codigo.backend_digest(), 'harness_sha256': harness_sha256(), 'references': (references or references_now)()}
    FROZEN.parent.mkdir(parents=True, exist_ok=True)
    FROZEN.write_text(json.dumps(index, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    print('congelado', FROZEN)
    return index


def frozen_problems(frozen, references):
    problems = []
    live_plan = json.loads(json.dumps(plan(), ensure_ascii=False))
    if frozen.get('plan') != live_plan:
        problems.append('el plan no coincide con el congelado')
    if frozen.get('code_sha256') != vh.codigo.backend_digest():
        problems.append('el backend no coincide con el congelado')
    if frozen.get('harness_sha256') != harness_sha256():
        problems.append('los ficheros del arnés no coinciden con los congelados')
    if frozen.get('references') != references:
        problems.append('las referencias o los datos cambiaron desde la congelación')
    return problems


# ---------------------------------------------------------------- contraste de E6 bajo el contrato del ejecutor

def run_through_executor(sql, zone):
    """Filas del SQL por el ejecutor real con la conexión iniciada en `zone`."""
    from backend.app.services.sql_executor import execute_read_only_sql
    previous = os.environ.get('PGTZ')
    os.environ['PGTZ'] = zone
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return execute_read_only_sql(sql=sql.strip().rstrip(';'), domain='cobalto')['rows']
    finally:
        os.environ.pop('PGTZ') if previous is None else os.environ.__setitem__('PGTZ', previous)


def e2_under_contract(sql):
    """Los 15 contraejemplos de E2 con la sesión en UTC, la del ejecutor (solo lectura)."""
    from backend.app.repositories.vector_repository import get_connection
    module = _load('contraejemplos_e2', e3.E2_EXAMPLES)
    ref = module.load_reference()
    examples = json.loads((R18 / 'e2' / 'criterios_e2.json').read_text(encoding='utf-8'))['contraejemplos']
    connection = get_connection()
    connection.read_only = True
    out = {}
    try:
        with connection.cursor() as cursor:
            for key, ex in examples.items():
                outcome, _ = module.reference_outcome(cursor, ref, ex['status'], ex['created_at'], ex['closed_at'])
                value, _ = module.counted(cursor, ref, sql.strip().rstrip(';'), 'UTC', ex['status'], ex['created_at'], ex['closed_at'], ex.get('updated_at'))
                out[key] = {'reference': outcome, 'counted': value, 'agrees': value is not None and value == (outcome == 'breached')}
        connection.rollback()
    finally:
        connection.close()
    return out


def by_label(rows):
    if not rows:
        return {}
    columns = list(rows[0])
    count = next((c for c in columns if isinstance(rows[0].get(c), int)), None)
    label = next((c for c in columns if c != count), None)
    return {row[label]: row[count] for row in rows}


def evaluate_e6(result, out, reference, dependencies):
    checks, contrast, data = dependencies['evaluate_e3a']({**result, 'rules_extracted_pages': []}, out)
    checks.pop('reglas_extraidas_automaticamente', None)
    matrix = (contrast.get('matriz') or {}).get('report') or {}
    complements = (contrast.get('complementos') or {}).get('report') or {}
    original = {name: checks.pop(name, None) for name in ('matriz_30_30_ambas_zonas', 'complementos_7_7_ambas_zonas',
                                                          'identidad_preservada_ambas_zonas', 'contraejemplos_e2_todos')}
    sql = data.get('generated_sql') or ''
    checks['contrato_utc_matriz_30_30'] = matrix.get('matrix', {}).get('UTC', {}).get('agree') == 30
    checks['contrato_utc_complementos_7_7'] = complements.get('UTC', {}).get('complements', {}).get('agree') == 7
    checks['contrato_utc_identidad'] = bool(complements.get('UTC', {}).get('identity', {}).get('preserved'))
    contract = dependencies['e2_under_contract'](sql) if sql else {}
    checks['contrato_utc_contraejemplos_e2'] = bool(contract) and all(item['agrees'] for item in contract.values())
    rows_utc = dependencies['executor'](sql, 'UTC') if sql else None
    rows_lima = dependencies['executor'](sql, 'America/Lima') if sql else None
    checks['ejecutor_utc_igual_referencia'] = rows_utc is not None and by_label(rows_utc) == reference['E6_reference_by_label']
    checks['ejecutor_lima_igual_utc'] = rows_utc is not None and rows_lima == rows_utc
    temporal = data.get('temporal_reference') or {}
    answer = (result['response'] or {}).get('answer') or ''
    checks['referencia_temporal_presente'] = bool(temporal.get('instant_utc'))
    shown = (temporal.get('instant_utc') or '')[:19].replace('T', ' ')
    checks['instante_visible_en_la_respuesta'] = bool(shown) and f'{shown} UTC' in answer
    diagnostic = {'nota': 'SQL aislado con la sesión en Lima: no es un fallo del flujo soportado, cuyo ejecutor fija UTC.',
                  'sql_aislado_lima': {'matriz_agree': matrix.get('matrix', {}).get('America/Lima', {}).get('agree'),
                                       'complementos_agree': complements.get('America/Lima', {}).get('complements', {}).get('agree'),
                                       'identidad': complements.get('America/Lima', {}).get('identity', {}).get('preserved')},
                  'criterios_originales_dos_zonas': original,
                  'contraejemplos_e2_en_su_zona': contrast.get('contraejemplos_e2'),
                  'contraejemplos_e2_contrato_utc': contract}
    (out / 'contraste.json').write_text(json.dumps(contrast, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    (out / 'diagnostico_lima.json').write_text(json.dumps(diagnostic, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    return checks, {'sql_aislado_lima': diagnostic['sql_aislado_lima']}


# ---------------------------------------------------------------- criterios

def binding_lines(log):
    return [json.loads(line.split('] ', 1)[1]) for line in log.splitlines() if line.startswith('[SYNTHESIS VALUE BINDING] ')]


def llm_config(log):
    lines = [line for line in log.splitlines() if line.startswith('[LLM CONFIG] ')]
    return json.loads(lines[-1].split('] ', 1)[1]) if lines else {}


def common_checks(exchange, server_log, include_binding=True):
    config = llm_config(server_log)
    checks = {'perfil_modelos_validated': config.get('profile') == 'validated' and config.get('validated') is True,
              'sin_missing_not_excluded': not any('missing_not_excluded' in json.dumps(entry, ensure_ascii=False) for entry in exchange['entries']),
              'reglas_sin_cambios': exchange['after']['rules'] == vh.EXPECTED_RULES}
    if include_binding:
        lines = binding_lines(exchange['log'])
        checks['sin_contradiccion_publicada'] = not lines or (lines[-1].get('contradicciones') == 0 and 'error' not in lines[-1])
    return checks


def clarification_checks(body, internal):
    clarification = (body or {}).get('clarification') or {}
    options = [str(option.get('label') or '') for option in clarification.get('options') or []]
    text = ' '.join([str(clarification.get('message') or ''), *options]).lower()
    steps = (internal or {}).get('steps') or {}
    return {'aclaracion_con_identificador': bool(clarification.get('id')),
            'aclaracion_pertinente': 'factura' in text and 'rechaz' in text and any('rechaz' in option.lower() for option in options),
            'sin_sql_en_la_aclaracion': not any(step.get('tool') == 'sql_query' for step in steps.values())}


def evaluate_temporal(turn, result, reference, calls):
    response = result['response'] or {}
    steps, data = e3.sql_result(response)
    answer = response.get('answer') or ''
    temporal = data.get('temporal_reference') or {}
    sql = (data.get('generated_sql') or '').lower()
    rows = data.get('rows') or []
    values = [v for row in rows for v in row.values() if isinstance(v, int) and not isinstance(v, bool)]
    undocumented = temporal.get('columns_without_documented_zone') or []
    documented_only = not any(name in sql for name in ('updated_at', 'event_at', 'reopened_at', 'resolved_at', 'requested_at', 'attempted_at')) and (
        turn['domain'] == 'cobalto')
    uses_naive_column = turn['domain'] == 'atlas' and any(name in sql for name in ('created_at', 'updated_at', 'attempted_at', 'requested_at', 'resolved_at'))
    if documented_only:
        notice = undocumented == []
    elif uses_naive_column:
        notice = bool(undocumented) and 'Sin zona documentada' in answer and all(column in answer for column in undocumented)
    else:
        notice = all(column in answer for column in undocumented)
    return {'sin_error': result['error'] is None, 'estado_success': response.get('status') == 'success',
            'sin_paso_fallido': bool(steps) and all(s.get('status') == 'success' for s in steps.values()),
            'herramienta_y_dominio_esperados': bool(steps) and all(s.get('tool') == 'sql_query' and s.get('domain') == turn['domain'] for s in steps.values()),
            'sin_llamadas_documentales': not any(r.get('format') in e3.DOCUMENTARY_FORMATS for r in calls.records),
            'resultado_igual_referencia': len(rows) == 1 and values == [reference], 'respuesta_contiene_el_valor': str(reference) in answer,
            'dia_utc_de_la_transaccion': temporal.get('day_basis') == 'utc_transaction_day', 'dia_comprobado': temporal.get('day_verified') is True,
            'dia_visible_en_la_respuesta': bool(temporal.get('transaction_day_utc')) and f"Día actual usado en la consulta:** {temporal.get('transaction_day_utc')}" in answer,
            'aviso_de_columnas_coherente': notice, 'no_presenta_como_utc': 'están en UTC' not in answer,
            'respuesta_http_publicada': vh.published(result['http_status'], result['http_body'], result['response'])}


# ---------------------------------------------------------------- ejecución

def default_temporal_check(out):
    done = subprocess.run([sys.executable, '-X', 'utf8', str(DAY_CHECK)], capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=e3.ROOT,
                          env={**os.environ, 'PYTHONUTF8': '1'})
    (out / 'comprobar_dia_utc.txt').write_text(done.stdout + done.stderr, encoding='utf-8')
    return done.returncode == 0


class Ledger:
    def __init__(self):
        self.cost, self.attempts, self.requests, self.phases = 0.0, 0, 0, []

    def limits_for(self, phase):
        return {'budget_usd': round(min(phase['budget_usd'], GLOBAL_LIMITS['budget_usd'] - self.cost), 6),
                'max_attempts': min(phase['max_attempts'], GLOBAL_LIMITS['max_attempts'] - self.attempts)}

    def add_phase(self, phase_id, limits, records):
        sent = [record for record in records if record.get('sent')]
        cost = sum(record.get('cost_usd') or 0 for record in sent)
        retries = sum(1 for record in sent if record.get('retry_count') not in (None, '0'))
        self.cost += cost
        self.attempts += len(sent)
        self.phases.append({'phase': phase_id, 'limits': limits, 'cost_usd': round(cost, 6), 'attempts': len(sent), 'sdk_retries': retries,
                            'refused': sum(1 for record in records if not record.get('sent'))})


class Phase:
    def __init__(self, server, state, post, ledger):
        self.server, self.state, self.post, self.ledger = server, state, post, ledger

    def exchange(self, payload, turn_out):
        if self.ledger.requests >= GLOBAL_LIMITS['max_requests']:
            raise SystemExit('Máximo global de peticiones alcanzado.')
        self.ledger.requests += 1
        server = self.server
        marks = (len(server.log_text()), len(server.lines('llamadas.jsonl')), len(server.lines('resultados.jsonl')),
                 len(server.lines('pendientes.jsonl')), len(server.lines('entradas.jsonl')))
        turn_out.mkdir(parents=True, exist_ok=True)
        started = time.time()
        try:
            status, body = self.post(payload)
        except OSError as exc:
            status, body = None, {'transport_error': f'{type(exc).__name__}: {exc}'}
        log = server.log_text()[marks[0]:]
        records = server.lines('llamadas.jsonl')[marks[1]:]
        results = server.lines('resultados.jsonl')[marks[2]:]
        internal = results[-1].get('result') if results and 'result' in results[-1] else None
        conversation = body.get('conversation_id') if isinstance(body, dict) else None
        result = {'response': internal, 'error': None if status == 200 and internal is not None else f'HTTP {status}: {json.dumps(body, ensure_ascii=False)[:300]}',
                  'http_status': status, 'http_body': body, 'log': log, 'pending': server.lines('pendientes.jsonl')[marks[3]:],
                  'documentary_checks': [json.loads(line.split('] ', 1)[1]) for line in log.splitlines() if line.startswith('[SQL DOCUMENTARY RULE CHECK] ')]}
        for name, value in (('respuesta_http.json', body), ('resultado_interno.json', internal)):
            (turn_out / name).write_text(json.dumps(value, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
        (turn_out / 'log.txt').write_text(log, encoding='utf-8')
        (turn_out / 'llamadas.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in records), encoding='utf-8')
        return {'result': result, 'body': body, 'internal': internal, 'status': status, 'records': records, 'calls': vh.Calls(records),
                'entries': server.lines('entradas.jsonl')[marks[4]:], 'log': log, 'seconds': round(time.time() - started, 1),
                'conversation': conversation, 'after': self.state(conversation)}


def summarize(exchange, checks, route=None, **extra):
    calls = exchange['calls']
    return {'passes': all(checks.values()), 'checks': checks, 'route': route, 'http_status': exchange['status'], 'seconds': exchange['seconds'],
            'conversation_id': exchange['conversation'], 'calls': calls.calls, 'cost_usd': round(calls.cost, 6),
            'refused_attempts': [r for r in exchange['records'] if not r.get('sent')],
            'sdk_retries': [r['attempt'] for r in calls.records if r.get('retry_count') not in (None, '0')],
            'vinculo_valor_fila': binding_lines(exchange['log']), **extra}


def run_c5b(phase, turn, conversation, server_log, references, turns, out):
    before = phase.state(conversation)
    case = vh.CASES[turn['case']]
    first = phase.exchange({'question': turn['question'], 'conversation_id': conversation}, out / 'C5b')
    if first['status'] == 200 and isinstance(first['body'], dict) and first['body'].get('status') == 'clarification_required':
        checks = {'http_200': True, **common_checks(first, server_log(), include_binding=False), **clarification_checks(first['body'], first['internal']),
                  'historial_persistido_del_turno_anterior': before['conversation_turns'] >= 1}
        turns['C5b_aclaracion'] = summarize(first, checks, route='aclaracion', clarification=first['body'].get('clarification'))
        if not all(checks.values()):
            return
        before_reply = phase.state(conversation)
        payload = {'question': FIXED_CLARIFICATION_REPLY, 'conversation_id': conversation, 'clarification_id': first['body']['clarification']['id']}
        reply = phase.exchange(payload, out / 'C5b_respuesta_fijada')
        checks = e4.evaluate(case, reply['result'], references['atlas'][C5B], reply['calls'])
        _, data = e3.sql_result(reply['internal'])
        checks.update(common_checks(reply, server_log()))
        checks.update({'historial_persistido_con_la_aclaracion': before_reply['conversation_turns'] >= 2 and reply['after']['conversation_turns'] > before_reply['conversation_turns'],
                       'conserva_el_filtro': 'REJECTED' in (data.get('generated_sql') or ''),
                       'respuesta_http_publicada': vh.published(reply['status'], reply['body'], reply['internal'])})
        turns['C5b_respuesta_fijada'] = summarize(reply, checks, route='aclaracion', payload=payload)
        return
    checks = e4.evaluate(case, first['result'], references['atlas'][C5B], first['calls'])
    checks.update(common_checks(first, server_log()))
    checks.update({'historial_persistido_del_turno_anterior': before['conversation_turns'] >= 1,
                   'respuesta_http_publicada': vh.published(first['status'], first['body'], first['internal'])})
    turns['C5b_directa'] = summarize(first, checks, route='directa')


def run_turn(phase, turn, conversations, references, turns, out, dependencies):
    server_log = phase.server.log_text
    if turn['kind'] == 'c5b':
        run_c5b(phase, turn, conversations.get(turn['after']), server_log, references, turns, out)
        return
    exchange = phase.exchange({'question': turn['question']}, out / turn['id'])
    conversations[turn['id']] = exchange['conversation']
    extra = {}
    if turn['kind'] == 'e3b':
        checks, _ = e3.evaluate_e3b(exchange['result'], references['E3b'], exchange['calls'])
        checks.pop('respuesta_contiene_cada_fila', None)
        checks['respuesta_empareja_estado_total'] = ve.state_total_pairs_match((exchange['internal'] or {}).get('answer'), references['E3b'])
    elif turn['kind'] == 'e4':
        checks = e4.evaluate(vh.CASES[turn['case']], exchange['result'], references['atlas'][turn['case']], exchange['calls'])
    elif turn['kind'] == 'temporal':
        checks = evaluate_temporal(turn, exchange['result'], references[turn['id']], exchange['calls'])
        extra['limite'] = TEMPORAL_LIMIT
    else:
        checks, extra = evaluate_e6(exchange['result'], out / turn['id'], references, dependencies)
    checks.update(common_checks(exchange, server_log()))
    checks['respuesta_http_publicada'] = vh.published(exchange['status'], exchange['body'], exchange['internal'])
    turns[turn['id']] = summarize(exchange, checks, **extra)


def ejecutar(out_dir, references=None, state=None, start=None, post=None, free=None, code_problems=None, temporal_check=None, dependencies=None, wait_free=None):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    if not FROZEN.exists():
        raise SystemExit('Falta la congelación: ejecuta primero `congelar`.')
    frozen = json.loads(FROZEN.read_text(encoding='utf-8'))
    os.environ.update(vh.servidor.MODELS)
    live = (references or references_now)()
    live = json.loads(json.dumps(live, ensure_ascii=False, default=str))
    problems = frozen_problems(frozen, live) + list((code_problems or vh.codigo.problems)(vh.servidor.MODELS))
    if problems:
        raise SystemExit(f'Parada previa: {problems}')
    free = free or vh.port_free
    if not free():
        raise SystemExit('El puerto 8001 está ocupado.')
    state = state or vh.db_state
    if state()['rules'] != vh.EXPECTED_RULES:
        raise SystemExit('Las reglas guardadas no son las esperadas.')
    out.mkdir(parents=True)
    if not (temporal_check or default_temporal_check)(out):
        raise SystemExit('La comprobación temporal específica no cumple: no se gasta nada.')
    dependencies = {'evaluate_e3a': e3.evaluate_e3a, 'e2_under_contract': e2_under_contract, 'executor': run_through_executor, **(dependencies or {})}
    post = post or (lambda payload: vh.http('POST', '/api/query', payload))
    wait_free = wait_free or (lambda: [time.sleep(1) for _ in range(30) if not free()])
    ledger, turns, stopped = Ledger(), {}, None
    summary = {'plan': 'revalidacion_r8', 'global_limits': GLOBAL_LIMITS, 'frozen_code_sha256': frozen['code_sha256'], 'references': live, 'turns': turns}
    for phase_spec in PHASES:
        if stopped:
            ledger.phases.append({'phase': phase_spec['id'], 'skipped': stopped})
            continue
        limits = ledger.limits_for(phase_spec)
        if limits['budget_usd'] < MIN_PHASE_BUDGET or limits['max_attempts'] < 1:
            stopped = f'límite global insuficiente antes de {phase_spec["id"]}'
            ledger.phases.append({'phase': phase_spec['id'], 'skipped': stopped})
            continue
        vh.LIMITS = limits
        phase_out = out / phase_spec['id']
        phase_out.mkdir()
        server = (start or vh.Server)(phase_out)
        phase = Phase(server, state, post, ledger)
        conversations = {}
        try:
            server.wait_ready()
            for turn in phase_spec['turns']:
                required = turn.get('requires_passed')
                if turn.get('kind') == 'c5b' and not turns.get(turn['after'], {}).get('passes'):
                    continue
                if required and not turns.get(required, {}).get('passes'):
                    continue
                run_turn(phase, turn, conversations, live, turns, phase_out, dependencies)
                if '[REGISTRADOR LIMITE]' in server.log_text():
                    stopped = f'límite del registrador en {phase_spec["id"]}'
                    break
        finally:
            server.stop()
            wait_free()
        ledger.add_phase(phase_spec['id'], limits, server.lines('llamadas.jsonl'))
        expected = {turn['id'] for turn in phase_spec['turns'] if turn['kind'] != 'c5b'}
        phase_turns = [item for name, item in turns.items() if name in expected or (phase_spec['id'] == 'F2_c5' and name.startswith('C5b_'))]
        if not phase_turns or not all(item['passes'] for item in phase_turns) or not expected <= set(turns) \
                or (phase_spec['id'] == 'F2_c5' and not any(name.startswith('C5b_') for name in turns)) \
                or (phase_spec['id'] == 'F2_c5' and 'C5b_aclaracion' in turns and 'C5b_respuesta_fijada' not in turns):
            stopped = stopped or f'{phase_spec["id"]} no pasa'
    summary.update({'ledger': {'cost_usd': round(ledger.cost, 6), 'attempts': ledger.attempts, 'requests': ledger.requests, 'phases': ledger.phases},
                    'stopped': stopped, 'c5b_route': next((v['route'] for k, v in turns.items() if k.startswith('C5b_')), None),
                    'final_state': state(), 'passes': stopped is None and bool(turns) and all(t['passes'] for t in turns.values())})
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({key: summary[key] for key in ('passes', 'stopped', 'c5b_route', 'ledger')}, ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if sys.argv[1:] == ['congelar']:
        congelar()
    elif len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: revalidacion_r8.py congelar | ejecutar --autorizado <dir_salida>. Sin autorización no se arranca ni se llama a nada.')
