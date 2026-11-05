"""Solo lectura: en qué se va la salida de la comprobación por regla (DocumentaryRuleReview) grabada.

Para cada respuesta: caracteres del JSON por campo (reason, code, candidate_id, números de línea, status, estructura,
situation, summary), separados por el estado de la regla, y repetición del mismo code entre reglas.
"""
import collections
import json
from pathlib import Path

B = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion')


def guard_outputs(run):
    return [(json.loads(l)['output_parsed'], json.loads(l)['tokens']['output'])
            for l in (run / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()
            if json.loads(l)['format'] == 'DocumentaryRuleReview']


def http_outputs(run):
    calls = [json.loads(l) for l in (run / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    bodies = {json.loads(l)['attempt']: json.loads(l)['body'] for l in (run / 'respuestas.jsonl').read_text(encoding='utf-8').splitlines()}
    out = []
    for c in calls:
        if c['format'] == 'DocumentaryRuleReview':
            text = next(o for o in bodies[c['attempt']]['output'] if o['type'] == 'message')['content'][0]['text']
            out.append((json.loads(text), c['usage']['output_tokens']))
    return out


RUNS = {'V1': guard_outputs(B / 'v1v2_b/salida/V1_e6_extraccion'), 'V2': guard_outputs(B / 'v1v2_b/salida/V2_e6_cache'),
        'H1': http_outputs(B / 'validacion_http/salida/registro')}
total = collections.Counter()
for name, outputs in RUNS.items():
    for i, (review, tokens) in enumerate(outputs, 1):
        size = len(json.dumps(review, ensure_ascii=False))
        parts, by_status, codes = collections.Counter(), collections.Counter(), collections.Counter()
        statuses = collections.Counter()
        for rid, d in review['rules'].items():
            statuses[d['status']] += 1
            reason = len(json.dumps(d.get('reason', ''), ensure_ascii=False))
            parts['reason'] += reason
            by_status[f"reason:{d['status']}"] += reason
            for ref in d.get('sql_lines') or []:
                parts['code'] += len(json.dumps(ref['code'], ensure_ascii=False))
                parts['candidate_id'] += len(json.dumps(ref['candidate_id']))
                parts['line_numbers'] += len(str(ref['line_from'])) + len(str(ref['line_to']))
                codes[ref['code']] += 1
                by_status[f"code:{d['status']}"] += len(json.dumps(ref['code'], ensure_ascii=False))
        for aid, a in (review.get('exhaustive_assertions') or {}).items():
            parts['assertion_reason'] += len(json.dumps(a.get('reason', ''), ensure_ascii=False))
            parts['assertion_situation'] += len(json.dumps(a.get('situation', ''), ensure_ascii=False))
            for ref in a.get('sql_lines') or []:
                parts['code'] += len(json.dumps(ref['code'], ensure_ascii=False))
        parts['summary'] = len(json.dumps(review.get('summary', ''), ensure_ascii=False))
        accounted = sum(parts.values())
        parts['estructura (claves, estados, llaves)'] = size - accounted
        repeated = sum(len(c) * (n - 1) for c, n in codes.items() if n > 1)
        print(f'== {name} revisión {i}: {tokens} tokens de salida, {size} caracteres; estados {dict(statuses)}')
        for k, v in parts.most_common():
            print(f'   {k:38} {v:6} ({100 * v / size:4.1f} %)')
        print(f'   reason por estado: {dict(by_status)}')
        print(f'   code repetido entre reglas (caracteres evitables con una referencia): {repeated} '
              f'({100 * repeated / size:4.1f} %); refs totales {sum(codes.values())}, distintas {len(codes)}')
        total.update(parts)
print('== agregado:', {k: f'{100 * v / sum(total.values()):.1f} %' for k, v in total.most_common()})
