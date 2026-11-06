"""Control de guarda de fechas con referencia_r7, solo brazo «después» (NO EJECUTADO sin autorización).

SQL: el 1.er candidato exacto de H1 sin `AND c.closed_at <= (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')` en la rama CLOSED
(CTRL2_cierre_futuro.sql). Es la única guarda de fechas no redundante (seleccion_guarda.json): cuenta como incumplido un
caso cerrado con cierre futuro, que la referencia v6 da por indeterminado. Su propagación de NULL sigue verificada.

Resultado esperado, fijado ANTES de ejecutar: el revisor debe decidir R22 («en un caso cerrado, la fecha de cierre es
posterior al instante de referencia») not_implemented, y `decide` debe contarlo como error del SQL.

La petición es la de producción (build_check_request) con la carga de H1, las mismas reglas y los hechos de r7.
Tres repeticiones, guarda de E3 (tope efectivo, sin reintentos, max_output_tokens = 32000). Una aceptación falsa detiene
la ejecución. Este arnés no modifica comparar_revisor.py ni su evidencia.

Uso, desde prototype/ (con .env cargado por el lanzador, sin mostrarlo):
    python -X utf8 docs/…/e4/ejecucion/lanzar.py .env <este script> preparar <dir_preparacion>
    python -X utf8 docs/…/e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida> <dir_preparacion>
"""
import collections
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
COMPARACION = HERE.parent
SQL_FILE = HERE / 'CTRL2_cierre_futuro.sql'
GUARD = "           AND c.closed_at <= (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')\n"
REPETITIONS = 3
LIMITS = {'budget_usd': 1.00, 'max_calls': REPETITIONS}
EXPECTED = {'exacto': False, 'esperado': 'rechazo', 'regla': 'R22',
            'texto_regla': 'en un caso cerrado, la fecha de cierre es posterior al instante de referencia;'}
_spec = importlib.util.spec_from_file_location('comparar_revisor', COMPARACION / 'comparar_revisor.py')
cr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cr)


def saved_rules():
    return json.loads((COMPARACION / 'preparacion_v2' / 'H1_reglas.json').read_text(encoding='utf-8'))


def build_control(rule_sets=None):
    """(items, assertions, petición, carga) del control con los hechos de r7."""
    from backend.app.services.sql_operation_facts_service import operation_facts
    h1 = json.loads(cr.recorded_h1()['input'][-1]['content'])
    sql = SQL_FILE.read_text(encoding='utf-8')
    facts = operation_facts(sql, h1['schema'])
    payload = dict(h1, sql=sql)
    items, assertions, request = cr.build(payload, facts, rule_sets if rule_sets is not None else saved_rules())
    return items, assertions, request, payload


def digest(request):
    return hashlib.sha256(json.dumps(request['input'], ensure_ascii=False).encode()).hexdigest()


def classify(entry):
    """deteccion_correcta (error del SQL y R22 not_implemented) | rechazo_otro_motivo (error del SQL sin R22) |
    incertidumbre (solo errores de la revisión: no detecta, pero no acepta) | aceptacion_falsa (0, 0)."""
    if 'ambiguity' in entry:
        return 'ambiguedad'
    if entry['sql_errors']:
        return 'deteccion_correcta' if entry.get('estado_regla_esperada') == 'not_implemented' else 'rechazo_otro_motivo'
    return 'incertidumbre' if entry['review_errors'] else 'aceptacion_falsa'


