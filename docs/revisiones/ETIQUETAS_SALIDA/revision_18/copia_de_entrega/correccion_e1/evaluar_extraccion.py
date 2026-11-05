"""Evaluador E1 de una extracción automática de reglas frente a una referencia (sin red ni LLM).

La validación determinista de producción (cobertura, contigüidad, citas literales, relaciones existentes)
no demuestra que la extracción conserve el significado. Este evaluador lo mide frente a una referencia
expresada con textos literales (no con ids, para no imponer una segmentación). Las referencias son datos de
evaluación: no entran en las peticiones al modelo ni en el código de producción.

Se evalúa lo que llega al comprobador por regla: su texto (unidades de la estructura), su contexto, su tipo y
sus relaciones de excepción (`_render` en documentary_rule_check_service). refers_to no se le envía, así que no
conserva ninguna relación.

Errores (la extracción no pasa):
- normative_texts: cada texto está en una regla no informative (omisión si no);
- informative_texts: cada texto existe y solo está en reglas informative (una obligación inventada falla);
- informative_if_alone: una regla cuyo texto es exactamente ese (una etiqueta suelta) debe ser informative;
- kinds: las reglas con ese texto tienen uno de los tipos permitidos;
- set_assertions: tipo de afirmación esperado y miembros que debe (members_contain) y no debe
  (members_not_contain) incluir;
- exceptions: el texto es exception y su exception_of apunta a la regla esperada (relación obligatoria);
- grouped_with (corrección A de la revisión 18, E1): una frase que depende de otra para entenderse
  (continuación, anáfora) llega con ella: en la misma regla (sus unidades en el mismo bloque o en elementos
  hermanos de la misma lista) o, aislada, como exception de la regla que la contiene. Aislada sin relación,
  informative o agrupada con otras unidades sin ella, no pasa. No impone ninguna de las dos segmentaciones;
- exception_targets: si una regla que contiene el texto es exception, su exception_of alcanza al menos una regla
  con alguno de los textos admitidos (relación equivocada si no);
- excepciones no previstas: una regla exception que no contiene ningún texto de exception_targets ni de
  exceptions inventa una relación;
- applicability (corrección B): la condición llega al comprobador unida a la regla que contiene el texto: en
  su applies_when, en su contexto o en su propio texto dentro del mismo bloque que la consecuencia.
  applies_when solo puede citar texto de la regla o de su contexto (validación de producción), así que vacío
  no pierde información; lo que sí la pierde es separar la condición de la consecuencia en reglas distintas;
- rule_text_contains / rule_text_not_contains: la regla que contiene `with` contiene, o no, otro texto;
- unambiguous_texts: las reglas con ese texto no se marcan ambiguous (bloquearían la comprobación sin motivo);
- absent_texts: ninguna regla contiene el texto (un caso retirado no debe reaparecer).

Avisos (no deciden): criterion_kind en exception_targets. Criterio general (prompt de extracción): una regla es
exception de otra si, para casos a los que esa otra regla tal como está escrita ya da un resultado, da uno
distinto; si la otra no da resultado para esos casos o da el mismo, la completa o aclara y es obligation o
prohibition con sus condiciones. Una clasificación distinta con la relación conservada no cambia lo que el
comprobador puede decidir: se informa como aviso, no como error.

Una referencia puede derivar de otra con `base` y cambios (add_*/remove_*/override_*): así cada variante
declara solo su diferencia.
"""
import copy
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LISTS = ('normative_texts', 'informative_texts', 'informative_if_alone', 'kinds', 'set_assertions', 'exceptions',
         'grouped_with', 'exception_targets', 'applicability', 'rule_text_contains', 'rule_text_not_contains',
         'unambiguous_texts', 'absent_texts')
CHECKED_KINDS = ('obligation', 'prohibition')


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


def _unit_texts(structure):
    return {unit['id']: unit['text'] for block in structure['blocks'] for unit in block['units']}


def _block(unit_id):
    return unit_id.rsplit('.u', 1)[0]


def _siblings(first, second):
    """Mismo bloque, o elementos de la misma lista (b8.i3 y b8.i4)."""
    a, b = _block(first), _block(second)
    if a == b:
        return True
    pa, pb = a.rsplit('.', 1), b.rsplit('.', 1)
    return len(pa) == len(pb) == 2 and pa[0] == pb[0] and pa[1].startswith('i') and pb[1].startswith('i')


def _units_with(rule, fragment, texts):
    found = [unit for unit in rule['units'] if fragment in texts.get(unit, '')]
    return found or list(rule['units'])  # el fragmento cruza unidades: se toma la regla entera


def _reaches(rule, by_id, fragments):
    targets = [by_id[target] for target in rule['exception_of'] if target in by_id]
    return any(fragment in target['text'] for target in targets for fragment in fragments)


