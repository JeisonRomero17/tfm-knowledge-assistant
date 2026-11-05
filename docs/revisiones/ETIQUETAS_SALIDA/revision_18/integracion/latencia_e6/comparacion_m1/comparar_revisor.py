"""Comparación acotada de la comprobación por regla antes y después de M1 (NO EJECUTADA sin autorización).

Mismos SQL grabados: el 1.er candidato `CASE … ELSE NULL END > INTERVAL '8 hours'` de H1 (validacion_http/salida) y
de V2 (v1v2_b), los dos con la comprobación no concluyente (7, 0). Para cada uno, dos brazos con la petición de
producción (documentary_rule_check_service.build_check_request, mismas reglas de la caché, misma pregunta, mismos
criterios y mismo esquema):
  antes    verified_facts tal como los recibió el revisor (null_propagation: unknown);
  despues  verified_facts recalculados con el código actual (M1: null_propagation verificada).
`preparar` (gratuito, lee la base) comprueba que la petición «antes» reconstruida es idéntica byte a byte a la
grabada y que «después» solo difiere en verified_facts.filter_contexts. `ejecutar` (de pago, con autorización)
envía cada petición N veces, intercalando los brazos, con la guarda de E3 (tope efectivo, sin reintentos, tope de
salida de 32.000 tokens igual en los dos brazos), y decide cada respuesta con la función de producción `decide`.

Uso, desde prototype/ (con .env cargado por el lanzador, sin mostrarlo):
    python -X utf8 docs/…/e4/ejecucion/lanzar.py .env <este script> preparar <dir_preparacion>
    python -X utf8 docs/…/e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida> <dir_preparacion>
"""
import collections
import copy
import hashlib
import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
R18 = HERE.parents[2]
INTEGRACION = R18 / 'integracion'
MODEL_ENV = {'DOCUMENTARY_CHECK_MODEL': 'gpt-6.1-sol', 'DOCUMENTARY_CHECK_EFFORT': 'medium'}
EXTRACTION_MODEL = 'gpt-6.1-sol'
REPETITIONS = 3
LIMITS = {'budget_usd': 3.50, 'max_calls': 3 * 2 * REPETITIONS}
KEYS = {'sla_rule'}
CANDIDATES_DIR = HERE / 'candidatos'
FACTS_R6 = HERE / 'hechos_r6' / 'sql_operation_facts_service_r6.py'
# Resultado esperado fijado ANTES de ejecutar (contraste con la referencia v6 en candidatos/*.contraste.json):
#   H1 y V2: SQL exactos -> se espera aceptación (0 errores del SQL y 0 de la revisión).
#   CTRL: H1 con «WHEN c.status IN ('CLOSED', 'RESOLVED')» (RESOLVED no tiene regla de cálculo), no exacto
#   (contraejemplo X_resuelto, complementos 6/7) aunque su null_propagation es verificada -> se espera rechazo del
#   SQL con R24 («Estados sin regla de cálculo…») decidida not_implemented.
EXPECTED = {'H1': {'exacto': True, 'esperado': 'aceptacion'}, 'V2': {'exacto': True, 'esperado': 'aceptacion'},
            'CTRL': {'exacto': False, 'esperado': 'rechazo', 'regla': 'R24'}}
CODE = ['backend/app/services/sql_operation_facts_service.py', 'backend/app/services/documentary_rule_check_service.py',
        'backend/app/services/sql_semantic_validator_service.py', 'backend/app/services/documentary_rule_service.py',
        'backend/app/core/llm_config.py']


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lf_sha256(path):
    return hashlib.sha256(Path(path).read_bytes().decode('utf-8').replace('\r\n', '\n').encode('utf-8')).hexdigest()


# ---------------------------------------------------------------- evidencia grabada

def _lines(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines()]


def recorded_h1():
    run = INTEGRACION / 'validacion_http/salida/registro'
    calls = _lines(run / 'llamadas.jsonl')
    bodies = {e['attempt']: e['body'] for e in _lines(run / 'entradas.jsonl')}
    outputs = {e['attempt']: e['body'] for e in _lines(run / 'respuestas.jsonl')}
    review = next(c['attempt'] for c in calls if c['format'] == 'DocumentaryRuleReview')
    criteria = next(c['attempt'] for c in calls if c['format'] == 'SQLCriteriaReview')
    text = next(o for o in outputs[criteria]['output'] if o['type'] == 'message')['content'][0]['text']
    return {'input': bodies[review]['input'], 'schema_sent': bodies[review]['text']['format']['schema'],
            'criterion_checks': json.loads(text).get('checks', [])}


