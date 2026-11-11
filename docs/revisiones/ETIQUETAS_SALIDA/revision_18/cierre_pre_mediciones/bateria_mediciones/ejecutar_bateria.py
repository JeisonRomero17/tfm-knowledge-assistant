"""Ejecutor de la batería de mediciones del TFM sobre el entorno activo. NO HACE LLAMADAS sin `ejecutar --autorizado`.

Reutiliza sin cambios las funciones de turno ya validadas: E3b, C5a, C5b, C1-C4 y E6 del arnés r8 (cableado por nombre de columna,
integracion/evaluador_e6/cableado.py); P1-P7 del arnés de periodos; P8 del de r15, con su referencia corregida. Solo añade:
- rondas: la ronda k ejecuta una vez cada caso, en el orden de CASES, con un servidor nuevo en 8001;
- un caso que no pasa no detiene la batería; un seguimiento cuyo caso previo no pasó no se ejecuta en esa ronda;
- la clasificación de cada (ronda, caso) en un único resultado, y un recuento en el que solo cuentan como éxito
  `pasa_directa` y `pasa_tras_aclaracion`. Una aclaración nunca es un éxito por sí misma: el caso pasa solo si también pasa el turno
  que responde a la respuesta fijada.

Comandos, desde prototype/ (el lanzador carga .env sin mostrarlo):
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script> especificar
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> congelar                       (solo lectura: base activa y Monday)
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
CIERRE = HERE.parent
R18 = CIERRE.parent
FROZEN = HERE / 'congelado' / 'indice.json'
SPEC = HERE / 'bateria.json'


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cab = _load('cableado_bateria', R18 / 'integracion' / 'evaluador_e6' / 'cableado.py')
rv = cab.cargar('revalidacion_r8_bateria')
r15 = _load('validacion_periodos_r15_bateria', CIERRE / 'validacion_periodos_r15' / 'validacion_periodos_r15.py')
vp = r15.vp
vh, e3, e4 = rv.vh, rv.e3, rv.e4

ROUNDS = 3
GLOBAL_LIMITS = {'budget_usd': 5.50, 'max_attempts': 600, 'max_requests': 75}
ROUND_LIMITS = {'budget_usd': 3.00, 'max_attempts': 200}
MIN_ROUND_BUDGET = rv.MIN_PHASE_BUDGET
UTC_MARGIN_MINUTES = 60
rv.GLOBAL_LIMITS = GLOBAL_LIMITS  # instancia propia del arnés: la usan Phase.exchange (peticiones) y Ledger (presupuesto e intentos)

SUCCESS = ('pasa_directa', 'pasa_tras_aclaracion')
NOT_RUN = ('no_ejecutado_dependencia', 'no_ejecutado_parada')
OUTCOMES = SUCCESS + ('no_pasa', 'no_pasa_aclaracion', 'error_arnes') + NOT_RUN
DEPENDENCIES = {'C5b': 'C5a', 'P3b': 'P3', 'P6': 'P5'}
COMMON = list(rv.COMMON_CRITERIA)
E4_KEYS = {'base': ['sin_error', 'estado_success', 'sin_paso_fallido', 'herramienta_y_dominio_esperados', 'sin_llamadas_documentales',
                    'sin_consulta_pendiente', 'respuesta_publicada'],
           'count': ['resultado_igual_referencia', 'respuesta_contiene_el_valor'],
           'listing': ['filas_pedidas', 'filas_de_la_referencia', 'sin_estado_excluido', 'respuesta_contiene_cada_fila'],
           'monday': ['filtro_por_columna', 'tareas_iguales_a_referencia'],
           'rag': ['pagina_recuperada', 'pagina_citada_como_fuente', 'respuesta_contiene_cada_categoria']}
CLARIFICATION_P = ['aclaracion_con_identificador', 'aclaracion_pertinente']


def _e4_keys(case_id):
    return E4_KEYS['base'] + E4_KEYS[vh.CASES[case_id]['reference']['kind']]


def _period(pid):
    case = dict(next(case for case in vp.CASES if case['id'] == pid))
    case.pop('requires_passed', None)  # la batería solo encadena las dependencias de DEPENDENCIES
    return case


def _cases():
    e4_case = lambda short, cid, block: {'case': short, 'kind': 'e4', 'block': block, 'turn': {'id': short, 'kind': 'e4', 'case': cid, 'question': vh.CASES[cid]['question']},
                                         'criteria': {'final': _e4_keys(cid) + COMMON + ['respuesta_http_publicada']}}
    c5b = vh.CASES['C5b_seguimiento_total']
    cases = [
        {'case': 'E3b', 'kind': 'e3b', 'block': 'A', 'turn': {'id': 'E3b', 'kind': 'e3b', 'question': rv.ve.QUESTION}, 'criteria': {'final': list(rv.CRITERIA['e3b'])}},
        e4_case('C5a', 'C5a_seguimiento_listado', 'A'),
        {'case': 'C5b', 'kind': 'c5b', 'block': 'A', 'fixed_reply': rv.FIXED_CLARIFICATION_REPLY,
         'turn': {'id': 'C5b', 'kind': 'c5b', 'case': 'C5b_seguimiento_total', 'after': 'C5a', 'question': c5b['question']},
         'criteria': {'final': _e4_keys('C5b_seguimiento_total') + COMMON + ['historial_persistido_del_turno_anterior', 'respuesta_http_publicada'],
                      'aclaracion': list(rv.CRITERIA['c5b_aclaracion']),
                      'final_tras_aclaracion': _e4_keys('C5b_seguimiento_total') + COMMON + ['historial_persistido_con_la_aclaracion', 'conserva_el_filtro',
                                                                                              'respuesta_http_publicada']}},
    ]
    for case in vp.CASES:
        turn = _period(case['id'])
        if case['id'] == 'P8':
            final, clarification = vp.CONTROL_CRITERIA + COMMON, CLARIFICATION_P + COMMON[:3]
        else:
            final = (vp.FOLLOW_CRITERIA if turn['after'] else vp.PERIOD_CRITERIA) + COMMON
            clarification = CLARIFICATION_P + COMMON[:3] + ['historial_persistido'] if turn['after'] else None
        criteria = {'final': final, **({'aclaracion': clarification, 'final_tras_aclaracion': final} if clarification else {})}
        cases.append({'case': case['id'], 'kind': 'p8' if case['id'] == 'P8' else 'periodo', 'block': 'A', 'fixed_reply': turn['fixed_reply'], 'turn': turn, 'criteria': criteria})
    cases.append({'case': 'E6', 'kind': 'e6', 'block': 'A', 'turn': {'id': 'E6', 'kind': 'e6', 'question': e3.QUESTION_E6}, 'criteria': {'final': list(rv.CRITERIA['e6'])}})
    cases += [e4_case('C1', 'C1_sql_atlas', 'B'), e4_case('C2', 'C2_sql_boreal', 'B'), e4_case('C3', 'C3_monday_filtro', 'B'), e4_case('C4', 'C4_rag_general', 'B')]
    return cases


CASES = _cases()
BY_CASE = {case['case']: case for case in CASES}


# ---------------------------------------------------------------- plan, referencias y congelación (sin LLM)

def plan():
    return json.loads(json.dumps({
        'rondas': ROUNDS, 'orden': [case['case'] for case in CASES], 'dependencias': DEPENDENCIES, 'limites_globales': GLOBAL_LIMITS, 'limites_por_ronda': ROUND_LIMITS,
        'minimo_para_empezar_ronda_usd': MIN_ROUND_BUDGET, 'margen_cambio_dia_utc_minutos': UTC_MARGIN_MINUTES, 'puerto': 8001, 'modelos': vh.servidor.MODELS,
        'resultados_posibles': OUTCOMES, 'exitos': SUCCESS, 'reglas_esperadas': vh.EXPECTED_RULES,
        'casos': [{'caso': c['case'], 'tipo': c['kind'], 'bloque': c['block'], 'pregunta': c['turn']['question'], 'seguimiento_de': c['turn'].get('after'),
                   'respuesta_fijada_si_aclara': c.get('fixed_reply'), 'caso_e4': c['turn'].get('case') if c['kind'] in ('e4', 'c5b') else None,
                   'sql_de_referencia': c['turn'].get('reference_sql'), 'criterios': c['criteria']} for c in CASES]}, ensure_ascii=False))


def harness_files():
    files = [Path(__file__), Path(r15.__file__), CIERRE / 'validacion_periodos_r15' / 'comprobar_referencia_p8.py', Path(vp.__file__), *vp.CHECKS, *rv.harness_files()]
    unique = {}
    for path in files:
        unique.setdefault(Path(path).resolve(), Path(path))
    return sorted(unique.values(), key=lambda p: p.resolve().as_posix())


def harness_sha256():
    return {p.resolve().relative_to(e3.ROOT).as_posix(): vh.codigo.lf_sha256(p) for p in harness_files()}


def references_now():
    """Solo lectura: base activa (SQL, huellas, índice de Confluence) y Monday remoto. E6 por la herramienta independiente."""
    base, periods, atlas = rv.references_now(), vp.references_now(), e4.all_references()
    return json.loads(json.dumps({'E3b': base['E3b'], 'E6_reference_by_label': base['E6_reference_by_label'], 'atlas': atlas,
                                  'periodos': {case['id']: periods[case['id']] for case in vp.CASES},
                                  'md5_support_cases': base['md5_support_cases'], 'md5_public_invoices': base['md5_public_invoices']}, ensure_ascii=False, default=str))


def run_references(references):
    return {'E3b': references['E3b'], 'atlas': references['atlas'], 'E6_reference_by_label': references['E6_reference_by_label'], **references['periodos']}


def git(*args):
    return subprocess.run(['git', *args], capture_output=True, text=True, encoding='utf-8', cwd=e3.ROOT, check=True).stdout.strip()


def congelar(references=None, state=None, usable=None):
    if FROZEN.exists():
        raise SystemExit(f'{FROZEN} ya existe: la congelación no se sobrescribe.')
    tracked = [p.resolve().relative_to(e3.ROOT).as_posix() for p in harness_files()]
    dirty = git('status', '--porcelain', '--', 'backend', *tracked)
    if dirty:
        raise SystemExit(f'Hay cambios sin confirmar en el backend o en el arnés: {dirty.splitlines()[:5]}')
    os.environ.update(vh.servidor.MODELS)
    problems = vh.codigo.problems(vh.servidor.MODELS)
    rules = (state or vh.db_state)()['rules']
    if rules != vh.EXPECTED_RULES:
        problems.append('las reglas guardadas no son las esperadas')
    refs = (references or references_now)()
    problems += (usable or e4.references_usable)(refs['atlas'])
    if problems:
        raise SystemExit(f'No se congela: {problems}')
    index = {'commit': git('rev-parse', 'HEAD'), 'congelado_en_utc': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'), 'plan': plan(),
             'code_sha256': vh.codigo.backend_digest(), 'code_files': vh.codigo.backend_code(), 'harness_sha256': harness_sha256(), 'rules': rules, 'references': refs}
    FROZEN.parent.mkdir(parents=True, exist_ok=True)
    FROZEN.write_text(json.dumps(index, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    print('congelado', FROZEN, 'commit', index['commit'])
    return index


def frozen_problems(frozen, references):
    problems = []
    if frozen.get('plan') != plan():
        problems.append('el plan no coincide con el congelado')
    if frozen.get('code_sha256') != vh.codigo.backend_digest():
        problems.append('el backend no coincide con el congelado')
    if frozen.get('harness_sha256') != harness_sha256():
        problems.append('los ficheros del arnés o de los evaluadores no coinciden con los congelados')
    if frozen.get('references') != references:
        problems.append('las referencias o los datos cambiaron desde la congelación')
    return problems


# ---------------------------------------------------------------- un caso y su clasificación

def run_case(phase, case, conversations, references, local, out, dependencies):
    kind, turn = case['kind'], case['turn']
    if kind in ('e3b', 'e4', 'e6'):
        rv.run_turn(phase, turn, conversations, references, local, out, dependencies)
    elif kind == 'c5b':
        rv.run_c5b(phase, turn, conversations.get(turn['after']), phase.server.log_text, references, local, out)
    elif kind == 'periodo':
        vp.run_turn(phase, turn, conversations, references, local, out, dependencies)
    elif kind == 'p8':
        r15.run_turn(phase, turn, conversations, references, local, out, dependencies)
    else:
        raise ValueError(f'tipo de caso desconocido: {kind}')


def _turns_of(case, local):
    if case['kind'] == 'c5b':
        clarification = local.get('C5b_aclaracion')
        return clarification, local.get('C5b_respuesta_fijada') if clarification else local.get('C5b_directa')
    return local.get(f"{case['case']}_aclaracion"), local.get(case['case'])


def _meets(item, required):
    return item.get('passes') is True and all(item['checks'].get(key) is True for key in required)


def classify(case, local, round_id, error=None, stopped_here=None):
    """Un único resultado por (ronda, caso). Solo SUCCESS cuenta como éxito."""
    clarification, final = _turns_of(case, local)
    turns = [item for item in (clarification, final) if item]
    record = {'ronda': round_id, 'caso': case['case'], 'ruta': 'aclaracion' if clarification else ('directa' if final else None),
              'segundos': round(sum(t.get('seconds') or 0 for t in turns), 1), 'coste_usd': round(sum(t.get('cost_usd') or 0 for t in turns), 6),
              'llamadas': sum(t.get('calls') or 0 for t in turns), 'turnos': {'aclaracion': clarification, 'final': final}}
    if error:
        return {**record, 'resultado': 'error_arnes', 'error': error}
    if clarification is not None:
        required = case['criteria'].get('aclaracion') or []
        missing = sorted(key for key in required if key not in clarification['checks'])
        if not required or missing or not _meets(clarification, required):
            return {**record, 'resultado': 'no_pasa_aclaracion', 'criterios_fallidos': sorted(k for k, v in clarification['checks'].items() if v is not True),
                    'criterios_ausentes': missing, **({'parada': stopped_here} if stopped_here else {})}
    if final is None:
        if stopped_here:
            return {**record, 'resultado': 'no_ejecutado_parada', 'parada': stopped_here}
        return {**record, 'resultado': 'error_arnes', 'error': 'el caso terminó sin registro del turno final'}
    required = case['criteria']['final_tras_aclaracion' if clarification else 'final']
    missing = sorted(key for key in required if key not in final['checks'])
    failed = sorted(key for key, value in final['checks'].items() if value is not True)
    passed = not missing and _meets(final, required)
    outcome = ('pasa_tras_aclaracion' if clarification else 'pasa_directa') if passed else 'no_pasa'
    return {**record, 'resultado': outcome, 'criterios_fallidos': failed, 'criterios_ausentes': missing, **({'parada': stopped_here} if stopped_here else {})}


def not_run(case, round_id, outcome, reason):
    return {'ronda': round_id, 'caso': case['case'], 'ruta': None, 'segundos': 0, 'coste_usd': 0, 'llamadas': 0, 'turnos': {}, 'resultado': outcome, 'motivo': reason}


def tally(records):
    """Por caso: planificadas = ROUNDS; éxitos = SUCCESS. Fallos, aclaraciones fallidas, errores y no ejecutados nunca suman."""
    out = {}
    for case in CASES:
        rows = [r for r in records if r['caso'] == case['case']]
        counts = {outcome: sum(1 for r in rows if r['resultado'] == outcome) for outcome in OUTCOMES}
        successes = sum(counts[outcome] for outcome in SUCCESS)
        executed = [r for r in rows if r['resultado'] not in NOT_RUN]
        seconds = sorted(r['segundos'] for r in executed)
        out[case['case']] = {'planificadas': ROUNDS, 'registradas': len(rows), **counts, 'exitos': successes, 'exitos_sobre_planificadas': f'{successes}/{ROUNDS}',
                             'ejecutadas': len(executed), 'aclaraciones_pedidas': sum(1 for r in rows if r['ruta'] == 'aclaracion'),
                             'segundos': seconds, 'mediana_s': seconds[len(seconds) // 2] if seconds else None,
                             'coste_usd': round(sum(r['coste_usd'] for r in rows), 6)}
    return out


# ---------------------------------------------------------------- ejecución (llamadas reales)

def _utc_now():
    return dt.datetime.now(dt.timezone.utc)


def minutes_to_utc_midnight(now):
    return 24 * 60 - (now.hour * 60 + now.minute) - (1 if now.second or now.microsecond else 0)


def ejecutar(out_dir, frozen=None, references=None, state=None, start=None, post=None, free=None, code_problems=None, temporal_check=None,
             dependencies=None, wait_free=None, clock=None, usable=None):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    if frozen is None:
        if not FROZEN.exists():
            raise SystemExit('Falta la congelación: ejecuta primero `congelar`.')
        frozen = json.loads(FROZEN.read_text(encoding='utf-8'))
    os.environ.update(vh.servidor.MODELS)
    live = (references or references_now)()
    problems = frozen_problems(frozen, live) + list((code_problems or vh.codigo.problems)(vh.servidor.MODELS)) + list((usable or e4.references_usable)(live['atlas']))
    if problems:
        raise SystemExit(f'Parada previa: {problems}')
    free = free or vh.port_free
    if not free():
        raise SystemExit('El puerto 8001 está ocupado.')
    state = state or vh.db_state
    if state()['rules'] != vh.EXPECTED_RULES:
        raise SystemExit('Las reglas guardadas no son las esperadas.')
    clock = clock or _utc_now
    out.mkdir(parents=True, exist_ok=True)
    if not (temporal_check or vp.temporal_checks)(out):
        raise SystemExit('Las comprobaciones de zona no cumplen: no se gasta nada.')
    dependencies = {'evaluate_e3a': e3.evaluate_e3a, 'e2_under_contract': rv.e2_under_contract, 'executor': rv.run_through_executor,
                    **rv.EVALUATION_DEPENDENCIES, **(dependencies or {})}
    post = post or (lambda payload: vh.http('POST', '/api/query', payload))
    wait_free = wait_free or (lambda: [time.sleep(1) for _ in range(30) if not free()])
    refs = run_references(live)
    ledger, records, rounds, stopped = rv.Ledger(), [], [], None
    for number in range(1, ROUNDS + 1):
        round_id = f'R{number}'
        now = clock()
        if not stopped and minutes_to_utc_midnight(now) < UTC_MARGIN_MINUTES:
            stopped = f'a menos de {UTC_MARGIN_MINUTES} minutos del cambio de día UTC antes de {round_id}'
        limits = ledger.limits_for(ROUND_LIMITS)
        if not stopped and (limits['budget_usd'] < MIN_ROUND_BUDGET or limits['max_attempts'] < 1):
            stopped = f'límite global insuficiente antes de {round_id}'
        if stopped:
            records += [not_run(case, round_id, 'no_ejecutado_parada', stopped) for case in CASES]
            rounds.append({'ronda': round_id, 'omitida': stopped})
            continue
        vh.LIMITS = limits
        round_out = out / round_id
        round_out.mkdir()
        server = (start or vh.Server)(round_out)
        phase = rv.Phase(server, state, post, ledger)
        conversations, local, outcome = {}, {}, {}
        day = now.date()
        try:
            try:
                server.wait_ready()
            except SystemExit as exc:
                stopped = f'el backend de 8001 no quedó listo en {round_id}: {exc}'
            for case in CASES:
                if stopped:
                    outcome[case['case']] = not_run(case, round_id, 'no_ejecutado_parada', stopped)
                    continue
                needed = DEPENDENCIES.get(case['case'])
                if needed and outcome[needed]['resultado'] not in SUCCESS:
                    outcome[case['case']] = not_run(case, round_id, 'no_ejecutado_dependencia', f'{needed} no pasó en {round_id}')
                    continue
                error, here = None, None
                try:
                    run_case(phase, case, conversations, refs, local, round_out, dependencies)
                except SystemExit as exc:
                    stopped = here = f'{exc} ({case["case"]} en {round_id})'
                except Exception:
                    error = traceback.format_exc(limit=6)
                if '[REGISTRADOR LIMITE]' in server.log_text() and not stopped:
                    stopped = here = f'límite del registrador en {case["case"]} de {round_id}'
                outcome[case['case']] = classify(case, local, round_id, error=error, stopped_here=here)
                if not stopped and any(t and t.get('http_status') is None for t in outcome[case['case']]['turnos'].values()):
                    stopped = f'el backend de 8001 no respondió en {case["case"]} de {round_id}'
        finally:
            server.stop()
            wait_free()
        ledger.add_phase(round_id, limits, server.lines('llamadas.jsonl'))
        changed_day = clock().date() != day
        if changed_day:
            stopped = stopped or f'cambió el día UTC durante {round_id}'
        records += [{**outcome[case['case']], **({'dia_utc_cambiado': True} if changed_day else {})} for case in CASES]
        rounds.append({'ronda': round_id, 'dia_utc': day.isoformat(), 'dia_utc_cambiado': changed_day})
    summary = {'plan': 'bateria_mediciones', 'commit_congelado': frozen.get('commit'), 'frozen_code_sha256': frozen.get('code_sha256'), 'global_limits': GLOBAL_LIMITS,
               'references': live, 'rondas': rounds, 'registros': records, 'recuento': tally(records), 'stopped': stopped,
               'ledger': {'cost_usd': round(ledger.cost, 6), 'attempts': ledger.attempts, 'requests': ledger.requests, 'phases': ledger.phases}, 'final_state': state()}
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({'stopped': stopped, 'ledger': summary['ledger'], 'recuento': {k: v['exitos_sobre_planificadas'] for k, v in summary['recuento'].items()}},
                     ensure_ascii=False, indent=1))
    return summary


# ---------------------------------------------------------------- especificación legible (sin red, LLM ni base)

COST = {'E3b': 0.084035, 'C5a': 0.059445, 'C5b': 0.062071, 'P1': 0.075453, 'P2': 0.054239, 'P3': 0.053527, 'P3b': 0.062172, 'P4': 0.053566, 'P5': 0.053665,
        'P6': 0.06329, 'P7': 0.057182, 'P8': 0.08778, 'E6': 0.25, 'C1': 0.0616, 'C2': 0.0482, 'C3': 0.0083, 'C4': 0.0051}
EVIDENCE = {'E3b': 'r8: pasa', 'C5a': 'r8: pasa', 'C5b': 'r8: pasa (directa)', 'E6': 'r9: pasa 3/3', 'P8': 'r15: pasa', 'C1': 'E4 (2026-11-03): pasa',
            'C2': 'E4 (2026-11-03): pasa', 'C3': 'E4 (2026-11-03): pasa', 'C4': 'E4 (2026-11-03): pasa'}


def especificar():
    round_cost = {block: round(sum(COST[c['case']] for c in CASES if c['block'] == block), 4) for block in ('A', 'B')}
    spec = {'estado': 'Preparada. Se ejecuta solo con `ejecutar --autorizado` sobre la congelación de congelado/indice.json.',
            'plan': plan(), 'coste_estimado_por_caso_usd': COST, 'coste_estimado_por_ronda_usd': round_cost,
            'coste_estimado_total_usd': round(ROUNDS * sum(round_cost.values()), 2),
            'ultima_evidencia_real': {c['case']: EVIDENCE.get(c['case'], 'r13 real más reproducción offline en r15') for c in CASES},
            'nota': 'Las referencias no se copian aquí: se leen de la base activa y de Monday en solo lectura al congelar y se comprueban de nuevo al ejecutar.'}
    SPEC.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('especificación', SPEC, 'casos', len(CASES), 'coste estimado', spec['coste_estimado_total_usd'])
    return spec


if __name__ == '__main__':
    if sys.argv[1:] == ['especificar']:
        especificar()
    elif sys.argv[1:] == ['congelar']:
        congelar()
    elif len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: ejecutar_bateria.py especificar | congelar | ejecutar --autorizado <dir_salida>. Sin autorización no se arranca ni se llama a nada.')
