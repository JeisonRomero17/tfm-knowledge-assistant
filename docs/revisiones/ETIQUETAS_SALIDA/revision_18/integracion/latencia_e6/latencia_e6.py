"""Solo lectura: latencia de las ejecuciones grabadas de E6 (llamadas secuenciales, etapas, tokens y coste)."""
import json
import re
from pathlib import Path

B = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18')
RUNS = {
    'E3a (e3/ejecucion_2)': B / 'e3/ejecucion_2/salida/e3a',
    'V1 (v1v2_b)': B / 'integracion/v1v2_b/salida/V1_e6_extraccion',
    'V2 (v1v2_b)': B / 'integracion/v1v2_b/salida/V2_e6_cache',
    'H1 (HTTP r5)': B / 'integracion/validacion_http/salida/H1_e6',
}
PHASE = {'QueryPlan': 'planificador', 'ScopeReview': 'planificador', 'AnalysisChange': 'estado',
         'AnalysisStateReview': 'estado', 'DocumentaryPredicates': 'predicados', 'AuthorizedOutputPlan': 'plan_salida',
         'RuleExtraction': 'extraccion_reglas', 'SQLCriteriaReview': 'revision_criterios',
         'SQLOperationReview': 'revision_operacion', 'DocumentaryRuleReview': 'comprobacion_reglas',
         'SynthesisGeneration': 'sintesis'}


def calls(run):
    out = []
    for line in (run / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines():
        r = json.loads(line)
        if r.get('sent') is False:
            continue
        u = r.get('usage') or {}
        t = r.get('tokens') or {}
        tok = {'in': t.get('input', u.get('input_tokens', 0)),
               'cached': t.get('cached_input', (u.get('input_tokens_details') or {}).get('cached_tokens', 0)),
               'out': t.get('output', u.get('output_tokens', 0)),
               'reasoning': t.get('reasoning', (u.get('output_tokens_details') or {}).get('reasoning_tokens', 0))}
        out.append({'format': r['format'], 'model': r['model'], 'seconds': r.get('seconds') or 0,
                    'cost': r.get('cost_usd') or 0, **tok})
    return out


def attempt_of(seq):
    """1 = primer candidato SQL; 2 = tras la reparación (desde la 2.ª generación o la reparación explícita)."""
    attempt, seen_generation, labelled = 1, False, []
    for c in seq:
        f = c['format']
        if f.endswith('SQLGenerationResult') or f.startswith('Explicit') or 'Repair' in f:
            if seen_generation:
                attempt = 2
            seen_generation = True
        phase = PHASE.get(f) or ('generacion_sql' if attempt == 1 else 'reparacion_sql')
        if f.endswith('SQLGenerationResult') or 'Repair' in f:
            phase = 'generacion_sql' if attempt == 1 else 'reparacion_sql'
        labelled.append({**c, 'attempt': attempt if phase not in ('planificador', 'estado', 'predicados',
                                                                     'plan_salida', 'sintesis') else 0,
                         'phase': phase})
    return labelled


def perf(run):
    stages = {}
    for line in (run / 'log.txt').read_text(encoding='utf-8', errors='replace').splitlines():
        if line.startswith('[PERF] '):
            d = json.loads(line[7:])
            stages.setdefault(d['stage'], []).append(round(d['ms'] / 1000, 1))
    return stages


def checks(run):
    return [json.loads(l.split('] ', 1)[1]) for l in (run / 'log.txt').read_text(encoding='utf-8', errors='replace').splitlines()
            if l.startswith('[SQL DOCUMENTARY RULE CHECK] ')]


report = {}
for name, run in RUNS.items():
    seq = attempt_of(calls(run))
    by_phase = {}
    for c in seq:
        key = c['phase'] + (f"#{c['attempt']}" if c['attempt'] else '')
        agg = by_phase.setdefault(key, {'n': 0, 's': 0.0, 'usd': 0.0, 'in': 0, 'cached': 0, 'out': 0, 'reasoning': 0,
                                        'model': c['model']})
        agg['n'] += 1; agg['s'] += c['seconds']; agg['usd'] += c['cost']
        for k in ('in', 'cached', 'out', 'reasoning'):
            agg[k] += c[k] or 0
    st = perf(run)
    total = (st.get('request.total') or [None])[-1]
    llm = sum(c['seconds'] for c in seq)
    second = [c for c in seq if c['attempt'] == 2]
    report[name] = {'total_s': total, 'llm_s': round(llm, 1), 'calls': len(seq), 'usd': round(sum(c['cost'] for c in seq), 4),
                    'reparacion': bool(second), 'coste_intento_2_s': round(sum(c['seconds'] for c in second), 1),
                    'coste_intento_2_usd': round(sum(c['cost'] for c in second), 4),
                    'comprobaciones': [(c.get('review_errors'), c.get('sql_errors')) for c in checks(run)],
                    'fases': {k: {**v, 's': round(v['s'], 1), 'usd': round(v['usd'], 4)} for k, v in by_phase.items()},
                    'perf': {k: v for k, v in st.items() if k in ('request.total', 'sql.generate', 'sql.operation_review',
                                                                 'sql.semantic_review_total', 'sql.checked_attempt',
                                                                 'sql.repair', 'state.resolve_total', 'sql.output_plan',
                                                                 'sql.predicate_review')}}

# Ejecución manual 2 (r5): solo etapas [PERF] del servidor (sin registro de llamadas).
log2 = (B / 'integracion/prueba_frontend/ejecucion_2/servidor_8001_utf8.log').read_text(encoding='utf-8').splitlines()
st2 = {}
for line in log2:
    if line.startswith('[PERF] ') and '38388ba8b05c' in line:
        d = json.loads(line[7:])
        st2.setdefault(d['stage'], []).append(round(d['ms'] / 1000, 1))
other = {}
for line in log2:
    m = re.match(r'\[(ORCH|PLANNER|CATALOG)\] (.*?)(\d+\.\d+)s', line)
report['Manual 2 (r5, solo etapas)'] = {'perf': st2}
print(json.dumps(report, ensure_ascii=False, indent=1))