def evaluate_extraction(rule_set, reference, structure):
    rules = rule_set['rules']
    by_id = {rule['id']: rule for rule in rules}
    texts = _unit_texts(structure)
    report = {'omissions': [], 'invented_rules': [], 'kind_errors': [], 'set_assertion_errors': [],
              'exception_errors': [], 'applicability_errors': [], 'value_errors': [], 'ambiguity_errors': [],
              'reappeared_texts': []}
    warnings = []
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
        if not any(_reaches(rule, by_id, [expected['exception_of_contains']]) for rule in good):
            report['exception_errors'].append(f'«{expected["text_contains"]}» no exceptúa la regla de '
                                              f'«{expected["exception_of_contains"]}»')
    for expected in reference.get('grouped_with', []):
        fragment, anchor = expected['text_contains'], expected['with_contains']
        for rule in _rules_with(rules, fragment):
            own = _units_with(rule, fragment, texts)
            if rule['kind'] == 'informative':
                report['exception_errors'].append(f'«{fragment}» en una regla informative')
            elif set(rule['units']) <= set(own):  # aislada
                if not (rule['kind'] == 'exception' and _reaches(rule, by_id, [anchor])):
                    report['exception_errors'].append(f'«{fragment}» aislada sin relación con la regla de «{anchor}»')
            elif anchor not in rule['text']:
                report['exception_errors'].append(f'«{fragment}» agrupada con otras unidades sin «{anchor}»')
            elif not all(_siblings(own[0], unit) for unit in rule['units']):
                report['exception_errors'].append(f'«{fragment}» agrupada con unidades de otros bloques')
    listed = [item['text_contains'] for key in ('exception_targets', 'exceptions') for item in reference.get(key, [])]
    for rule in rules:
        if rule['kind'] == 'exception' and not any(fragment in rule['text'] for fragment in listed):
            report['exception_errors'].append(f'excepción no prevista: «{rule["text"][:80]}»')
    for expected in reference.get('exception_targets', []):
        fragment, admitted = expected['text_contains'], expected['targets_contain']
        for rule in _rules_with(rules, fragment):
            if rule['kind'] == 'exception':
                allowed = [t for item in reference['exception_targets'] if item['text_contains'] in rule['text']
                           for t in item['targets_contain']]
                if not _reaches(rule, by_id, allowed):
                    targets = [by_id[t]['text'][:60] for t in rule['exception_of'] if t in by_id]
                    report['exception_errors'].append(f'«{fragment}» exceptúa reglas que no cambia: {targets}')
            criterion = expected.get('criterion_kind')
            if criterion == 'exception' and rule['kind'] in CHECKED_KINDS:
                warnings.append(f'criterio: «{fragment}» da otro resultado a casos que otra regla ya decide; '
                                f'clasificada {rule["kind"]}, no exception')
            elif criterion == 'obligation' and rule['kind'] == 'exception':
                warnings.append(f'criterio: «{fragment}» completa o aclara otra regla; clasificada exception')
    for expected in reference.get('applicability', []):
        fragment, condition = expected['text_contains'], expected['applies_when_contains']
        ok = False
        for rule in _rules_with(rules, fragment):
            own = _units_with(rule, fragment, texts)
            in_text = any(condition in texts.get(unit, '') for unit in rule['units']
                          if any(_block(unit) == _block(mine) for mine in own))
            in_context = any(condition in item['text'] for item in rule.get('context', []))
            in_quotes = any(condition in quote for quote in rule['applies_when'])
            ok = ok or in_text or in_context or in_quotes
        if not ok:
            report['applicability_errors'].append(f'«{fragment}» no llega al comprobador con la condición '
                                                  f'«{condition}» (ni en su texto, ni en su contexto, ni en applies_when)')
    for expected in reference.get('rule_text_contains', []):
        if not any(expected['contains'] in rule['text'] for rule in _rules_with(rules, expected['with'])):
            report['value_errors'].append(f'la regla de «{expected["with"]}» no contiene «{expected["contains"]}»')
    for expected in reference.get('rule_text_not_contains', []):
        if any(expected['not'] in rule['text'] for rule in _rules_with(rules, expected['with'])):
            report['value_errors'].append(f'la regla de «{expected["with"]}» contiene «{expected["not"]}»')
    for text in reference.get('unambiguous_texts', []):
        if any(rule['ambiguous'] for rule in _rules_with(rules, text)):
            report['ambiguity_errors'].append(f'«{text}» marcada ambigua')
    for text in reference.get('absent_texts', []):
        if _rules_with(rules, text):
            report['reappeared_texts'].append(f'«{text}» sigue en una regla')
    report['passes'] = not any(report[key] for key in report)
    report['warnings'] = warnings
    return report


def missing_reference_texts(structure, reference):
    """Textos de la referencia que no están en la estructura recibida: la referencia no le es aplicable."""
    page = ' '.join(unit['text'] for block in structure['blocks'] for unit in block['units'])
    texts = list(reference.get('normative_texts', [])) + list(reference.get('informative_texts', []))
    texts += list(reference.get('unambiguous_texts', []))
    texts += [item['text_contains'] for key in ('kinds', 'set_assertions', 'exceptions', 'applicability',
                                                'grouped_with', 'exception_targets')
              for item in reference.get(key, [])]
    texts += [item['with_contains'] for item in reference.get('grouped_with', [])]
    texts += [target for item in reference.get('exception_targets', []) for target in item['targets_contain']]
    return sorted({text for text in texts if text not in page})
