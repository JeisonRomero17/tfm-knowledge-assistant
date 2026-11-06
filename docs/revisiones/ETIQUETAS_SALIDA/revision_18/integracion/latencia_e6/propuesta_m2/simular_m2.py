"""Sin LLM (lee la base en solo lectura para las reglas): simula M2 sobre TODAS las respuestas reales grabadas de la comprobación por regla.

Para cada respuesta grabada desde la integración:
1. la convierte al contrato compacto (variantes A, B, C) y mide su tamaño;
2. expande la variante C y comprueba con `decide` de producción que errores del SQL y de la revisión son IDÉNTICOS;
3. comprueba que se conservan estado por regla, referencias y motivos de los estados que los exigen.
Guarda simulacion.json y casos_decide.json (sin red ni base, para la prueba offline).

Estimación de tokens: tokens visibles grabados × proporción de caracteres, más el razonamiento grabado (sin tiktoken disponible; es
una aproximación, porque repetir código y claves JSON tokeniza distinto). Segundos: a la velocidad grabada en cada llamada.

Uso, desde prototype/ (con .env cargado por el lanzador): lanzar.py .env <este script>
"""
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
I = HERE.parents[1]
sys.path.insert(0, str(HERE))
import prototipo_m2 as pm  # noqa: E402

GUARD = {'V1': I / 'v1v2_b/salida/V1_e6_extraccion', 'V2': I / 'v1v2_b/salida/V2_e6_cache', 'M1v2': I / 'latencia_e6/comparacion_m1/salida',
         'CTRL_fechas': I / 'latencia_e6/comparacion_m1/control_fechas/salida'}
HTTP = {'H1': I / 'validacion_http/salida/registro', 'E6_r7': I / 'latencia_e6/medicion_r7/salida/registro'}


def lines(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines()]


def recorded():
    for name, run in GUARD.items():
        for call, entry in zip(lines(run / 'llamadas.jsonl'), lines(run / 'entradas.jsonl')):
            if call.get('format') == 'DocumentaryRuleReview':
                yield name, json.loads(entry['input'][-1]['content']), call['output_parsed'], call['tokens']['output'], call['tokens']['reasoning'], call['seconds']
    for name, run in HTTP.items():
        bodies = {e['attempt']: e['body'] for e in lines(run / 'entradas.jsonl')}
        outputs = {e['attempt']: e['body'] for e in lines(run / 'respuestas.jsonl')}
        for call in lines(run / 'llamadas.jsonl'):
            if call.get('format') == 'DocumentaryRuleReview':
                text = next(o for o in outputs[call['attempt']]['output'] if o['type'] == 'message')['content'][0]['text']
                usage = call['usage']
                yield name, json.loads(bodies[call['attempt']]['input'][-1]['content']), json.loads(text), usage['output_tokens'], usage['output_tokens_details']['reasoning_tokens'], call['seconds']


def rule_sets_for(payload):
    import backend.app.services.documentary_rule_service as drs
    pages = []
    for rule in payload['rules'] + payload['exhaustive_assertions']:
        page = (rule['provenance']['page_id'], rule['provenance']['version'])
        if page not in pages:
            pages.append(page)
    sets = []
    for page_id, version in pages:
        structure = next(s for v, _, s in drs.STORE.structures(page_id) if v == version)
        sets.append(drs.STORE.get(drs.rules_key(structure, 'gpt-6.1-sol')))
    return sets


def size(obj):
    return len(json.dumps(obj, ensure_ascii=False))


