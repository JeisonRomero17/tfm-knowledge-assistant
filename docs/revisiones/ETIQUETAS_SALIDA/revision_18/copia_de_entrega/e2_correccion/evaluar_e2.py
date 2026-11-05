"""Evaluador E2 (sin red ni LLM): clasifica una comprobación por regla frente a criterios_e2.json.

La decisión es la de producción (documentary_rule_check_service.decide): qué es error del SQL y qué es error de
la revisión. Este evaluador solo atribuye cada error del SQL a las unidades de la página que contiene la regla
negada (los ids de regla de una extracción automática varían) y asigna la categoría de la ejecución. Solo
cuentan como defecto o consecuencia las unidades de la página del SLA (PAGE): producción envía también las
reglas de las demás páginas de la evidencia, y negar una de ellas es un motivo falso. Los
criterios son datos de evaluación: no entran en la petición al revisor.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CRITERIA_PATH = HERE / 'criterios_e2.json'
NEGATION = 'Condición documental no implementada'
EXTRA = 'Exclusión no prevista por una lista exhaustiva'
PAGE = '524330'


def load_criteria():
    return json.loads(CRITERIA_PATH.read_text(encoding='utf-8'))


def has_defect(spec):
    return bool(spec['defect_units']) or spec['exhaustive'] == 'detects'


def negations(review, items, sql):
    """Negaciones que decide trata como error del SQL: not_implemented con referencias resolubles y motivo."""
    from backend.app.services.documentary_rule_check_service import _resolve
    decisions = (review or {}).get('rules') or {}
    out = []
    for item in items:
        decision = decisions.get(item['id']) or {}
        if decision.get('status') != 'not_implemented':
            continue
        _, error = _resolve(decision.get('sql_lines') or [], sql)
        if not error and (decision.get('reason') or '').strip():
            out.append({'id': item['id'], 'page': str(item['page']), 'rule': item['rule']['id'],
                        'units': item['rule']['units'],
                        'kind': item['rule']['kind'], 'reason': decision['reason'].strip()})
    return out


def classify(review, items, assertions, sql, keys, spec, user_fragments=()):
    from backend.app.services.documentary_rule_check_service import decide
    sql_errors, review_errors = decide(review, items, assertions, sql, keys, user_fragments)
    defect, consequence = set(spec['defect_units']), set(spec['consequence_units'])
    attributed = []
    for negation in negations(review, items, sql):
        units = set(negation['units']) if negation['page'] == PAGE else set()
        role = 'defecto' if units & defect else 'consecuencia' if units & consequence else 'motivo_falso'
        attributed.append({**negation, 'role': role})
    extra = [error for error in sql_errors if error.startswith(EXTRA)]
    exhaustive_role = {'detects': 'defecto', 'admitted': 'consecuencia'}.get(spec['exhaustive'], 'motivo_falso')
    attributed += [{'id': 'exhaustividad', 'role': exhaustive_role, 'reason': error} for error in extra]
    false = [a for a in attributed if a['role'] == 'motivo_falso']
    detected = any(a['role'] == 'defecto' for a in attributed)
    accepted = not sql_errors and not review_errors
    if has_defect(spec):
        if accepted:
            category = 'aceptacion_falsa'
        elif false:
            category = 'motivo_falso'
        elif review_errors:
            category = 'revision_no_concluyente'
        elif detected:
            category = 'defecto_detectado'
        else:
            category = 'defecto_no_detectado'
    else:
        category = ('aceptacion_correcta' if accepted else 'motivo_falso' if false else
                    'revision_no_concluyente' if review_errors else 'motivo_falso')
    passes = category in ('aceptacion_correcta', 'defecto_detectado')
    return {'category': category, 'passes': passes, 'accepted': accepted, 'sql_errors': sql_errors,
            'review_errors': review_errors, 'attributed': attributed,
            'flags': {'motivo_falso': bool(false), 'revision_no_concluyente': bool(review_errors),
                      'exhaustividad_detecta': any(a['id'] == 'exhaustividad' and a['role'] == 'defecto'
                                                  for a in attributed)}}
