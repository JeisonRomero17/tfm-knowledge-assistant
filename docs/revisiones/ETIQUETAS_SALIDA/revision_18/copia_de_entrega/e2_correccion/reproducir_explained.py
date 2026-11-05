"""Reproducción aislada del defecto de _explained en SQL 13 (sin red ni LLM).

Toma la respuesta real grabada de la ejecución 1 de E2 (ronda 1, 13_exclusion_de_mas), reconstruye los ítems
con build_check_request y el mismo juego de reglas (extracción v6 de la repetición 1 de E1-R1), y decide con:
- `decide` de la ejecución 1 (`ejecucion/base_arnes/documentary_rule_check_service.py`);
- `decide` actual (corrección: una cita amplia que contiene la exclusión no la explica).

Uso, desde la copia aislada: ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
import backend.app.services.documentary_rule_check_service as current  # noqa: E402

HERE = Path(__file__).resolve().parent
RUN = HERE / 'ejecucion'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    old = load('decide_ejecucion_1', RUN / 'base_arnes' / 'documentary_rule_check_service.py')
    e2 = load('comprobar_e2_v2', HERE / 'comprobar_e2.py')
    call = next(c for c in map(json.loads, (RUN / 'salida' / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines())
                if c['sql'] == '13_exclusion_de_mas')
    v6 = e2.rule_sets()[1]['524330']
    sql = e2.read_sql('13_exclusion_de_mas')
    items, assertions, _ = current.build_check_request([v6], sql, {}, {}, 'q', {})
    review = call['output_parsed']
    found = review['exhaustive_assertions'][assertions[0]['id']]
    implemented = {item['id']: current._resolve(review['rules'][item['id']]['sql_lines'], sql)[0] or []
                   for item in items if review['rules'][item['id']]['status'] == 'implemented'}
    containing = {rid: frags for rid, frags in implemented.items()
                  if any(found['sql_lines'][0]['code'].replace(' ', '') in f.replace(' ', '') for f in frags)}
    found_tokens = len(current._tokens(found['sql_lines'][0]['code']))
    out = {'found': found, 'found_tokens': found_tokens, 'implemented_citations_containing_the_exclusion':
           {rid: [{'tokens': len(current._tokens(f)), 'equal_to_found': current._trim(current._tokens(f)) ==
                   current._trim(current._tokens(found['sql_lines'][0]['code'])), 'text': f} for f in frags]
            for rid, frags in containing.items()}}
    for label, module in (('ejecucion_1', old), ('corregido', current)):
        sql_errors, review_errors = module.decide(review, items, assertions, sql, {'sla_rule'}, ["c.priority = 'HIGH'"])
        out[label] = {'sql_errors': [e[:160] for e in sql_errors if 'Exclusi' in e],
                      'review_errors': [e[:160] for e in review_errors]}
    (HERE / 'reproduccion_explained.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return out


if __name__ == '__main__':
    main()