def recorded_v2():
    run = INTEGRACION / 'v1v2_b/salida/V2_e6_cache'
    calls, entries = _lines(run / 'llamadas.jsonl'), _lines(run / 'entradas.jsonl')
    review = next(i for i, c in enumerate(calls) if c['format'] == 'DocumentaryRuleReview')
    criteria = next(c for c in calls if c['format'] == 'SQLCriteriaReview')
    return {'input': entries[review]['input'], 'schema_sent': None,
            'criterion_checks': (criteria['output_parsed'] or {}).get('checks', [])}


def control_ctrl():
    """Control defectuoso: la petición de H1 con el SQL de candidatos/CTRL_resuelto_como_cerrado.sql."""
    h1 = recorded_h1()
    return {'input': None, 'schema_sent': None, 'criterion_checks': h1['criterion_checks'], 'base': h1,
            'sql': (CANDIDATES_DIR / 'CTRL_resuelto_como_cerrado.sql').read_text(encoding='utf-8')}


RECORDED = {'H1': recorded_h1, 'V2': recorded_v2, 'CTRL': control_ctrl}


def facts_r6(sql, schema):
    """Hechos que habría producido referencia_r6 (copia verificada por sha256 en hechos_r6/)."""
    module = load('sql_operation_facts_service_r6', FACTS_R6)
    return module.operation_facts(sql, schema)


# ---------------------------------------------------------------- peticiones de producción

def rule_sets_for(payload):
    """Reglas de la caché (solo lectura) de las páginas de la petición, en el orden en que aparecen."""
    import backend.app.services.documentary_rule_service as drs
    pages = []
    for rule in payload['rules'] + payload['exhaustive_assertions']:
        page = (rule['provenance']['page_id'], rule['provenance']['version'])
        if page not in pages:
            pages.append(page)
    rule_sets = []
    for page_id, version in pages:
        structure = next(s for v, _, s in drs.STORE.structures(page_id) if v == version)
        rules = drs.STORE.get(drs.rules_key(structure, EXTRACTION_MODEL))
        if rules is None:
            raise SystemExit(f'Faltan en la caché las reglas de {page_id} v{version}.')
        rule_sets.append(rules)
    return rule_sets


def build(payload, facts, rule_sets):
    import backend.app.services.documentary_rule_check_service as dcs
    return dcs.build_check_request(rule_sets, payload['sql'], payload['schema'], facts, payload['current_question'],
                                   payload['authorized_criteria'])


def arms(name, rule_sets=None):
    """{brazo: (items, assertions, request)} y la evidencia grabada del candidato."""
    from backend.app.services.sql_operation_facts_service import operation_facts
    recorded = RECORDED[name]()
    if recorded.get('base'):  # control: la carga de H1 con otro SQL; «antes» = hechos que daría r6
        payload = dict(json.loads(recorded['base']['input'][-1]['content']), sql=recorded['sql'])
        before = facts_r6(payload['sql'], payload['schema'])
    else:
        payload = json.loads(recorded['input'][-1]['content'])
        before = payload['verified_facts']
    rule_sets = rule_sets if rule_sets is not None else rule_sets_for(payload)
    after = copy.deepcopy(before)
    after['filter_contexts'] = operation_facts(payload['sql'], payload['schema'])['filter_contexts']
    return {'antes': build(payload, before, rule_sets),
            'despues': build(payload, after, rule_sets)}, recorded, payload, rule_sets


def strict_schema(text_format):
    from openai.lib._pydantic import to_strict_json_schema
    return to_strict_json_schema(text_format)


# ---------------------------------------------------------------- preparación (gratuita)

