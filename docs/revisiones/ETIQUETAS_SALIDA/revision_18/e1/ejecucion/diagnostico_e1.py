"""Diagnóstico offline de E1: reconstruye cada intento grabado con funciones de producción y lo evalúa."""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
from backend.app.services.confluence_structure_service import structure_from_storage
from backend.app.services.documentary_rule_service import RuleExtraction, assemble, validate_extraction

R18 = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18')
E = R18 / 'e1' / 'ejecucion'
spec = importlib.util.spec_from_file_location('ev', R18 / 'evaluacion' / 'evaluar_extraccion.py')
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)
index = {i['name']: i for i in json.loads((E / 'congelado' / 'indice.json').read_text(encoding='utf-8'))['entries']}
calls = [json.loads(l) for l in (E / 'salida' / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
needles = sys.argv[1:]
attempt = {}
for call in calls:
    name = call['entry']
    attempt[name] = attempt.get(name, 0) + 1
    item = index[name]
    structure = structure_from_storage((E / 'congelado' / f'{name}.html').read_text(encoding='utf-8'),
                                       item['page_id'], item['version'])
    extraction = RuleExtraction.model_validate(call['output_parsed'])
    errors = validate_extraction(extraction, structure)
    rules = assemble(extraction, structure, {})
    report = ev.evaluate_extraction(rules, ev.load_reference(item['reference']))
    defects = {k: v for k, v in report.items() if k != 'passes' and v}
    print(f'=== llamada {call["index"]} {name} intento {attempt[name]} valid={not errors} pasa={report["passes"]}')
    print('  validación:', errors)
    print('  evaluación:', json.dumps(defects, ensure_ascii=False))
    by_id = {r['id']: r for r in rules['rules']}
    for rule in rules['rules']:
        if any(n in rule['text'] for n in needles):
            print('  ', rule['id'], rule['kind'], '|', rule['text'][:160])
            print('     exception_of:', [(t, by_id[t]['kind'], by_id[t]['text'][:90]) for t in rule['exception_of'] if t in by_id])
            print('     applies_when:', rule['applies_when'], 'refers_to:', rule['refers_to'], 'about:', rule['about'])
