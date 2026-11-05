"""Reevaluación offline de la ejecución 2 de E2 con los criterios corregidos (v2). Sin red ni LLM.

No modifica la ejecución 2 (`salida/`), que conserva su resultado fallido con los criterios v1
(`criterios_originales.json`). Para cada una de las 13 respuestas de la ronda 1:
- reconstruye la petición por el recorrido de producción (esquema: copia del dict de producción, con la huella
  de congelado_2) y exige la huella de congelado_2 y la entrada realmente enviada (entradas.jsonl);
- evalúa la respuesta guardada con los criterios v1 y v2.
Escribe solo en `reevaluacion/`.

Uso, desde la copia aislada: ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, '.')
import backend.app.services.sql_semantic_validator_service as vm  # noqa: E402

HERE = Path(__file__).resolve().parent
E2 = HERE.parent
OUT = HERE / 'reevaluacion'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    e2 = load('comprobar_e2', E2 / 'comprobar_e2.py')
    frozen = json.loads((E2 / 'congelado_2' / 'indice.json').read_text(encoding='utf-8'))
    schema = json.loads((E2 / 'esquema_dominio_cobalto.json').read_text(encoding='utf-8'))
    text = (E2 / 'congelado' / 'esquema.txt').read_text(encoding='utf-8')
    assert e2.schema_sha256(schema) == frozen['schema_sha256'], 'el esquema de la copia no es el congelado'
    v1 = json.loads((HERE / 'criterios_originales.json').read_text(encoding='utf-8'))
    v2 = e2.evaluator.load_criteria()
    calls = {c['sql']: c for c in map(json.loads, (HERE / 'salida' / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines())}
    sent = {c['sql']: c for c in map(json.loads, (HERE / 'salida' / 'entradas.jsonl').read_text(encoding='utf-8').splitlines())}
    official = {r['sql']: r for r in json.loads((HERE / 'salida' / 'resumen.json').read_text(encoding='utf-8'))['runs']
                if r['round'] == 1}
    sets, found, context = e2.rule_sets(), e2.structures(), e2.recorded()
    rows = []
    with patch.object(vm, 'build_sql_context', lambda domain: text), \
            patch.object(vm, 'get_domain_schema', lambda domain: copy.deepcopy(schema)), contextlib.redirect_stdout(io.StringIO()):
        for name in e2.sql_names():
            arguments, items, assertions, request = e2.build(name, 1, sets, found, context)
            fingerprint = e2.fingerprint(request)
            expected = next(r['fingerprint'] for r in frozen['requests'] if (r['round'], r['sql']) == (1, name))
            identical = fingerprint == expected == calls[name]['fingerprint'] and request['input'] == sent[name]['input']
            assert identical, f'{name}: la petición reconstruida no es la congelada ni la enviada'
            fragments = [f for c in arguments['criterion_checks'] if c.get('covered') for f in c.get('sql_fragments') or []]
            review = calls[name]['output_parsed']
            before = e2.evaluator.classify(review, items, assertions, arguments['sql'], arguments['keys'], v1['sql'][name], fragments)
            after = e2.evaluator.classify(review, items, assertions, arguments['sql'], arguments['keys'], v2['sql'][name], fragments)
            assert before['category'] == official[name]['category'], f'{name}: no reproduce la categoría oficial'
            rows.append({'sql': name, 'request_identical_to_congelado_2_and_sent': identical,
                         'official_v1': before['category'], 'reevaluated_v2': after['category'], 'passes_v2': after['passes'],
                         'roles_v2': sorted({(a['role'], '/'.join(a.get('units', ['exhaustividad'])[:2])) for a in after['attributed']})})
    summary = {'criteria_version': v2.get('version'), 'note': ('Reevaluación offline con los criterios corregidos vigentes (ver criteria_version e historial). No sustituye al '
                        'resultado oficial de la ejecución 2 (fallido con v1).'),
               'criteria_v1_sha256': hashlib.sha256((HERE / 'criterios_originales.json').read_bytes()).hexdigest(),
               'criteria_v2_sha256': hashlib.sha256((E2 / 'criterios_e2.json').read_bytes()).hexdigest(),
               'passes_v2': sum(r['passes_v2'] for r in rows), 'runs': len(rows), 'rows': rows}
    OUT.mkdir(exist_ok=True)
    (OUT / 'reevaluacion.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    for row in rows:
        print(f"{row['sql']:26} v1 {row['official_v1']:22} v2 {row['reevaluated_v2']:22} petición idéntica {row['request_identical_to_congelado_2_and_sent']}")
    print('v2:', summary['passes_v2'], '/', summary['runs'])
    return summary


if __name__ == '__main__':
    main()
