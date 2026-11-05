"""Reevaluación 1 de E1 (sin red ni LLM): las 8 respuestas grabadas de la ejecución original, con el evaluador y
las referencias corregidos. No modifica la ejecución original (e1/ejecucion/), que sigue registrada como
fallida; solo escribe en esta carpeta.

Para cada intento: validación de producción (con el contrato vigente en la ejecución: la validación no cambió),
veredicto original (rep1_*.json; para los intentos iniciales, recalculado con base_original/), veredicto con los
criterios corregidos, avisos del criterio de clasificación y atribución de cada diferencia.

Uso, desde la copia aislada: ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
from backend.app.services.confluence_structure_service import structure_from_storage  # noqa: E402
from backend.app.services.documentary_rule_service import RuleExtraction, assemble, validate_extraction  # noqa: E402

HERE = Path(__file__).resolve().parent
E1 = HERE.parent
RUN = E1 / 'ejecucion'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ORIGINAL = load('evaluador_original', HERE / 'base_original' / 'evaluacion' / 'evaluar_extraccion.py')
CORRECTED = load('evaluador_corregido', E1.parent / 'evaluacion' / 'evaluar_extraccion.py')
ERROR_KEYS = ('omissions', 'invented_rules', 'kind_errors', 'set_assertion_errors', 'exception_errors',
              'applicability_errors', 'value_errors', 'ambiguity_errors', 'reappeared_texts')


def defects(report):
    return {key: report[key] for key in ERROR_KEYS if report.get(key)}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    index = {i['name']: i for i in json.loads((RUN / 'congelado' / 'indice.json').read_text(encoding='utf-8'))['entries']}
    calls = [json.loads(line) for line in (RUN / 'salida' / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    attempt, rows = {}, []
    for call in calls:
        name = call['entry']
        attempt[name] = attempt.get(name, 0) + 1
        item = index[name]
        structure = structure_from_storage((RUN / 'congelado' / f'{name}.html').read_text(encoding='utf-8'),
                                           item['page_id'], item['version'])
        assert structure['storage_sha256'] == item['storage_sha256']
        extraction = RuleExtraction.model_validate(call['output_parsed'])
        errors = validate_extraction(extraction, structure)
        rules = assemble(extraction, structure, {})
        official = json.loads((RUN / 'salida' / f'rep1_{name}.json').read_text(encoding='utf-8'))
        final = attempt[name] == official['calls']
        original = (official['evaluation'] if final else
                    ORIGINAL.evaluate_extraction(rules, ORIGINAL.load_reference(item['reference'])))
        corrected = CORRECTED.evaluate_extraction(rules, CORRECTED.load_reference(item['reference']), structure)
        rows.append({
            'call': call['index'], 'entry': name, 'attempt': 'inicial' if attempt[name] == 1 else 'corrección',
            'official_final': final, 'production_validation': errors or 'aceptada',
            'original_verdict': {'passes': original['passes'], 'defects': defects(original),
                                 'source': 'rep1 (oficial)' if final else 'base_original (recalculado)'},
            'corrected_verdict': {'passes': corrected['passes'] and not errors, 'defects': defects(corrected),
                                  'warnings': corrected['warnings']},
        })
    out = {'note': ('Reevaluación con criterios corregidos; no sustituye al resultado oficial de E1 (fallido). '
                    'Un intento rechazado por la validación de producción no pasa con ningún evaluador.'),
           'inputs': {'llamadas.jsonl': sha(RUN / 'salida' / 'llamadas.jsonl'),
                      'evaluador_corregido': sha(E1.parent / 'evaluacion' / 'evaluar_extraccion.py'),
                      'referencias': {p.name: sha(p) for p in sorted((E1.parent / 'evaluacion').glob('referencia_e1_*.json'))}},
           'attempts': rows}
    (HERE / 'reevaluacion.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    for row in rows:
        print(row['call'], row['entry'], row['attempt'], '| validación:', 'ok' if row['production_validation'] == 'aceptada'
              else 'rechazada', '| original:', row['original_verdict']['passes'], list(row['original_verdict']['defects']),
              '| corregido:', row['corrected_verdict']['passes'], row['corrected_verdict']['defects'],
              '| avisos:', len(row['corrected_verdict']['warnings']))
    return out


if __name__ == '__main__':
    main()
