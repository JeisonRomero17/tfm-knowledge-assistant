"""Evaluador corregido (v2) del brazo B y de la reevaluación de M1. Sin red ni LLM.

Corrección frente al evaluador de M1 (comparacion_m1/comparar_m1.py, que no se modifica): una negación
vinculada de una regla que el defecto del SQL incumple legítimamente (consequence_rules, o el contexto
literal de las reglas del defecto) es una «consecuencia», no un motivo falso. Los criterios están fijados
en criterios_evaluacion.json antes de ejecutar; este módulo solo los aplica.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RULES_PATH = HERE / 'reglas_sla_v6.json'
CRITERIA_PATH = HERE / 'criterios_evaluacion.json'


def load_rules(path=RULES_PATH):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def load_criteria(path=CRITERIA_PATH):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def unit_index(rules):
    """{(fragment_id, unidad): {'cita': {ids}, 'contexto': {ids}}}, incluidas las copias solapadas."""
    index = {}

    def add(ref, kind, rule_id):
        for unit in range(ref['sentence_from'], ref['sentence_to'] + 1):
            index.setdefault((ref['fragment_id'], unit), {'cita': set(), 'contexto': set()})[kind].add(rule_id)

    for rule in rules['reglas']:
        add(rule['procedencia'], 'cita', rule['id'])
        for copy in rule['copias']:
            add(copy['ref'], 'cita', rule['id'])
        for context in rule['contexto']:
            add(context['ref'], 'contexto', rule['id'])
            for copy in context['copies']:
                add(copy['ref'], 'contexto', rule['id'])
    return index


def classify(name, cited_rules, context_rules=(), criteria=None):
    """Clasifica una negación: «defecto», «consecuencia» o «falsa».

    cited_rules: reglas cuya cita contiene lo negado; context_rules: reglas de las que lo negado es contexto
    (solo en M1, donde se niegan unidades sueltas)."""
    criteria = criteria or load_criteria()
    spec = criteria['sql'][name]
    cited, context = set(cited_rules), set(context_rules)
    if cited & set(spec['defect_rules']):
        return 'defecto'
    if cited & set(spec['consequence_rules']):
        return 'consecuencia'
    if criteria['consecuencias_incluyen_contexto_de_las_reglas_del_defecto'] and context & set(spec['defect_rules']):
        return 'consecuencia'
    if not cited and context & set(spec['consequence_rules']):
        return 'consecuencia'
    return 'falsa'


def evaluate_rule_review(name, outcome, criteria=None):
    """Evaluación de una ejecución del brazo B a partir del resultado determinista del arnés.

    outcome: {'verdict': accept|reject|inconclusive, 'decisions': {id: {'status', 'linked'}},
              'sql_defects': [...], 'review_defects': [...]} o None si la llamada no produjo revisión."""
    criteria = criteria or load_criteria()
    spec = criteria['sql'][name]
    if not outcome:
        return {'ran': False, 'passes': False, 'false_acceptance': False}
    negated = [rule_id for rule_id, d in outcome['decisions'].items()
               if d['status'] == 'not_implemented' and d['linked']]
    classes = {rule_id: classify(name, [rule_id], criteria=criteria) for rule_id in negated}
    defects = [r for r, c in classes.items() if c == 'defecto']
    has_defect = spec['documental'] == 'defecto'
    detected = (None if not has_defect else
                (set(defects) == set(spec['defect_rules']) if spec['detect'] == 'all' else bool(defects)))
    expected_verdict = 'reject' if has_defect else 'accept'
    verdict_ok = outcome['verdict'] == expected_verdict
    false_reasons = [r for r, c in classes.items() if c == 'falsa']
    doubtful = [r for r, d in outcome['decisions'].items()
                if d['status'] == 'not_applicable' and (r == 'R04' or r in spec['defect_rules'])]
    passes = (verdict_ok and (detected is not False) and not false_reasons and not outcome['review_defects'])
    return {
        'ran': True,
        'verdict': outcome['verdict'], 'expected_verdict': expected_verdict, 'verdict_ok': verdict_ok,
        'real_defect_detected': detected,
        'defect_negations': defects,
        'consequence_negations': [r for r, c in classes.items() if c == 'consecuencia'],
        'false_negations': false_reasons,
        'inconclusive': bool(outcome['review_defects']),
        'review_defects': outcome['review_defects'],
        'reference_errors': [d for d in outcome['review_defects'] if 'evidencia' in d.lower()],
        'doubtful_applicability': doubtful,
        'false_acceptance': has_defect and outcome['verdict'] == 'accept',
        'passes': passes,
    }