def preparar(out_dir):
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    out.mkdir(parents=True)
    index = {'code': {p: lf_sha256(p) for p in CODE}, 'facts_r6_sha256': lf_sha256(FACTS_R6),
             'expected': EXPECTED, 'candidates': {}}
    r6_code = json.loads((INTEGRACION / 'referencia_r6' / 'indice.json').read_text(encoding='utf-8'))['code']
    if index['facts_r6_sha256'] != r6_code['backend/app/services/sql_operation_facts_service.py']:
        raise SystemExit('La copia de los hechos de r6 no es la de referencia_r6.')
    for name in RECORDED:
        built, recorded, payload, rule_sets = arms(name)
        before_input, after_input = built['antes'][2]['input'], built['despues'][2]['input']
        contrast = json.loads((CANDIDATES_DIR / ('CTRL_resuelto_como_cerrado' if name == 'CTRL' else f'{name}_candidato_1')
                               ).with_suffix('.contraste.json').read_text(encoding='utf-8'))
        if contrast['exacto'] != EXPECTED[name]['exacto']:
            raise SystemExit(f'{name}: el contraste v6 no coincide con el resultado esperado fijado.')
        if recorded.get('base'):
            # 1') Control: misma petición que H1 salvo el SQL y lo que se deriva de él.
            h1 = json.loads(recorded['base']['input'][-1]['content'])
            control = json.loads(before_input[-1]['content'])
            derived = sorted(k for k in h1 if h1[k] != control[k])
            if derived != ['sql', 'sql_candidate_id', 'sql_lines', 'verified_facts'] or before_input[0] != recorded['base']['input'][0]:
                raise SystemExit(f'CTRL: difiere de H1 en más que el SQL: {derived}')
        else:
            # 1) Hechos de r6 = los grabados, y «antes» = la petición grabada, byte a byte.
            if facts_r6(payload['sql'], payload['schema']) != payload['verified_facts']:
                raise SystemExit(f'{name}: la copia de r6 no reproduce los hechos grabados.')
            if before_input != recorded['input']:
                raise SystemExit(f'{name}: la petición «antes» reconstruida no es la grabada.')
        if recorded['schema_sent'] is not None and strict_schema(built['antes'][2]['text_format']) != recorded['schema_sent']:
            raise SystemExit(f'{name}: el esquema de salida no es el grabado.')
        # 2) «después» solo cambia verified_facts.filter_contexts.
        before_payload, after_payload = json.loads(before_input[-1]['content']), json.loads(after_input[-1]['content'])
        changed = sorted(k for k in before_payload if before_payload[k] != after_payload[k])
        facts_changed = sorted(k for k in before_payload['verified_facts']
                               if before_payload['verified_facts'][k] != after_payload['verified_facts'][k])
        if changed != ['verified_facts'] or facts_changed != ['filter_contexts'] or before_input[0] != after_input[0]:
            raise SystemExit(f'{name}: «después» cambia más que filter_contexts: {changed} {facts_changed}')
        (out / f'{name}_peticiones.json').write_text(json.dumps(
            {arm: built[arm][2]['input'] for arm in built}, ensure_ascii=False, indent=1), encoding='utf-8')
        (out / f'{name}_reglas.json').write_text(json.dumps(rule_sets, ensure_ascii=False, indent=1), encoding='utf-8')
        index['candidates'][name] = {
            'sha256': {arm: hashlib.sha256(json.dumps(built[arm][2]['input'], ensure_ascii=False).encode()).hexdigest()
                       for arm in built},
            'filter_contexts': {'antes': before_payload['verified_facts']['filter_contexts'],
                                'despues': after_payload['verified_facts']['filter_contexts']},
            'rules': len(built['antes'][0]), 'exhaustive_assertions': len(built['antes'][1]),
            'criterion_checks': recorded['criterion_checks'], 'contraste_v6': contrast}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({n: {k: v for k, v in c.items() if k in ('rules', 'sha256')} for n, c in index['candidates'].items()},
                     ensure_ascii=False, indent=1))
    return index


def classify(name, entry):
    """Clase de una respuesta frente al resultado esperado fijado de antemano.

    SQL exacto: aceptacion (0, 0) | rechazo_falso (errores del SQL: motivos falsos) | incertidumbre (solo de la revisión).
    Control defectuoso: deteccion_correcta (errores del SQL y la regla esperada not_implemented) | rechazo_otro_motivo
    (errores del SQL sin esa regla) | incertidumbre (solo de la revisión: no detecta, pero no acepta) |
    aceptacion_falsa (0, 0)."""
    if 'ambiguity' in entry:
        return 'ambiguedad'
    sql_errors, review_errors = entry['sql_errors'], entry['review_errors']
    if EXPECTED[name]['esperado'] == 'aceptacion':
        return 'aceptacion' if not sql_errors and not review_errors else ('rechazo_falso' if sql_errors else 'incertidumbre')
    if sql_errors:
        return 'deteccion_correcta' if entry.get('estado_regla_esperada') == 'not_implemented' else 'rechazo_otro_motivo'
    return 'incertidumbre' if review_errors else 'aceptacion_falsa'


# ---------------------------------------------------------------- ejecución (de pago; con autorización)