def main():
    import backend.app.services.documentary_rule_check_service as dcs
    rows, cases, cache = [], [], {}
    for name, payload, review, tokens, reasoning, seconds in recorded():
        key = tuple(sorted({r['provenance']['page_id'] for r in payload['rules']}))
        if key not in cache:
            cache[key] = rule_sets_for(payload)
        items, assertions = dcs._rule_items(cache[key])
        if [i['id'] for i in items] != [r['id'] for r in payload['rules']] or [i['rule']['text'] for i in items] != [r['text'] for r in payload['rules']]:
            raise SystemExit(f'{name}: las reglas de la caché no son las de la petición grabada.')
        sql, candidate = payload['sql'], payload['sql_candidate_id']
        foreign = {r['candidate_id'] for d in list(review['rules'].values()) + list((review.get('exhaustive_assertions') or {}).values())
                   for r in d.get('sql_lines') or []} - {candidate}
        original = dcs.decide(review, items, assertions, sql, {'sla_rule'}, ())
        compact = {v: pm.compactar(review, candidate, v) for v in 'ABC'}
        expanded, info = pm.expandir(compact['C'])
        after = dcs.decide(expanded, items, assertions, sql, {'sla_rule'}, ())
        same_rules = all(expanded['rules'][k]['status'] == v['status'] and expanded['rules'][k]['sql_lines'] == (v.get('sql_lines') or [])
                         and (v['status'] == 'implemented' or expanded['rules'][k]['reason'] == v.get('reason', ''))
                         for k, v in review['rules'].items()) and set(expanded['rules']) == set(review['rules'])
        base = size(review)
        visible = tokens - reasoning
        estimate = {v: round(visible * size(compact[v]) / base + reasoning) for v in 'ABC'}
        refs = [r for d in review['rules'].values() for r in d.get('sql_lines') or []]
        rows.append({'grupo': name, 'reglas': len(items), 'tokens': tokens, 'razonamiento': reasoning, 'segundos': seconds, 'caracteres': base,
                     **{f'caracteres_{v}': size(compact[v]) for v in 'ABC'}, **{f'tokens_est_{v}': estimate[v] for v in 'ABC'},
                     'segundos_est_C': round(seconds * estimate['C'] / tokens, 1), 'referencias': len(refs),
                     'evidencias_C': len(compact['C']['evidence']), 'decide_identico': original == after, 'decisiones_identicas': same_rules,
                     'candidato_ajeno': sorted(foreign), 'defectos': info['defectos'], 'evidencias_sin_uso': info['evidencias_sin_uso']})
        cases.append({'grupo': name, 'sql': sql, 'sql_candidate_id': candidate, 'review': review, 'decide': original, 'paginas': list(key)})
    def stats(field):
        values = [r[field] for r in rows]
        return {'media': round(st.mean(values), 1), 'min': min(values), 'max': max(values)}
    resumen = {'respuestas': len(rows), 'decide_identico': sum(r['decide_identico'] for r in rows), 'decisiones_identicas': sum(r['decisiones_identicas'] for r in rows),
               'con_candidato_ajeno': sum(bool(r['candidato_ajeno']) for r in rows), 'con_defectos': sum(bool(r['defectos']) for r in rows),
               'caracteres': stats('caracteres'), 'tokens': stats('tokens'), 'segundos': stats('segundos'), 'referencias': stats('referencias'), 'evidencias_C': stats('evidencias_C')}
    for v in 'ABC':
        resumen[f'variante_{v}'] = {'reduccion_caracteres_media_pct': round(100 * (1 - st.mean(r[f'caracteres_{v}'] / r['caracteres'] for r in rows)), 1),
                                    'reduccion_min_pct': round(100 * (1 - max(r[f'caracteres_{v}'] / r['caracteres'] for r in rows)), 1),
                                    'reduccion_max_pct': round(100 * (1 - min(r[f'caracteres_{v}'] / r['caracteres'] for r in rows)), 1),
                                    'tokens_est_media': round(st.mean(r[f'tokens_est_{v}'] for r in rows)),
                                    'reduccion_tokens_est_pct': round(100 * (1 - st.mean(r[f'tokens_est_{v}'] / r['tokens'] for r in rows)), 1)}
    resumen['segundos_est_C_media'] = round(st.mean(r['segundos_est_C'] for r in rows), 1)
    resumen['ahorro_segundos_est_C_media'] = round(st.mean(r['segundos'] - r['segundos_est_C'] for r in rows), 1)
    (HERE / 'simulacion.json').write_text(json.dumps({'resumen': resumen, 'filas': rows}, ensure_ascii=False, indent=1), encoding='utf-8')
    (HERE / 'casos_decide.json').write_text(json.dumps({'casos': cases, 'reglas': {','.join(k): v for k, v in cache.items()}}, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(resumen, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
