"""Validación del backend INTEGRADO (NO EJECUTADA): batería única con persistencia real y límite de gasto efectivo.

Se ejecuta desde prototype/ tras integrar (INTEGRACION.md), con el código de producción integrado, la base activa
(tablas de la revisión 18 creadas y estructuras guardadas) y la configuración final de modelos. A diferencia de E3/E4
no hay almacén en memoria: la caché de reglas, las estructuras y el historial de conversación son los reales.

Turnos, en este orden, una vez cada uno:
  V1  E6, 1.ª vez: extrae las reglas de las páginas de la evidencia y las guarda en documentary_rules;
  V2  E6, 2.ª vez (otra conversación): debe reutilizar las reglas guardadas, sin RuleExtraction (solo si V1 guardó);
  E3b, C1, C2, C3, C4: los casos de E3b y E4;
  C5a y C5b en la MISMA conversación, con historial persistido en conversation_turns (C5b solo si C5a pasa).

Límite de gasto efectivo: la guarda de E3 envuelve todas las responses.parse del proceso; antes de cada llamada
compara lo gastado más el peor caso de esa llamada con lo que queda del tope total; por turno, un máximo de llamadas.
Un límite del arnés detiene el turno y todos los siguientes. Sin reintentos del SDK.

Paradas previas (lecturas gratuitas): código del backend idéntico al validado (congelado_r3); tablas de la revisión
18 presentes con las 36 estructuras sincronizadas y sin reglas guardadas; Confluence en las versiones congeladas;
referencias SQL, Monday y E3b iguales a las congeladas; salida vacía.

Uso, desde prototype/ (con la clave y la base de .env cargadas por el lanzador, sin mostrarlas):
    python -X utf8 <este script> congelar --autorizado <dir>          (lecturas gratuitas)
    python -X utf8 <este script> ejecutar --autorizado <dir_salida> <dir_congelado>
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import logging
import os
import sys
import time
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
R18 = HERE.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


e3 = load('comprobar_e3', R18 / 'e3' / 'comprobar_e3.py')
e4 = load('comprobar_e4', R18 / 'e4' / 'comprobar_e4.py')
VALIDATED = R18 / 'integracion' / 'referencia_r4' / 'indice.json'  # código congelado tras «una población base»
MODELS = {**e3.ENV, 'SYNTHESIS_MODEL': 'gpt-6.1-sol', 'SYNTHESIS_EFFORT': 'medium'}  # = models_env de congelado_r3
LIMITS = {'budget_usd': 3.00, 'max_calls_total': 150, 'max_calls_e6': 40, 'max_calls_case': 15}
E4_CASES = {case['id']: case for case in e4.CASES}
TURNS = [
    {'id': 'V1_e6_extraccion', 'kind': 'e6', 'question': e3.QUESTION_E6, 'conversation': 'V1'},
    {'id': 'V2_e6_cache', 'kind': 'e6_cache', 'question': e3.QUESTION_E6, 'conversation': 'V2', 'after': 'V1_e6_extraccion'},
    {'id': 'E3b', 'kind': 'e3b', 'question': e3.QUESTION_PLAIN, 'conversation': 'E3b'},
    *[{'id': cid, 'kind': 'e4', 'question': E4_CASES[cid]['question'], 'conversation': E4_CASES[cid]['conversation'],
       **({'after': E4_CASES[cid]['after']} if E4_CASES[cid].get('after') else {})}
      for cid in ('C1_sql_atlas', 'C2_sql_boreal', 'C3_monday_filtro', 'C4_rag_general',
                  'C5a_seguimiento_listado', 'C5b_seguimiento_total')],
]


def backend_code():
    return {p: h for p, h in e3.code_version().items() if p.startswith('backend/')}


# ---------------------------------------------------------------- lecturas de la base activa (solo lectura)

def read_only(queries):
    return e4._read_only(queries)


def db_state(conversation_id=None):
    queries = [("SELECT to_regclass('assistant_config.confluence_page_structure') IS NOT NULL "
                "AND to_regclass('assistant_config.documentary_rules') IS NOT NULL", None)]
    tables = read_only(queries)[0][0][0]
    if not tables:
        return {'tables': False}
    rows = read_only([
        ("SELECT s.page_id, s.version FROM confluence_sync_pages s WHERE s.sync_status = 'synced' "
         "AND NOT EXISTS (SELECT 1 FROM assistant_config.confluence_page_structure p "
         "WHERE p.page_id = s.page_id AND p.version = s.version)", None),
        ("SELECT count(*) FROM assistant_config.confluence_page_structure", None),
        ("SELECT page_id, version, model, md5(rules::text) FROM assistant_config.documentary_rules "
         "ORDER BY page_id, version, model", None),
        ("SELECT count(*) FROM assistant_config.conversation_turns WHERE conversation_id = %s", (conversation_id or '',)),
    ])
    return {'tables': True, 'synced_without_structure': [list(r) for r in rows[0]], 'structures': rows[1][0][0],
            'rules': [list(r) for r in rows[2]], 'conversation_turns': rows[3][0][0]}


# ---------------------------------------------------------------- congelación (lecturas gratuitas)

def congelar(out_dir, references=None, plain=None):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    validated = json.loads(VALIDATED.read_text(encoding='utf-8'))
    out.mkdir(parents=True)
    index = {'backend_code': backend_code(), 'pages': validated['pages'], 'turns': TURNS, 'models_env': MODELS,
             'limits': LIMITS, 'references': (references or e4.all_references)(),
             'reference_e3b': (plain or e3.reference_plain)(),
             'validated_backend_code': {p: h for p, h in validated['code'].items() if p.startswith('backend/')}}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'turns': len(TURNS), 'references': index['references'], 'reference_e3b': index['reference_e3b'],
                      'backend_identico_al_validado': index['backend_code'] == index['validated_backend_code']},
                     ensure_ascii=False))
    return index


# ---------------------------------------------------------------- un turno por el orquestador, persistencia real

def run_turn(question, conversation_id, out, guard, orchestrator_factory=None):
    import backend.app.services.orchestrator_service as om
    pending = []
    original_pending = om.create_pending_query

    def create_pending(*args, **kwargs):  # se registra y se ejecuta como en producción
        pending.append(sorted(kwargs))
        return original_pending(*args, **kwargs)
    import backend.app.services.documentary_rule_service as drs
    import backend.app.services.sql_semantic_validator_service as ssv
    from backend.app.core.llm_config import request_options
    rule_requests = []
    original_rules = ssv.rules_for_structure

    def recorded_rules(client, structure, *args, **kwargs):
        # Solo observa: qué página pide la comprobación y si su clave ya estaba en la caché antes de la llamada.
        key = drs.rules_key(structure, request_options('extraction')['model'])
        entry = {k: key[k] for k in ('page_id', 'version', 'storage_sha256', 'contract_sha256', 'model')}
        try:
            entry['cached_before_call'] = (kwargs.get('store') or drs.STORE).get(key) is not None
        except Exception as exc:  # noqa: BLE001 - la lectura de diagnóstico no altera el flujo
            entry['cached_before_call'], entry['read_error'] = None, type(exc).__name__
        rule_requests.append(entry)
        try:
            rules = original_rules(client, structure, *args, **kwargs)
        except Exception as exc:
            entry['exception'] = type(exc).__name__
            raise
        entry['rules'] = len((rules or {}).get('rules') or [])
        return rules
    log = io.StringIO()
    handler = logging.StreamHandler(log)
    logging.getLogger().addHandler(handler)
    response, error, started = None, None, time.time()
    try:
        with patch.dict(os.environ, MODELS), patch.object(om, 'create_pending_query', create_pending), \
                patch.object(ssv, 'rules_for_structure', recorded_rules), \
                guard.installed(), contextlib.redirect_stdout(log):
            orchestrator = (orchestrator_factory or om.OrchestratorService)()
            try:
                response = orchestrator.ask(question, conversation_id=conversation_id)
            except Exception as exc:  # noqa: BLE001 - incluidos los límites del arnés
                error = f'{type(exc).__name__}: {exc}'
    finally:
        logging.getLogger().removeHandler(handler)
    (out / 'log.txt').write_text(log.getvalue(), encoding='utf-8')
    (out / 'reglas_solicitadas.json').write_text(json.dumps(rule_requests, ensure_ascii=False, indent=1),
                                                 encoding='utf-8')
    (out / 'respuesta.json').write_text(json.dumps(response, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    checks = [json.loads(line.split('] ', 1)[1]) for line in log.getvalue().splitlines()
              if line.startswith('[SQL DOCUMENTARY RULE CHECK] ')]
    return {'response': response, 'error': error, 'seconds': round(time.time() - started, 1), 'pending': pending,
            'log': log.getvalue(), 'documentary_checks': checks, 'rule_requests': rule_requests}


def evaluate(turn, result, index, guard, before, after, out):
    formats = [r.get('format') for r in guard.records]
    if turn['kind'] in ('e6', 'e6_cache'):
        new_rules = sorted({row[0] for row in after['rules']} - {row[0] for row in before['rules']})
        extracted = sorted({json.loads(line.split('] ', 1)[1])['page_id'] for line in result['log'].splitlines()
                            if line.startswith('[DOCUMENTARY RULE EXTRACTION] ')})
        result = {**result, 'rules_extracted_pages': new_rules}
        checks, contrast, _ = e3.evaluate_e3a(result, out)
        (out / 'contraste.json').write_text(json.dumps(contrast, ensure_ascii=False, indent=1, default=str),
                                            encoding='utf-8')
        if turn['kind'] == 'e6':
            checks['reglas_extraidas_y_guardadas'] = 'RuleExtraction' in formats and bool(new_rules)
            # Cada página extraída queda guardada con el modelo de extracción configurado, y solo esas.
            checks['paginas_extraidas_iguales_a_guardadas'] = bool(extracted) and extracted == new_rules and all(
                row[2] == MODELS['DOCUMENTARY_EXTRACTION_MODEL'] for row in after['rules'] if row[0] in new_rules)
        else:
            checks.pop('reglas_extraidas_automaticamente', None)
            checks['reglas_desde_cache_sin_extraccion'] = 'RuleExtraction' not in formats and not new_rules
            # Reutilización: ninguna extracción registrada, filas guardadas idénticas (misma huella) y comprobación
            # por regla ejecutada con ellas.
            checks['reglas_guardadas_sin_cambios'] = not extracted and before['rules'] == after['rules']
            checks['comprobacion_por_regla_con_reglas_guardadas'] = 'DocumentaryRuleReview' in formats
        return checks
    if turn['kind'] == 'e3b':
        checks, _ = e3.evaluate_e3b(result, index['reference_e3b'], guard)
        return checks
    case = E4_CASES[turn['id']]
    checks = e4.evaluate(case, result, index['references'][turn['id']], guard)
    if case.get('after'):
        checks['historial_persistido_del_turno_anterior'] = before['conversation_turns'] >= 1
    return checks


# ---------------------------------------------------------------- ejecución (llamadas reales)

def rules_precheck(initial, index):
    """Parada previa sobre la caché de reglas (sustituible por un arnés derivado): por defecto, vacía."""
    if initial['rules']:
        raise SystemExit(f'Ya hay reglas guardadas: V1 no ejercitaría la extracción ({initial["rules"][:3]}).')


def ejecutar(out_dir, frozen_dir, fetch=None, references=None, plain=None, state=None, orchestrator_factory=None):
    out, frozen_dir = Path(out_dir), Path(frozen_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    index = json.loads((frozen_dir / 'indice.json').read_text(encoding='utf-8'))
    current = backend_code()
    if current != index['validated_backend_code'] or current != index['backend_code']:
        changed = sorted(p for p in set(current) | set(index['validated_backend_code'])
                         if current.get(p) != index['validated_backend_code'].get(p))
        raise SystemExit(f'El backend no es el validado (congelado_r3): {changed[:5]}')
    state = state or db_state
    initial = state()
    if not initial['tables'] or initial['synced_without_structure'] or initial['structures'] < len(index['pages']):
        raise SystemExit(f'Persistencia de la revisión 18 incompleta: {initial}')
    rules_precheck(initial, index)
    if fetch is None:
        from backend.app.connectors.confluence import get_page_content as fetch
    for page in index['pages']:
        remote = (fetch(page['page_id']).get('version') or {}).get('number')
        if remote != page['version']:
            raise SystemExit(f'{page["page_id"]}: Confluence está en la versión {remote}; congelada {page["version"]}.')
    if (references or e4.all_references)() != index['references'] or (plain or e3.reference_plain)() != index['reference_e3b']:
        raise SystemExit('Las referencias cambiaron desde la congelación.')
    out.mkdir(parents=True)
    ids = {turn['conversation']: str(uuid.uuid4()) for turn in TURNS}
    summary = {'phase': 'validación del backend integrado', 'turns': {}, 'calls': 0, 'cost_usd': 0.0,
               'conversations': ids, 'initial_state': initial}
    stopped = None
    for turn in TURNS:
        if stopped:
            summary['turns'][turn['id']] = {'skipped': f'no ejecutado: {stopped}'}
            continue
        if turn.get('after') and not summary['turns'].get(turn['after'], {}).get('passes'):
            summary['turns'][turn['id']] = {'skipped': f'no ejecutado: {turn["after"]} no pasa'}
            continue
        conversation_id = ids[turn['conversation']]
        before = state(conversation_id)
        if turn['kind'] == 'e4' and turn.get('after') and before['conversation_turns'] < 1:
            # Seguimiento: solo si el turno anterior quedó persistido en conversation_turns.
            summary['turns'][turn['id']] = {'skipped': f'no ejecutado: {turn["after"]} no quedó persistido'}
            continue
        turn_out = out / turn['id']
        turn_out.mkdir()
        cap = LIMITS['max_calls_e6'] if turn['kind'].startswith('e6') else LIMITS['max_calls_case']
        guard = e3.Guard(turn_out, max_calls=min(cap, LIMITS['max_calls_total'] - summary['calls']),
                         budget_usd=round(LIMITS['budget_usd'] - summary['cost_usd'], 6))
        result = run_turn(turn['question'], conversation_id, turn_out, guard, orchestrator_factory)
        after = state(conversation_id)
        checks = evaluate(turn, result, index, guard, before, after, turn_out)
        summary['calls'] += guard.calls
        summary['cost_usd'] = round(summary['cost_usd'] + guard.cost, 6)
        data = e3.sql_result(result['response'])[1]
        summary['turns'][turn['id']] = {
            'passes': all(checks.values()), 'checks': checks, 'calls': guard.calls, 'cost_usd': round(guard.cost, 6),
            'seconds': result['seconds'], 'error': result['error'], 'pending': result['pending'],
            'rules_saved': sorted({row[0] for row in after['rules']} - {row[0] for row in before['rules']}),
            'rules_before': before['rules'], 'rules_after': after['rules'],
            'rule_requests': result['rule_requests'],
            'conversation_turns_after': after['conversation_turns'], 'executed_sql': data.get('generated_sql'),
            'calls_by_format': [[r['model'], r['format']] for r in guard.records],
            'diagnostico': {k: [line for line in result['log'].splitlines() if line.startswith(k)] for k in (
                '[SYNTHESIS CORRECTION]', '[SQL REPAIR FIELD REMOVAL ALLOWED]', '[ANALYSIS STATE REVIEW INCONCLUSIVE]',
                '[SQL GENERATION MODE]')}}
        if result['error'] and result['error'].startswith('E3Limit'):
            stopped = f'límite del arnés en {turn["id"]} ({result["error"]})'
    summary['final_state'] = state()
    summary['passes'] = all(t.get('passes') for t in summary['turns'].values())
    summary['stopped'] = stopped
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({'passes': summary['passes'], 'calls': summary['calls'], 'cost_usd': summary['cost_usd'],
                      'stopped': stopped, 'turns': {t: {k: v.get(k) for k in ('passes', 'calls', 'cost_usd', 'skipped')}
                                                    for t, v in summary['turns'].items()}},
                     ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'congelar' and sys.argv[2] == '--autorizado':
        congelar(sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: validar_integrado.py congelar --autorizado <dir> | ejecutar --autorizado <dir_salida> '
                         '<dir_congelado>. Sin autorización no se lee ni se llama a nada.')
