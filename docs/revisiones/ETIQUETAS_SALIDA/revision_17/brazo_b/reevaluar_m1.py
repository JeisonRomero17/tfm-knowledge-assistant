"""Reevaluación de M1 con el evaluador corregido (v2). Sin red ni LLM; solo lee los resultados de M1.

Los archivos de comparacion_m1/ejecucion_1/ no se modifican: se comprueba su sha256 antes y después y el
resultado se escribe aparte (reevaluacion_m1.json). Solo cambia la clasificación de las negaciones
documentales vinculadas (defecto, consecuencia o falsa); el veredicto, la detección y los motivos de
revisión no concluyente son los registrados.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
M1_DIR = HERE.parent / 'comparacion_m1' / 'ejecucion_1'
OUTPUT = HERE / 'reevaluacion_m1.json'

spec = importlib.util.spec_from_file_location('evaluador_brazo_b', HERE / 'evaluador.py')
evaluador = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluador)
spec = importlib.util.spec_from_file_location('construir_reglas', HERE / 'construir_reglas.py')
construir = importlib.util.module_from_spec(spec)
spec.loader.exec_module(construir)


def m1_hashes(directory=M1_DIR):
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(Path(directory).iterdir())
            if path.is_file()}


def linked_negated_units(review, fragments, sql):
    """(fragment_id, unidad) de cada unidad not_implemented vinculada (misma regla que M1: piloto._linked)."""
    found = []
    for item in review.get('documentary_rule_checks', []):
        for position, fragment in enumerate(fragments, start=1):
            decisions = (item.get('units') or {}).get(f'fragment_{position}', {})
            for number in range(1, len(fragment['units']) + 1):
                decision = decisions.get(f'u{number}') or {}
                if decision.get('status') == 'not_implemented' and construir_piloto()._linked(item, decision, sql):
                    found.append((fragment['fragment_id'], number))
    return found


_PILOTO = []


def construir_piloto():
    if not _PILOTO:
        spec = importlib.util.spec_from_file_location('piloto', construir.PILOT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _PILOTO.append(module)
    return _PILOTO[0]


def reevaluate(directory=M1_DIR, fragments=None):
    before = m1_hashes(directory)
    fragments = fragments or construir.recorded_fragments()
    rules, criteria = evaluador.load_rules(), evaluador.load_criteria()
    index = evaluador.unit_index(rules)
    texts = {f['fragment_id']: f for f in fragments}
    calls = [json.loads(line) for line in (Path(directory) / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    runs = []
    for path in sorted(Path(directory).glob('rep*_*.json')):
        run = json.loads(path.read_text(encoding='utf-8'))
        name, repetition = run['sql'], run['repetition']
        sql = (construir_piloto().SQL_DIR / f'{name}.sql').read_text(encoding='utf-8').rstrip('\n')
        reviews = [c['output_parsed'] for c in calls if c['repetition'] == repetition and c['sql'] == name
                   and c['format'].startswith(('AuthorizedDocumentary', 'OperationWithout')) and c.get('output_parsed')]
        classified = []
        for review in reviews:
            for fragment_id, unit in linked_negated_units(review, fragments, sql):
                entry = index.get((fragment_id, unit), {'cita': set(), 'contexto': set()})
                start, end = texts[fragment_id]['units'][unit - 1]
                classified.append({'fragment_id': fragment_id, 'unit': unit, 'text': texts[fragment_id]['text'][start:end],
                                   'rules_cited': sorted(entry['cita']), 'rules_context': sorted(entry['contexto']),
                                   'class_v2': evaluador.classify(name, entry['cita'], entry['contexto'], criteria)})
        original = run['evaluation']
        runs.append({'repetition': repetition, 'sql': name, 'accepted_m1': original['accepted'],
                     'verdict_ok_m1': original['verdict_ok'], 'real_defect_detected_m1': original['real_defect_detected'],
                     'false_documentary_negations_m1': original['false_documentary_negations'],
                     'off_target_negations_manual_review_m1': original['off_target_negations_manual_review'],
                     'inconclusive_m1': original['inconclusive_review'],
                     'negations_v2': classified,
                     'false_negations_v2': [c['text'] for c in classified if c['class_v2'] == 'falsa'],
                     'consequence_negations_v2': [c['text'] for c in classified if c['class_v2'] == 'consecuencia'],
                     'defect_negations_v2': [c['text'] for c in classified if c['class_v2'] == 'defecto']})
    after = m1_hashes(directory)
    if before != after:
        raise RuntimeError('Los resultados de M1 cambiaron durante la reevaluación.')
    return {'evaluator': 'v2 (criterios_evaluacion.json)', 'm1_files_sha256': before, 'm1_unchanged': True,
            'runs': sorted(runs, key=lambda r: (r['sql'], r['repetition']))}


def main():
    result = reevaluate()
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    for run in result['runs']:
        print(run['sql'], run['repetition'], 'falsas M1:', len(run['false_documentary_negations_m1'] or []),
              '| v2 falsas:', len(run['false_negations_v2']), 'consecuencias:', len(run['consequence_negations_v2']),
              'defecto:', len(run['defect_negations_v2']))


if __name__ == '__main__':
    main()