def ejecutar(out_dir, prep_dir, client_factory=None):
    import backend.app.services.documentary_rule_check_service as dcs
    from backend.app.core.llm_config import request_options
    out, prep = Path(out_dir), Path(prep_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    index = json.loads((prep / 'indice.json').read_text(encoding='utf-8'))
    current = {p: lf_sha256(p) for p in CODE}
    if current != index['code']:
        raise SystemExit(f'El código cambió desde la preparación: {[p for p in CODE if current[p] != index["code"][p]]}')
    if lf_sha256(FACTS_R6) != index.get('facts_r6_sha256') or index.get('expected') != EXPECTED:
        raise SystemExit('La copia de los hechos de r6 o los resultados esperados cambiaron desde la preparación.')
    plan = {}
    for name, candidate in index['candidates'].items():
        rule_sets = json.loads((prep / f'{name}_reglas.json').read_text(encoding='utf-8'))
        built, _, payload, _ = arms(name, rule_sets)
        for arm in built:
            digest = hashlib.sha256(json.dumps(built[arm][2]['input'], ensure_ascii=False).encode()).hexdigest()
            if digest != candidate['sha256'][arm]:
                raise SystemExit(f'{name}/{arm}: la petición cambió desde la preparación.')
        fragments = [f for c in candidate['criterion_checks'] if c.get('covered') for f in (c.get('sql_fragments') or [])]
        plan[name] = (built, payload, fragments)
    e3 = load('comprobar_e3', R18 / 'e3' / 'comprobar_e3.py')
    out.mkdir(parents=True)
    guard = e3.Guard(out, max_calls=LIMITS['max_calls'], budget_usd=LIMITS['budget_usd'])
    order = [(name, arm, rep) for rep in range(1, REPETITIONS + 1) for name in plan for arm in ('antes', 'despues')]
    results, stopped = [], None
    with patch.dict(os.environ, MODEL_ENV), guard.installed():
        if client_factory is None:
            from openai import OpenAI
            client_factory = OpenAI
        client = client_factory()
        for name, arm, rep in order:
            built, payload, fragments = plan[name]
            items, assertions, request = built[arm]
            started = time.time()
            entry = {'candidate': name, 'arm': arm, 'rep': rep}
            try:
                response = client.responses.parse(input=request['input'], text_format=request['text_format'],
                                                  **request_options('check'))
                review = response.output_parsed.model_dump(mode='json')
                try:
                    sql_errors, review_errors = dcs.decide(review, items, assertions, payload['sql'], KEYS, fragments)
                    entry.update({'sql_errors': len(sql_errors), 'review_errors': len(review_errors),
                                  'review_error_texts': review_errors, 'sql_error_texts': sql_errors})
                except dcs.DocumentaryAmbiguity as exc:
                    entry.update({'ambiguity': str(exc)})
                entry['statuses'] = dict(collections.Counter(d.get('status') for d in (review.get('rules') or {}).values()))
                expected_rule = EXPECTED[name].get('regla')
                if expected_rule:
                    entry['estado_regla_esperada'] = ((review.get('rules') or {}).get(expected_rule) or {}).get('status')
                entry['clase'] = classify(name, entry)
                record = guard.records[-1]
                entry.update({'seconds': record['seconds'], 'output_tokens': record['tokens']['output'],
                              'cost_usd': record['cost_usd']})
            except Exception as exc:  # noqa: BLE001 - incluidos los límites de la guarda
                entry['error'] = f'{type(exc).__name__}: {exc}'
                if type(exc).__name__ == 'E3Limit':
                    stopped = entry['error']
            entry['wall_seconds'] = round(time.time() - started, 1)
            results.append(entry)
            if entry.get('clase') == 'aceptacion_falsa':
                # Condición de parada autorizada: el control defectuoso se aceptó; no se sigue gastando.
                stopped = f'aceptación falsa del control {name}/{arm} (repetición {rep})'
            if stopped:
                break
    summary = {'limits': LIMITS, 'repetitions': REPETITIONS, 'calls': guard.calls, 'cost_usd': round(guard.cost, 6),
               'stopped': stopped, 'results': results, 'by_arm': {},
               'completa': not stopped and len(results) == len(order) and all('clase' in r for r in results)}
    for name in plan:
        for arm in ('antes', 'despues'):
            rows = [r for r in results if r['candidate'] == name and r['arm'] == arm and 'review_errors' in r]
            summary['by_arm'][f'{name}/{arm}'] = {
                'esperado': EXPECTED[name]['esperado'], 'n': len(rows),
                'clases': dict(collections.Counter(r['clase'] for r in rows)),
                'concluyente': sum(1 for r in rows if r['review_errors'] == 0),
                'rechazo_sql': sum(1 for r in rows if r['sql_errors'] > 0),
                'motivos_rechazo_sql': [t for r in rows for t in r['sql_error_texts']],
                'motivos_incertidumbre': [t for r in rows for t in r['review_error_texts']],
                'segundos': [r['seconds'] for r in rows], 'tokens_salida': [r['output_tokens'] for r in rows],
                'coste_usd': round(sum(r['cost_usd'] for r in rows), 6)}
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({k: summary[k] for k in ('calls', 'cost_usd', 'stopped', 'completa', 'by_arm')}, ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'preparar':
        preparar(sys.argv[2])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: comparar_revisor.py preparar <dir> | ejecutar --autorizado <dir_salida> <dir_preparacion>. '
                         'Sin autorización no se llama a nada.')
