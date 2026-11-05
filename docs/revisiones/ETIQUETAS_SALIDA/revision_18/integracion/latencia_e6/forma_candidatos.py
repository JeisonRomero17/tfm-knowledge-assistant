"""Solo lectura: forma de cada candidato SQL revisado por la comprobación por regla y su filter_contexts."""
import json
import re
from pathlib import Path

B = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18')
RUNS = {
    'E3a': (B / 'e3/ejecucion_2/salida/e3a', 'guard'),
    'V1': (B / 'integracion/v1v2_b/salida/V1_e6_extraccion', 'guard'),
    'V2': (B / 'integracion/v1v2_b/salida/V2_e6_cache', 'guard'),
    'H1': (B / 'integracion/validacion_http/salida', 'http'),
}


def reviews(run, kind):
    if kind == 'guard':
        calls = [json.loads(l) for l in (run / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
        ins = [json.loads(l) for l in (run / 'entradas.jsonl').read_text(encoding='utf-8').splitlines()]
        out = []
        for call, entry in zip(calls, ins):
            if call['format'] == 'DocumentaryRuleReview':
                out.append((entry['input'], call['seconds'], call['tokens']['output']))
        return out
    calls = [json.loads(l) for l in (run / 'registro/llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    bodies = {json.loads(l)['attempt']: json.loads(l)['body'] for l in
              (run / 'registro/entradas.jsonl').read_text(encoding='utf-8').splitlines()}
    return [(bodies[c['attempt']]['input'], c['seconds'], c['usage']['output_tokens'])
            for c in calls if c['format'] == 'DocumentaryRuleReview']


def shape(sql):
    s = ' '.join(sql.split())
    case_cmp = re.search(r"END\s*\)?\s*(>|>=|<|<=)\s*INTERVAL", s, re.I)
    return 'CASE … END > INTERVAL' if case_cmp else ('OR de conjunciones booleanas' if ' OR ' in s.upper() else 'otra')


for name, (run, kind) in RUNS.items():
    for i, (messages, seconds, out_tokens) in enumerate(reviews(run, kind), 1):
        data = json.loads(messages[-1]['content'])
        fc = data['verified_facts'].get('filter_contexts')
        units = sum(len(r.get('units') or r.get('unit_ids') or []) for r in data.get('rules', []))
        print(f"{name} revisión {i}: {seconds:5.1f}s out={out_tokens} reglas={len(data.get('rules', []))} | forma: {shape(data['sql'])}")
        print('   filter_contexts:', json.dumps(fc, ensure_ascii=False)[:260])
