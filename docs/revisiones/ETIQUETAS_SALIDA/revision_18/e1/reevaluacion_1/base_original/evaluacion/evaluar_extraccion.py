"""Evaluador E1 de una extracción automática de reglas frente a una referencia (sin red ni LLM).

La validación determinista de producción (cobertura, contigüidad, citas literales, relaciones existentes)
no demuestra que la extracción conserve el significado. Este evaluador lo mide frente a una referencia
expresada con textos literales (no con ids, para no imponer una segmentación). Las referencias son datos de
evaluación: no entran en las peticiones al modelo ni en el código de producción.

Comprobaciones:
- normative_texts: cada texto está en una regla no informative (omisión si no);
- informative_texts: cada texto existe y solo está en reglas informative (una obligación inventada falla);
- informative_if_alone: una regla cuyo texto es exactamente ese (una etiqueta suelta) debe ser informative;
- kinds: las reglas con ese texto tienen uno de los tipos permitidos;
- set_assertions: tipo de afirmación esperado y miembros que debe (members_contain) y no debe
  (members_not_contain) incluir;
- exceptions: el texto es exception y su exception_of apunta a la regla esperada;
- applicability: la regla cita en applies_when la condición esperada;
- rule_text_contains / rule_text_not_contains: la regla que contiene `with` contiene, o no, otro texto
  (p. ej. el valor del objetivo);
- absent_texts: ninguna regla contiene el texto (un caso retirado no debe reaparecer).

Una referencia puede derivar de otra con `base` y cambios (add_*/remove_*/override_*): así cada variante
declara solo su diferencia.
"""
import copy
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LISTS = ('normative_texts', 'informative_texts', 'informative_if_alone', 'kinds', 'set_assertions', 'exceptions',
         'applicability', 'rule_text_contains', 'rule_text_not_contains', 'absent_texts')


def load_reference(name='referencia_e1_v6.json'):
    data = json.loads((HERE / name).read_text(encoding='utf-8'))
    if 'base' not in data:
        return {key: data.get(key, []) for key in LISTS} | {k: v for k, v in data.items() if k not in LISTS}
    reference = copy.deepcopy(load_reference(data['base']))
    for key in LISTS:
        removed = data.get(f'remove_{key}', [])
        reference[key] = [item for item in reference[key] if item not in removed and not (
            isinstance(item, dict) and item.get('text_contains') in removed)]
        reference[key] += data.get(f'add_{key}', [])
        if f'override_{key}' in data:
            reference[key] = data[f'override_{key}']
    reference.update({k: v for k, v in data.items() if not k.startswith(('add_', 'remove_', 'override_', 'base'))})
    return reference


def _rules_with(rules, fragment):
    return [rule for rule in rules if fragment in rule['text']]


def evaluate_extraction(rule_set, reference):
    rules = rule_set['rules']
    by_id = {rule['id']: rule for rule in rules}
    report = {'omissions': [], 'invented_rules': [], 'kind_errors': [], 'set_assertion_errors': [],
              'exception_errors': [], 'applicability_errors': [], 'value_errors': [], 'reappeared_texts': []}
    for text in reference.get('normative_texts', []):
        holders = _rules_with(rules, text)
        if not holders:
            report['omissions'].append(f'sin regla: «{text}»')
        elif all(rule['kind'] == 'informative' for rule in holders):
            report['omissions'].append(f'solo informative: «{text}»')
    for text in reference.get('informative_texts', []):
        holders = _rules_with(rules, text)
        if not holders:
            report['omissions'].append(f'sin regla: «{text}»')
        elif any(rule['kind'] != 'informative' for rule in holders):
            report['invented_rules'].append(f'«{text}» clasificado como {sorted({r["kind"] for r in holders})}')
    for text in reference.get('informative_if_alone', []):
        for rule in rules:
            if rule['text'].strip() == text and rule['kind'] != 'informative':
                report['invented_rules'].append(f'etiqueta suelta «{text}» como {rule["kind"]}')
    for expected in reference.get('kinds', []):
        for rule in _rules_with(rules, expected['text_contains']):
            if rule['kind'] not in expected['allowed']:
                report['kind_errors'].append(f'«{expected["text_contains"]}» es {rule["kind"]}; se esperaba '
                                             f'{expected["allowed"]}')
    for expected in reference.get('set_assertions', []):
        holders = _rules_with(rules, expected['text_contains'])
        good = [rule for rule in holders if rule['kind'] == 'set_assertion' and rule['assertion'] == expected['assertion']]
        if not good:
            kinds = sorted({rule['kind'] for rule in holders})
            report['set_assertion_errors'].append(f'«{expected["text_contains"]}» no es set_assertion/'
                                                  f'{expected["assertion"]} (es {kinds})')
            continue
        members = [by_id[member]['text'] for rule in good for member in rule['members'] if member in by_id]
        for fragment in expected.get('members_contain', []):
            if not any(fragment in text for text in members):
                report['set_assertion_errors'].append(f'«{expected["text_contains"]}» no incluye en su conjunto '
                                                      f'«{fragment}»')
        for fragment in expected.get('members_not_contain', []):
            if any(fragment in text for text in members):
                report['set_assertion_errors'].append(f'«{expected["text_contains"]}» incluye en su conjunto '
                                                      f'«{fragment}», que no debe estar')
    for expected in reference.get('exceptions', []):
        holders = _rules_with(rules, expected['text_contains'])
        good = [rule for rule in holders if rule['kind'] == 'exception']
        if not good:
            report['exception_errors'].append(f'«{expected["text_contains"]}» no es exception')
            continue
        targets = [by_id[target]['text'] for rule in good for target in rule['exception_of'] if target in by_id]
        if not any(expected['exception_of_contains'] in text for text in targets):
            report['exception_errors'].append(f'«{expected["text_contains"]}» no exceptúa la regla de '
                                              f'«{expected["exception_of_contains"]}»')
    for expected in reference.get('applicability', []):
        holders = _rules_with(rules, expected['text_contains'])
        if not any(expected['applies_when_contains'] in quote for rule in holders for quote in rule['applies_when']):
            report['applicability_errors'].append(f'«{expected["text_contains"]}» sin la condición '
                                                  f'«{expected["applies_when_contains"]}» en applies_when')
    for expected in reference.get('rule_text_contains', []):
        if not any(expected['contains'] in rule['text'] for rule in _rules_with(rules, expected['with'])):
            report['value_errors'].append(f'la regla de «{expected["with"]}» no contiene «{expected["contains"]}»')
    for expected in reference.get('rule_text_not_contains', []):
        if any(expected['not'] in rule['text'] for rule in _rules_with(rules, expected['with'])):
            report['value_errors'].append(f'la regla de «{expected["with"]}» contiene «{expected["not"]}»')
    for text in reference.get('absent_texts', []):
        if _rules_with(rules, text):
            report['reappeared_texts'].append(f'«{text}» sigue en una regla')
    report['passes'] = not any(report[key] for key in report)
    return report


def missing_reference_texts(structure, reference):
    """Textos de la referencia que no están en la estructura recibida: la referencia no le es aplicable."""
    page = ' '.join(unit['text'] for block in structure['blocks'] for unit in block['units'])
    texts = list(reference.get('normative_texts', [])) + list(reference.get('informative_texts', []))
    texts += [item['text_contains'] for key in ('kinds', 'set_assertions', 'exceptions', 'applicability')
              for item in reference.get(key, [])]
    return sorted({text for text in texts if text not in page})
