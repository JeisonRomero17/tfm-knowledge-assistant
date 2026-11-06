"""Solo lectura, sin LLM ni base: análisis por ejecución de una medición de E6 grabada por validar_http.py.

Por ejecución: total de la petición, LLM secuencial (las llamadas no se solapan; las etapas [PERF] anidadas no se suman),
llamadas, coste con uso y reserva imputada, tiempos por fase, 2.º intento y su coste, forma del 1.er SQL revisado, su
null_propagation y el resultado de cada comprobación por regla.

M1 solo se puede evaluar en ejecuciones cuyo 1.er candidato tiene la forma `CASE … > INTERVAL`: una forma booleana ya se
aceptaba antes de M1. Por eso `m1_evaluable` se informa aparte.

Uso, desde prototype/: python -X utf8 <este script> <dir_salida> [turno …]
"""
import json
import re
import sys
from pathlib import Path

PHASE = {'QueryPlan': 'planificador', 'ScopeReview': 'planificador', 'SQLFragmentCorrection': 'planificador',
         'AnalysisChange': 'estado', 'AnalysisStateReview': 'estado', 'SameSelectionStateReview': 'estado',
         'DocumentaryPredicates': 'predicados', 'AuthorizedOutputPlan': 'plan_salida', 'RuleExtraction': 'extraccion_reglas',
         'SQLCriteriaReview': 'revision_criterios', 'SQLOperationReview': 'revision_operacion',
         'DocumentaryRuleReview': 'comprobacion_reglas', 'SynthesisGeneration': 'sintesis'}
SECOND_ATTEMPT = ('revision_criterios', 'revision_operacion', 'comprobacion_reglas', 'reparacion_sql')


def lines(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines()]


def shape(sql):
    text = ' '.join(sql.split())
    if re.search(r"END\s*\)?\s*(>|>=|<|<=)\s*INTERVAL", text, re.I):
        return 'CASE … > INTERVAL'
    return 'otra forma'


def analyze_turn(run_dir, turn):
    turn_dir = Path(run_dir) / turn
    calls = [c for c in lines(turn_dir / 'llamadas.jsonl') if c.get('sent')]
    bodies = {e['attempt']: e['body'] for e in lines(Path(run_dir) / 'registro' / 'entradas.jsonl')}
    log = (turn_dir / 'log.txt').read_text(encoding='utf-8', errors='replace').splitlines()
    total = next((json.loads(l[7:])['ms'] / 1000 for l in reversed(log)
                  if l.startswith('[PERF] ') and '"request.total"' in l), None)
    attempt, generated, phases, reviews = 1, False, {}, []
    for call in calls:
        name = call.get('format') or ''
        is_generation = name.endswith('SQLGenerationResult') or 'Repair' in name
        if is_generation:
            attempt = 2 if generated else 1
            generated = True
        phase = ('reparacion_sql' if attempt == 2 else 'generacion_sql') if is_generation else PHASE.get(name, name)
        key = f'{phase}#2' if attempt == 2 and phase in SECOND_ATTEMPT else phase
        entry = phases.setdefault(key, {'n': 0, 'segundos': 0.0, 'usd': 0.0, 'tokens_salida': 0})
        usage = call.get('usage') or {}
        entry['n'] += 1
        entry['segundos'] = round(entry['segundos'] + (call.get('seconds') or 0), 2)
        entry['usd'] = round(entry['usd'] + (call.get('cost_usd') or 0), 6)
        entry['tokens_salida'] += usage.get('output_tokens') or 0
        if name == 'DocumentaryRuleReview':
            payload = json.loads(bodies[call['attempt']]['input'][-1]['content'])
            contexts = payload['verified_facts'].get('filter_contexts') or []
            reviews.append({'forma': shape(payload['sql']),
                            'null_propagation': [c['null_propagation']['status'] for c in contexts]})
    checks = [json.loads(l.split('] ', 1)[1]) for l in log if l.startswith('[SQL DOCUMENTARY RULE CHECK] ')]
    for review, check in zip(reviews, checks):
        review.update({'review_errors': check['review_errors'], 'sql_errors': check['sql_errors'], 'reglas': check['rules']})
    second = {k: v for k, v in phases.items() if k.endswith('#2')}
    llm = sum(c.get('seconds') or 0 for c in calls)
    return {
        'total_s': round(total, 1) if total is not None else None, 'llm_s': round(llm, 1),
        'fuera_llm_s': round(total - llm, 1) if total is not None else None, 'intentos_http': len(calls),
        'reintentos_sdk': sum(1 for c in calls if c.get('retry_count') not in (None, '0')),
        'usd_con_uso': round(sum(c['cost_usd'] for c in calls if c.get('cost_basis') == 'usage'), 6),
        'usd_reserva': round(sum(c['cost_usd'] for c in calls if c.get('cost_basis') == 'peor caso'), 6),
        'segundo_intento': bool(second), 'segundo_intento_s': round(sum(v['segundos'] for v in second.values()), 1),
        'segundo_intento_usd': round(sum(v['usd'] for v in second.values()), 6),
        'extraccion_reglas': phases.get('extraccion_reglas', {}).get('n', 0),
        'correccion_fragmentos': phases.get('planificador', {}).get('n', 0) > 1,
        'comprobaciones': reviews, 'm1_evaluable': bool(reviews) and reviews[0]['forma'] == 'CASE … > INTERVAL',
        'fases': phases}


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit('Uso: analizar_medicion.py <dir_salida> [turno …]')
    run_dir = Path(sys.argv[1])
    turns = sys.argv[2:] or sorted(p.name for p in run_dir.iterdir() if p.name.startswith('E6_'))
    report = {turn: analyze_turn(run_dir, turn) for turn in turns}
    print(json.dumps(report, ensure_ascii=False, indent=1))