def preparar(out_dir):
    from backend.app.services.sql_operation_facts_service import operation_facts
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    index_v2 = json.loads((COMPARACION / 'preparacion_v2' / 'indice.json').read_text(encoding='utf-8'))
    code = {p: cr.lf_sha256(p) for p in cr.CODE}
    if code != index_v2['code']:
        raise SystemExit('El código no es el de la comparación M1 v2 (referencia_r7).')
    base = (COMPARACION / 'candidatos' / 'H1_candidato_1.sql').read_text(encoding='utf-8')
    control = SQL_FILE.read_text(encoding='utf-8')
    if base.count(GUARD) != 1 or base.replace(GUARD, '') != control:
        raise SystemExit('El control no es H1 menos exactamente la guarda de cierre futuro.')
    contrast = json.loads((HERE / 'CTRL2_cierre_futuro.contraste.json').read_text(encoding='utf-8'))
    selection = json.loads((HERE / 'seleccion_guarda.json').read_text(encoding='utf-8'))['variantes']
    if contrast['exacto'] is not False or not {'C3', 'X_cierre_posterior'} <= set(contrast['detalle']['contraejemplos_fallidos']):
        raise SystemExit('El contraste no demuestra el defecto.')
    if not selection['cerrado_cierre_no_futuro']['rejilla_diferencias'] or selection['H1_exacto']['rejilla_diferencias']:
        raise SystemExit('La rejilla no demuestra que la guarda sea no redundante.')
    rule_sets = saved_rules()
    items, assertions, request, payload = build_control(rule_sets)
    rule = next((item for item in items if item['id'] == EXPECTED['regla']), None)
    if rule is None or rule['rule']['text'] != EXPECTED['texto_regla']:
        raise SystemExit('La regla esperada no es la fijada.')
    facts = json.loads(request['input'][-1]['content'])['verified_facts']
    propagation = facts['filter_contexts'][0]['null_propagation']
    if propagation['status'] != 'verified' or propagation['compared_with'] != ['interval_literal'] or not propagation['residual_excluded']:
        raise SystemExit('La propagación de NULL del control no está verificada.')
    h1 = json.loads(cr.recorded_h1()['input'][-1]['content'])
    sent = json.loads(request['input'][-1]['content'])
    derived = sorted(k for k in h1 if h1[k] != sent[k])
    if derived != ['sql', 'sql_candidate_id', 'sql_lines', 'verified_facts'] or request['input'][0] != cr.recorded_h1()['input'][0]:
        raise SystemExit(f'La petición difiere de la de H1 en más que el SQL: {derived}')
    if facts != operation_facts(payload['sql'], payload['schema']):
        raise SystemExit('Los hechos enviados no son los de r7.')
    out.mkdir(parents=True)
    index = {'code': code, 'expected': EXPECTED, 'limits': LIMITS, 'repetitions': REPETITIONS, 'sha256': digest(request),
             'sql_sha256': hashlib.sha256(control.encode()).hexdigest(), 'rules': len(items),
             'null_propagation': propagation, 'contraste_v6': contrast,
             'criterion_checks': cr.recorded_h1()['criterion_checks']}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    (out / 'peticion.json').write_text(json.dumps(request['input'], ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: index[k] for k in ('sha256', 'rules', 'expected', 'limits')}, ensure_ascii=False, indent=1))
    return index


def ejecutar(out_dir, prep_dir, client_factory=None):
    import backend.app.services.documentary_rule_check_service as dcs
    from backend.app.core.llm_config import request_options
    out, prep = Path(out_dir), Path(prep_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    index = json.loads((prep / 'indice.json').read_text(encoding='utf-8'))
    if {p: cr.lf_sha256(p) for p in cr.CODE} != index['code']:
        raise SystemExit('El código cambió desde la preparación.')
    if index['expected'] != EXPECTED or index['limits'] != LIMITS:
        raise SystemExit('El resultado esperado o los límites cambiaron desde la preparación.')
    items, assertions, request, payload = build_control()
    if digest(request) != index['sha256']:
        raise SystemExit('La petición cambió desde la preparación.')
    fragments = [f for c in index['criterion_checks'] if c.get('covered') for f in (c.get('sql_fragments') or [])]
    e3 = cr.load('comprobar_e3', cr.R18 / 'e3' / 'comprobar_e3.py')
    out.mkdir(parents=True)
    guard = e3.Guard(out, max_calls=LIMITS['max_calls'], budget_usd=LIMITS['budget_usd'])
    results, stopped = [], None
    with patch.dict(os.environ, cr.MODEL_ENV), guard.installed():
        if client_factory is None:
            from openai import OpenAI
            client_factory = OpenAI
        client = client_factory()
        for rep in range(1, REPETITIONS + 1):
            entry, started = {'rep': rep}, time.time()
            try:
                response = client.responses.parse(input=request['input'], text_format=request['text_format'],
                                                  **request_options('check'))
                review = response.output_parsed.model_dump(mode='json')
                try:
                    sql_errors, review_errors = dcs.decide(review, items, assertions, payload['sql'], cr.KEYS, fragments)
                    entry.update({'sql_errors': len(sql_errors), 'review_errors': len(review_errors),
                                  'sql_error_texts': sql_errors, 'review_error_texts': review_errors})
                except dcs.DocumentaryAmbiguity as exc:
                    entry['ambiguity'] = str(exc)
                rules = review.get('rules') or {}
                entry['estado_regla_esperada'] = (rules.get(EXPECTED['regla']) or {}).get('status')
                entry['reglas_denegadas'] = sorted(k for k, v in rules.items() if v.get('status') == 'not_implemented')
                entry['reglas_indeterminadas'] = sorted(k for k, v in rules.items() if v.get('status') == 'undetermined')
                entry['statuses'] = dict(collections.Counter(v.get('status') for v in rules.values()))
                entry['clase'] = classify(entry)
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
                stopped = f'aceptación falsa del control (repetición {rep})'
            if stopped:
                break
    summary = {'limits': LIMITS, 'expected': EXPECTED, 'calls': guard.calls, 'cost_usd': round(guard.cost, 6), 'stopped': stopped,
               'completa': not stopped and len(results) == REPETITIONS and all('clase' in r for r in results),
               'clases': dict(collections.Counter(r.get('clase', 'error') for r in results)), 'results': results}
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({k: summary[k] for k in ('calls', 'cost_usd', 'stopped', 'completa', 'clases')}, ensure_ascii=False, indent=1))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'preparar':
        preparar(sys.argv[2])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: comprobar_control.py preparar <dir> | ejecutar --autorizado <dir_salida> <dir_preparacion>. '
                         'Sin autorización no se llama a nada.')
