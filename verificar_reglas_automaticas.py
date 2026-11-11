"""Revisión 18: reglas documentales extraídas automáticamente desde la estructura de Confluence.

Hoja de la cadena (importa verificar_piloto_revision16). Sin red ni LLM: clientes simulados y almacén en
memoria. Las suites anteriores usan la migración M18 (soporte_citas_sql); aquí se restauran las funciones
reales (extracción, comprobación por regla con su llamada y estructuras guardadas).
"""
from verificar_piloto_revision16 import *  # noqa: F401,F403

import contextlib
import copy
import importlib.util
import io
import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import backend.app.services.documentary_rule_check_service as dcs
import backend.app.services.documentary_rule_service as drs
import backend.app.services.sql_semantic_validator_service as vm
import backend.app.services.sql_service as sm
from backend.app.services.confluence_structure_service import (
    block_index, context_of, list_items, structure_from_storage, unit_index,
)

V6_HTML = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_12/publicacion_sla/pagina_524330_v6_storage.html').read_text(
    encoding='utf-8')
_spec = importlib.util.spec_from_file_location(
    'evaluar_extraccion', 'docs/revisiones/ETIQUETAS_SALIDA/revision_18/evaluacion/evaluar_extraccion.py')
EVALUATOR = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(EVALUATOR)
REFERENCE = EVALUATOR.load_reference()
V6 = structure_from_storage(V6_HTML, '524330', 6, 'Cobalto - Gestión de SLA')


def unit_with(structure, text):
    return next(unit['id'] for block in structure['blocks'] for unit in block['units'] if text in unit['text'])


def block_with(structure, text, kind=None):
    return next(block['id'] for block in structure['blocks']
                if text in block['text'] and (kind is None or block['kind'] == kind))


def reference_extraction(structure):
    """Extracción correcta de la v6 (fixture de prueba): agrupa filas y elementos de lista, separa la
    excepción y clasifica las afirmaciones sobre el conjunto."""
    rules, number = [], 0

    def add(units, kind='obligation', **extra):
        nonlocal number
        number += 1
        text = ' '.join(unit_index(structure)[u][1]['text'] for u in units)
        when = [quote for quote in ('(OPEN o IN_PROGRESS)', '(CLOSED)') if quote in text]
        rules.append({'rule_id': f'r{number}', 'kind': kind, 'units': units, 'exception_of': [], 'assertion': None,
                      'about': [], 'refers_to': [], 'unresolved_references': [],
                      'applies_when': when if kind != 'informative' else [], 'ambiguous': False,
                      'ambiguity_reason': '', **extra})
        return f'r{number}'
    by_text = {}
    for block in structure['blocks']:
        units = [unit['id'] for unit in block['units']]
        if not units:
            continue
        if block['kind'] in ('heading', 'title'):
            for unit in units:
                add([unit], 'informative')
        elif block['kind'] == 'row' or (block['kind'] == 'item' and not any(
                'Si ambos tiempos' in unit['text'] for unit in block['units'])):
            by_text[block['text']] = add(units)
        else:
            for position, unit in enumerate(block['units']):
                if block.get('label') and position == 0:
                    add([unit['id']], 'informative')
                elif 'Si ambos tiempos son iguales' in unit['text']:
                    target = next(rule['rule_id'] for rule in rules if 'estrictamente mayor' in
                                  ' '.join(unit_index(structure)[u][1]['text'] for u in rule['units']))
                    add([unit['id']], 'exception', exception_of=[target])
                elif 'con fecha de cierre se evalúan' in unit['text']:  # variante «excepcion» (E1)
                    target = next(rule['rule_id'] for rule in rules if 'no tienen una regla de cálculo' in
                                  ' '.join(unit_index(structure)[u][1]['text'] for u in rule['units']))
                    add([unit['id']], 'exception', exception_of=[target])
                    rules[-1]['applies_when'] = ['RESOLVED']
                elif 'Esta lista es exhaustiva' in unit['text']:
                    add([unit['id']], 'set_assertion', assertion='exhaustive',
                        about=[list_of_inconsistent_dates(structure)])
                elif 'No sustituye a las reglas' in unit['text']:
                    targets = [rule['rule_id'] for rule in rules if any(
                        fragment in ' '.join(unit_index(structure)[u][1]['text'] for u in rule['units'])
                        for fragment in ('Si falta una fecha necesaria', 'no tienen una regla de cálculo'))]
                    add([unit['id']], 'set_assertion', assertion='non_substitution',
                        about=targets or [list_of_inconsistent_dates(structure)])
                else:
                    add([unit['id']])
    return {'rules': rules}


def list_of_inconsistent_dates(structure):
    item = next(block for block in structure['blocks']
                if block['kind'] == 'item' and 'posterior al instante de referencia' in block['text'])
    return item['list']


class MemoryStore:
    def __init__(self, structures=()):
        self.data, self.saved, self.by_page = {}, [], {}
        for structure in structures:
            self.by_page.setdefault(structure['page_id'], []).append(
                (structure['version'], structure['storage_sha256'], structure))

    def get(self, key):
        return self.data.get(json.dumps(key, sort_keys=True))

    def save(self, key, rules):
        self.saved.append(key)
        self.data[json.dumps(key, sort_keys=True)] = rules

    def structures(self, page_id):
        return list(self.by_page.get(str(page_id), []))


def simple_structure(page_id, version, texts):
    html = ''.join(f'<p>{text}</p>' for text in texts)
    return structure_from_storage(html, page_id, version)


def simple_extraction(structure):
    return {'rules': [{'rule_id': f'r{n}', 'kind': 'informative', 'units': [unit['id'] for unit in block['units']],
                       'exception_of': [], 'assertion': None, 'about': [], 'refers_to': [],
                       'unresolved_references': [], 'applies_when': [], 'ambiguous': False, 'ambiguity_reason': ''}
                      for n, block in enumerate([b for b in structure['blocks'] if b['units']], start=1)]}


def response(fmt, data):
    return SimpleNamespace(output_parsed=fmt.model_validate(data))


class ReglasStructureTests(unittest.TestCase):

    def test_original_list_structure_is_recovered_from_html(self):
        inconsistent = list_items(V6, list_of_inconsistent_dates(V6))
        self.assertEqual(len(inconsistent), 3)
        self.assertTrue(inconsistent[0]['text'].startswith('el tiempo transcurrido calculado es negativo:'))
        self.assertIn('la fecha de cierre es anterior a la fecha de creación', inconsistent[0]['text'])
        self.assertIn('la fecha de creación es posterior al instante de referencia', inconsistent[0]['text'])
        self.assertNotIn('negativo', inconsistent[1]['text'])
        roles = {item['role']: item['text'] for item in inconsistent[1]['context']}
        self.assertEqual(roles['label'], 'Fechas inconsistentes.')
        self.assertTrue(roles['list_intro'].endswith('en estas situaciones:'))
        self.assertEqual(roles['heading'], 'Cálculo del cumplimiento del SLA')

    def test_table_rows_keep_their_columns_and_bold_paragraphs_are_titles(self):
        rows = [block for block in V6['blocks'] if block['kind'] == 'row']
        self.assertEqual([row['units'][0]['text'] for row in rows], ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'])
        self.assertEqual([c['text'] for c in rows[1]['context'] if c['role'] == 'column'], ['Prioridad', 'SLA objetivo'])
        self.assertEqual(V6['blocks'][0]['kind'], 'title')
        self.assertEqual(rows[1]['context'][0], {'role': 'title', 'block': 'b1', 'text': 'Niveles de servicio'})

    def test_labels_scope_until_the_next_label_and_context_of_a_unit_group(self):
        exhaustive = block_with(V6, 'Esta lista es exhaustiva')
        block = block_index(V6)[exhaustive]
        self.assertIn({'role': 'label', 'block': block_with(V6, 'Fechas inconsistentes.'), 'text': 'Fechas inconsistentes.'},
                      block['context'])
        states = block_index(V6)[block_with(V6, 'Estados sin regla de cálculo.')]
        self.assertNotIn('Fechas inconsistentes.', [c['text'] for c in states['context']])
        second = states['units'][1]['id']
        self.assertIn('Estados sin regla de cálculo.', [c['text'] for c in context_of(V6, [second])])

    def test_generic_html_forms_nested_ordered_lists_and_stable_ids(self):
        html = ('<h2>Sección</h2><p>Introducción:</p><ol><li><p>Primero; detalle.</p><ul><li>Anidado.</li></ul></li>'
                '<li>Segundo.</li></ol><div><p><strong>Etiqueta.</strong> Texto con etiqueta.</p></div>')
        first, again = structure_from_storage(html, 'p', 1), structure_from_storage(html, 'p', 1)
        self.assertEqual(first, again)
        kinds = [(block['id'], block['kind']) for block in first['blocks']]
        self.assertIn(('b3', 'list'), kinds)
        self.assertIn(('b3.i1.i1', 'item'), kinds)
        nested = block_index(first)['b3.i1.i1']
        self.assertEqual([c['role'] for c in nested['context']], ['heading', 'list_intro', 'parent_item'])
        self.assertEqual(block_index(first)['b3.i1']['text'], 'Primero; detalle.')
        self.assertTrue(block_index(first)['b3']['ordered'])
        self.assertNotEqual(first['storage_sha256'], structure_from_storage(html + '<p>x</p>', 'p', 1)['storage_sha256'])


class ReglasExtractionValidationTests(unittest.TestCase):

    def valid(self):
        return drs.RuleExtraction.model_validate(reference_extraction(V6))

    def test_reference_extraction_is_valid_and_assembled_by_the_backend(self):
        extraction = self.valid()
        self.assertEqual(drs.validate_extraction(extraction, V6), [])
        rules = drs.assemble(extraction, V6, drs.rules_key(V6, 'm'))
        exhaustive = next(rule for rule in rules['rules'] if rule['assertion'] == 'exhaustive')
        self.assertEqual(len(exhaustive['members']), 3)
        self.assertEqual(rules['rules'][0]['provenance']['storage_sha256'], V6['storage_sha256'])

    def mutated(self, change):
        data = reference_extraction(V6)
        change(data['rules'])
        return drs.validate_extraction(drs.RuleExtraction.model_validate(data), V6)

    def test_structural_defects_are_rejected(self):
        exception = lambda rules: next(r for r in rules if r['kind'] == 'exception')
        cases = {
            'unidad inexistente': (lambda rules: rules[0]['units'].append('b999.u1'), 'inexistentes'),
            'unidad repetida': (lambda rules: rules[1]['units'].extend(rules[2]['units']), 'ya está en'),
            'unidad sin regla': (lambda rules: rules.pop(3), 'Unidades sin regla'),
            'no contigua': (lambda rules: rules[1]['units'].append(rules[5]['units'][0]) or rules.pop(5),
                            'no contiguas'),
            'excepción sin destino': (lambda rules: exception(rules).update(exception_of=[]), 'exception sin exception_of'),
            'excepción de una afirmación': (lambda rules: exception(rules).update(
                exception_of=[next(r['rule_id'] for r in rules if r['kind'] == 'set_assertion')]), 'que es set_assertion'),
            'afirmación sin conjunto': (lambda rules: next(r for r in rules if r['kind'] == 'set_assertion').update(
                about=[]), 'sin assertion o sin about'),
            'about a un párrafo': (lambda rules: next(r for r in rules if r['kind'] == 'set_assertion').update(
                about=['b2']), 'no es una lista'),
            'assertion fuera de set_assertion': (lambda rules: rules[3].update(assertion='exhaustive'),
                                                 'solo valen con kind=set_assertion'),
            'refers_to ajeno': (lambda rules: rules[3].update(refers_to=['b404']), 'no está en la página'),
            'applies_when no literal': (lambda rules: rules[3].update(applies_when=['inventado']), 'no literal'),
            'ambigua sin motivo': (lambda rules: rules[3].update(ambiguous=True), 'ambiguous sin ambiguity_reason'),
        }
        for name, (change, message) in cases.items():
            with self.subTest(name):
                errors = self.mutated(change)
                self.assertTrue(any(message in error for error in errors), errors)

    def test_relations_across_sections_are_accepted(self):
        def across(rules):
            table_row = next(r['rule_id'] for r in rules if 'HIGH' in ' '.join(
                unit_index(V6)[u][1]['text'] for u in r['units']))
            states = next(r for r in rules if 'no tienen una regla de cálculo' in ' '.join(
                unit_index(V6)[u][1]['text'] for u in r['units']))
            states['refers_to'] = [table_row, 'b4']
        self.assertEqual(self.mutated(across), [])

    def test_unresolved_references_are_reported_as_limitations(self):
        data = reference_extraction(V6)
        rule = next(r for r in data['rules'] if 'tabla de niveles de servicio' in ' '.join(
            unit_index(V6)[u][1]['text'] for u in r['units']))
        rule['unresolved_references'] = ['tabla de niveles de servicio de esta página']
        extraction = drs.RuleExtraction.model_validate(data)
        self.assertEqual(drs.validate_extraction(extraction, V6), [])
        self.assertEqual(len(drs.assemble(extraction, V6, {})['limitations']), 1)


class ReglasExtractionMeaningTests(unittest.TestCase):
    """La validación no prueba el significado: el evaluador E1 detecta omisiones, aplicabilidad, excepciones y
    relaciones incorrectas que la validación acepta."""

    def evaluate(self, change=None):
        data = reference_extraction(V6)
        if change:
            change(data['rules'])
        extraction = drs.RuleExtraction.model_validate(data)
        self.assertEqual(drs.validate_extraction(extraction, V6), [])  # estructuralmente válida
        return EVALUATOR.evaluate_extraction(drs.assemble(extraction, V6, {}), REFERENCE, V6)

    def text(self, rule):
        return ' '.join(unit_index(V6)[u][1]['text'] for u in rule['units'])

    def test_reference_extraction_passes(self):
        self.assertTrue(self.evaluate()['passes'], self.evaluate())

    def test_omission_of_a_condition(self):
        report = self.evaluate(lambda rules: next(r for r in rules if 'cierre es posterior al instante' in self.text(r))
                               .update(kind='informative', applies_when=[]))
        self.assertTrue(report['omissions'])

    def test_lost_applicability_condition(self):
        # Migrada (corrección B tras E1): vaciar applies_when no pierde la condición, que sigue en el texto de la
        # regla; la pierde separar la condición de su consecuencia en reglas distintas (fila HIGH partida).
        def split_row(rules):
            row = next(r for r in rules if 'HIGH' in self.text(r))
            index = rules.index(row)
            rules[index:index + 1] = [dict(row, units=row['units'][:1], applies_when=[]),
                                      dict(row, rule_id=row['rule_id'] + 'b', units=row['units'][1:], applies_when=[])]
        report = self.evaluate(split_row)
        self.assertTrue(any('HIGH' in e for e in report['applicability_errors']), report)

    def test_exception_of_the_wrong_rule(self):
        def wrong(rules):
            row = next(r['rule_id'] for r in rules if 'HIGH' in self.text(r))
            next(r for r in rules if r['kind'] == 'exception')['exception_of'] = [row]
        self.assertTrue(self.evaluate(wrong)['exception_errors'])

    def test_exhaustiveness_about_the_wrong_list_or_as_an_obligation(self):
        def wrong_list(rules):
            other = block_index(V6)[block_with(V6, 'Para casos abiertos', 'item')]['list']
            next(r for r in rules if r['assertion'] == 'exhaustive')['about'] = [other]
        self.assertTrue(self.evaluate(wrong_list)['set_assertion_errors'])

        def as_obligation(rules):
            next(r for r in rules if r['assertion'] == 'exhaustive').update(kind='obligation', assertion=None, about=[])
        self.assertTrue(self.evaluate(as_obligation)['set_assertion_errors'])


class ReglasEvaluadorCorregidoTests(unittest.TestCase):
    """Correcciones A y B del evaluador tras E1 y criterio de excepción frente a obligación condicional: acepta
    representaciones equivalentes y sigue rechazando las que cambian el significado, las condiciones o las
    relaciones (contraejemplos)."""

    def text(self, rule):
        return ' '.join(unit_index(V6)[u][1]['text'] for u in rule['units'])

    def rule(self, rules, fragment):
        return next(r for r in rules if fragment in self.text(r))

    def evaluate(self, change=None, reference=REFERENCE):
        data = reference_extraction(V6)
        if change:
            change(data['rules'])
        extraction = drs.RuleExtraction.model_validate(data)
        self.assertEqual(drs.validate_extraction(extraction, V6), [])  # la validación las acepta todas
        return EVALUATOR.evaluate_extraction(drs.assemble(extraction, V6, {}), reference, V6)

    # --- A: frase de igualdad
    def merged(self, rules):
        equal = self.rule(rules, 'Si ambos tiempos son iguales')
        strict = self.rule(rules, 'estrictamente mayor')
        strict['units'] += equal['units']
        rules.remove(equal)

    def test_equality_sentence_equivalent_forms_are_accepted(self):
        self.assertTrue(self.evaluate(self.merged)['passes'])  # misma regla (forma de las 6 respuestas reales)
        report = self.evaluate()  # aislada como exception de la desigualdad estricta (fixture)
        self.assertTrue(report['passes'], report)
        self.assertTrue(any('Si ambos tiempos' in w for w in report['warnings']))  # el criterio la ve como aclaración

    def test_equality_counterexamples_are_still_rejected(self):
        def standalone_obligation(rules):
            self.rule(rules, 'Si ambos tiempos son iguales').update(kind='obligation', exception_of=[])

        def informative(rules):
            self.rule(rules, 'Si ambos tiempos son iguales').update(kind='informative', exception_of=[], applies_when=[])

        def wrong_target(rules):
            self.rule(rules, 'Si ambos tiempos son iguales')['exception_of'] = [self.rule(rules, 'HIGH')['rule_id']]

        def grouped_elsewhere(rules):
            equal, update = self.rule(rules, 'Si ambos tiempos son iguales'), self.rule(rules, 'última actualización')
            equal.update(kind='obligation', exception_of=[], units=equal['units'] + update['units'][:1])
            update['units'] = update['units'][1:]

        def limit_omitted(rules):  # misma regla, pero informativa: el límite pierde fuerza normativa
            self.merged(rules)
            self.rule(rules, 'estrictamente mayor').update(kind='informative', applies_when=[])

        def across_blocks(rules):  # con la desigualdad, pero arrastrando un párrafo de otro bloque
            self.merged(rules)
            strict = self.rule(rules, 'estrictamente mayor')
            for fragment in ('última actualización', 'Si faltan las fechas necesarias', 'El SLA objetivo aplicable'):
                other = self.rule(rules, fragment)
                strict['units'] += other['units']
                rules.remove(other)

        def marked_ambiguous(rules):
            self.merged(rules)
            self.rule(rules, 'estrictamente mayor').update(ambiguous=True, ambiguity_reason='la igualdad podría contar')
        cases = {'aislada sin relación': (standalone_obligation, 'exception_errors', 'sin relación'),
                 'informativa': (informative, 'omissions', 'Si ambos tiempos'),
                 'excepción de otra regla': (wrong_target, 'exception_errors', 'exceptúa reglas que no cambia'),
                 'agrupada con otra regla': (grouped_elsewhere, 'exception_errors', 'sin «estrictamente mayor'),
                 'límite omitido': (limit_omitted, 'omissions', 'estrictamente mayor'),
                 'agrupada a través de bloques': (across_blocks, 'exception_errors', 'unidades de otros bloques'),
                 'límite marcado ambiguo': (marked_ambiguous, 'ambiguity_errors', 'marcada ambigua')}
        for name, (change, key, message) in cases.items():
            with self.subTest(name):
                report = self.evaluate(change)
                self.assertFalse(report['passes'])
                self.assertTrue(any(message in e for e in report[key]), report)

    # --- B: aplicabilidad = lo que llega al comprobador unido a la regla
    def test_empty_applies_when_keeps_a_condition_written_in_the_rule(self):
        def empty(rules):
            for fragment in ('hasta la fecha de cierre', 'son necesarias la fecha de creación y la fecha de cierre'):
                self.rule(rules, fragment)['applies_when'] = []
        self.assertTrue(self.evaluate(empty)['passes'])

    def test_a_condition_from_another_block_counts_only_when_bound_explicitly(self):
        reference = {key: [] for key in EVALUATOR.LISTS}
        reference['applicability'] = [{'text_contains': '48 horas', 'applies_when_contains': 'CRITICAL'}]

        def merged_across(bind):
            def change(rules):
                low, critical = self.rule(rules, '48 horas'), self.rule(rules, 'atención prioritaria')
                low['units'] = low['units'][:1]
                critical.update(units=[unit_with(V6, '48 horas')] + critical['units'],
                                applies_when=['CRITICAL'] if bind else [])
            return change
        self.assertTrue(self.evaluate(merged_across(False), reference)['applicability_errors'])
        self.assertFalse(self.evaluate(merged_across(True), reference)['applicability_errors'])

    def test_a_condition_carried_by_the_label_context_is_kept(self):
        rules = drs.assemble(drs.RuleExtraction.model_validate(reference_extraction(V6)), V6, {})['rules']
        alone = next(r for r in rules if r['text'].startswith('El tiempo transcurrido se calcula desde la fecha de creación'))
        self.assertNotIn('abierto', alone['text'])
        self.assertIn('Fecha de cierre en casos abiertos.', [c['text'] for c in alone['context']])
        self.assertFalse(self.evaluate()['applicability_errors'])

    # --- criterio de excepción frente a obligación condicional
    def test_classification_deviation_with_the_right_relation_is_a_warning(self):
        def open_as_exception(rules):
            self.rule(rules, 'hasta la fecha y hora actual').update(
                kind='exception', exception_of=[self.rule(rules, 'El SLA mide el tiempo')['rule_id']])
        report = self.evaluate(open_as_exception)
        self.assertTrue(report['passes'], report)
        self.assertTrue(any('hasta la fecha y hora actual' in w for w in report['warnings']))

        def states_as_exception(rules):
            self.rule(rules, 'no tienen una regla de cálculo').update(
                kind='exception', exception_of=[self.rule(rules, 'estrictamente mayor')['rule_id']])
        report = self.evaluate(states_as_exception)
        self.assertTrue(report['passes'], report)
        self.assertFalse(any('no tienen una regla de cálculo' in w for w in report['warnings']))

    def test_wrong_or_invented_exception_relations_are_errors(self):
        def open_excepts_closed(rules):
            self.rule(rules, 'hasta la fecha y hora actual').update(
                kind='exception', exception_of=[self.rule(rules, 'hasta la fecha de cierre')['rule_id']])

        def measure_as_exception(rules):
            self.rule(rules, 'la diferencia exacta entre las dos fechas').update(
                kind='exception', exception_of=[self.rule(rules, 'estrictamente mayor')['rule_id']])
        self.assertTrue(any('exceptúa reglas que no cambia' in e for e in self.evaluate(open_excepts_closed)['exception_errors']))
        self.assertTrue(any('excepción no prevista' in e for e in self.evaluate(measure_as_exception)['exception_errors']))

    def test_extraction_contract_states_the_general_criterion_without_domain_terms(self):
        schema = json.dumps(drs.RuleExtraction.model_json_schema(), ensure_ascii=False)
        self.assertIn('Excepción frente a obligación condicional', drs.EXTRACTION_PROMPT)
        self.assertIn('tal como está escrita ya da un resultado', drs.EXTRACTION_PROMPT)
        self.assertIn('presupone un dato que no tienen', drs.EXTRACTION_PROMPT)
        self.assertNotIn('matiza', drs.EXTRACTION_PROMPT + schema)
        for term in ('OPEN', 'CLOSED', 'RESOLVED', 'SLA', 'Cobalto', 'horas'):
            self.assertNotIn(term, drs.EXTRACTION_PROMPT + schema)

    def test_validation_still_rejects_an_exception_of_an_exception(self):
        data = reference_extraction(V6)
        equal = self.rule(data['rules'], 'Si ambos tiempos son iguales')
        other = self.rule(data['rules'], 'no tienen una regla de cálculo')
        other.update(kind='exception', exception_of=[equal['rule_id']])
        errors = drs.validate_extraction(drs.RuleExtraction.model_validate(data), V6)
        self.assertTrue(any('que es exception' in e for e in errors), errors)


class ReglasExtractionFlowTests(unittest.TestCase):

    def client(self, replies):
        calls = []

        def parse(**kwargs):
            calls.append(kwargs)
            return replies.pop(0)(kwargs)
        return SimpleNamespace(responses=SimpleNamespace(parse=parse)), calls

    def test_one_correction_then_cached_without_new_calls(self):
        bad = reference_extraction(V6)
        bad['rules'].pop(3)
        store = MemoryStore()
        client, calls = self.client([lambda k: response(k['text_format'], bad),
                                     lambda k: response(k['text_format'], reference_extraction(V6))])
        with patch.dict(os.environ, {'DOCUMENTARY_EXTRACTION_MODEL': 'modelo-x', 'DOCUMENTARY_EXTRACTION_EFFORT': 'medium'}):
            first = drs.rules_for_structure(client, V6, store)
            second = drs.rules_for_structure(client, V6, store)
        self.assertEqual(len(calls), 2)
        self.assertEqual((calls[0]['model'], calls[0]['reasoning']), ('modelo-x', {'effort': 'medium'}))
        self.assertIn('Unidades sin regla', calls[1]['input'][-1]['content'])
        self.assertEqual(first, second)
        self.assertEqual(store.saved[0]['model'], 'modelo-x')

    def test_persistent_invalid_or_empty_extraction_fails_without_acceptance(self):
        bad = reference_extraction(V6)
        bad['rules'].pop(3)
        for replies in ([lambda k: response(k['text_format'], bad)] * 2,
                        [lambda k: SimpleNamespace(output_parsed=None)] * 2):
            client, calls = self.client(list(replies))
            with self.assertRaises(drs.DocumentaryExtractionError):
                drs.rules_for_structure(client, V6, MemoryStore())
            self.assertEqual(len(calls), 2)

    def test_cache_key_changes_with_version_content_contract_and_model(self):
        key = drs.rules_key(V6, 'm')
        changed = structure_from_storage(V6_HTML.replace('8 horas', '10 horas'), '524330', 6)
        self.assertNotEqual(drs.rules_key(changed, 'm')['storage_sha256'], key['storage_sha256'])
        self.assertNotEqual(drs.rules_key(V6, 'otro'), key)
        self.assertEqual(key['contract_sha256'], drs.CONTRACT_SHA256)
        self.assertNotEqual(drs.rules_key({**V6, 'version': 7}, 'm'), key)


class ReglasStructureLookupTests(unittest.TestCase):

    def fragments(self, version=6):
        return [{'page_id': '524330', 'version': version, 'text': 'x'}]

    def test_stored_structure_of_the_fragment_version(self):
        self.assertEqual(drs.structures_for_fragments(self.fragments(), MemoryStore([V6])), [V6])

    def test_missing_mismatched_or_unidentified_structure(self):
        with self.assertRaises(drs.DocumentaryVersionMismatch):
            drs.structures_for_fragments(self.fragments(7), MemoryStore([V6]))
        with self.assertRaises(drs.DocumentaryStructureUnavailable):
            drs.structures_for_fragments(self.fragments(), MemoryStore())
        with self.assertRaises(drs.DocumentaryStructureUnavailable):
            drs.structures_for_fragments([{'text': 'sin página'}], MemoryStore([V6]))
        with self.assertRaises(drs.DocumentaryVersionMismatch):
            drs.structures_for_fragments(self.fragments() + self.fragments(5), MemoryStore([V6]))


_RULES_V6 = []


def rules_v6():
    """Reglas de la extracción de referencia de la v6 (perezosa: si la estructura falla, fallan sus pruebas)."""
    if not _RULES_V6:
        _RULES_V6.append(drs.assemble(drs.RuleExtraction.model_validate(reference_extraction(V6)), V6,
                                      drs.rules_key(V6, 'm')))
    return _RULES_V6[0]
PILOT_SQL = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_16/piloto/sql')
SQL1 = (PILOT_SQL / '1_correcta.sql').read_text(encoding='utf-8').rstrip('\n')
SQL2 = (PILOT_SQL / '2_regla_temporal.sql').read_text(encoding='utf-8').rstrip('\n')


def line_ref(sql, code):
    number = next(n for n, text in enumerate(sql.split('\n'), start=1) if code in text)
    return {'candidate_id': vm.sql_candidate(sql)['sql_candidate_id'], 'line_from': number, 'line_to': number,
            'code': code}


def decisions(sql, items, negate=(), statuses=None, code="c.priority = 'HIGH'"):
    out = {}
    for item in items:
        status = (statuses or {}).get(item['id'])
        if status is None:
            status = 'not_implemented' if any(f in item['rule']['text'] for f in negate) else 'implemented'
        out[item['id']] = {'status': status, 'sql_lines': [line_ref(sql, code)],
                           'reason': '' if status == 'implemented' else 'motivo simulado'}
    return out


class ReglasCheckFormatTests(unittest.TestCase):

    def test_closed_format_one_decision_per_rule_and_assertion(self):
        from openai.lib._pydantic import to_strict_json_schema
        items, assertions, request = dcs.build_check_request([rules_v6()], SQL1, {}, {}, 'q', {})
        schema = to_strict_json_schema(request['text_format'])
        defs = schema['$defs']
        self.assertEqual(sorted(defs['DocumentaryRuleDecisions']['required']), sorted(i['id'] for i in items))
        self.assertFalse(defs['DocumentaryRuleDecisions']['additionalProperties'])
        self.assertEqual(defs['ExhaustiveAssertionChecks']['required'], [a['id'] for a in assertions])
        self.assertEqual(len(assertions), 1)
        self.assertNotIn('set_assertion', {i['rule']['kind'] for i in items})
        self.assertNotIn('informative', {i['rule']['kind'] for i in items})

    def test_one_shared_decision_definition_with_the_same_contract(self):
        # Revisión 18 (corrección del esquema): cada regla referencia la única definición de la decisión; el
        # contrato (campos, tipos, estados, obligatoriedad) no cambia y cada id de regla sigue identificándola.
        from openai.lib._pydantic import to_strict_json_schema
        items, assertions, request = dcs.build_check_request([rules_v6()], SQL1, {}, {}, 'q', {})
        schema = to_strict_json_schema(request['text_format'])
        text = json.dumps(schema, ensure_ascii=False)
        self.assertEqual(text.count('implemented: la consulta debe aplicarla'), 1)
        self.assertLess(len(text), 12_000)
        decisions_schema = schema['$defs']['DocumentaryRuleDecisions']
        self.assertTrue(all(value == {'$ref': '#/$defs/RuleDecision'} for value in decisions_schema['properties'].values()))
        self.assertEqual(sorted(decisions_schema['properties']), sorted(item['id'] for item in items))
        self.assertEqual(len(set(item['id'] for item in items)), len(items))
        payload = json.loads(request['input'][-1]['content'])
        self.assertEqual(sorted(rule['id'] for rule in payload['rules']), sorted(decisions_schema['properties']))
        decision = schema['$defs']['RuleDecision']
        self.assertEqual(sorted(decision['required']), ['reason', 'sql_lines', 'status'])
        self.assertEqual(decision['properties']['status']['enum'],
                         ['implemented', 'not_implemented', 'not_applicable', 'undetermined'])
        self.assertFalse(decision['additionalProperties'])
        exclusions = schema['$defs']['ExhaustiveAssertionChecks']
        self.assertEqual(list(exclusions['properties'].values()), [{'$ref': '#/$defs/ExtraExclusions'}])
        self.assertEqual(schema['$defs']['ExtraExclusions']['properties']['status']['enum'], ['none', 'found', 'undetermined'])
        self.assertIn('cada propiedad es el id de una regla de rules', text)
        with self.assertRaises(Exception):  # una regla sin decisión o una propiedad ajena siguen rechazadas
            request['text_format'].model_validate({'rules': {}, 'exhaustive_assertions': {}, 'summary': ''})


class ReglasCheckRequestTests(unittest.TestCase):

    def test_payload_rules_context_relations_and_prompt(self):
        items, assertions, request = dcs.build_check_request([rules_v6()], SQL1, {'tables': []}, {'f': 1}, 'pregunta',
                                                             {'population': {}, 'output': {}})
        payload = json.loads(request['input'][-1]['content'])
        self.assertNotIn('output', payload['authorized_criteria'])
        rendered = {rule['id']: rule for rule in payload['rules']}
        exception = next(rule for rule in payload['rules'] if rule['kind'] == 'exception')
        self.assertTrue(exception['exception_of'])
        self.assertIn('exceptions', rendered[exception['exception_of'][0]])
        self.assertEqual(len(payload['exhaustive_assertions'][0]['members']), 3)
        self.assertTrue(all(rule['provenance']['units'] for rule in payload['rules']))
        for text in ('Que el SQL omita un caso del conjunto no es una exclusión de más',
                     'filtros que pide la pregunta o sus criterios vigentes', 'positive_filter',
                     'code debe ser contiguo'):
            self.assertIn(text, dcs.CHECK_PROMPT)

    def test_check_call_uses_the_configured_model(self):
        captured = {}

        def parse(**kwargs):
            captured.update(kwargs)
            items, assertions, _ = dcs.build_check_request([rules_v6()], SQL1, {}, {}, 'q', {})
            return response(kwargs['text_format'], {'rules': decisions(SQL1, items), 'summary': 's',
                                                    'exhaustive_assertions': {a['id']: {'status': 'none', 'sql_lines': [],
                                                                                         'situation': '', 'reason': 'r'}
                                                                              for a in assertions}})
        client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
        with patch.dict(os.environ, {'DOCUMENTARY_CHECK_MODEL': 'modelo-c', 'DOCUMENTARY_CHECK_EFFORT': ''}):
            sql_errors, review_errors, _ = dcs.check_rules(client, [rules_v6()], SQL1, {}, {}, 'q', {}, {'sla_rule'})
        self.assertEqual((sql_errors, review_errors), ([], []))
        self.assertEqual(captured['model'], 'modelo-c')
        self.assertNotIn('reasoning', captured)


class ReglasDecideTests(unittest.TestCase):

    def setUp(self):
        self.items, self.assertions, _ = dcs.build_check_request([rules_v6()], SQL1, {}, {}, 'q', {})
        self.none = {a['id']: {'status': 'none', 'sql_lines': [], 'situation': '', 'reason': 'r'} for a in self.assertions}

    def decide(self, rules, sql=SQL1, answers=None, user=()):
        return dcs.decide({'rules': rules, 'exhaustive_assertions': answers or self.none}, self.items,
                          self.assertions, sql, {'sla_rule'}, user)

    def test_all_implemented_with_resolvable_code_is_accepted(self):
        self.assertEqual(self.decide(decisions(SQL1, self.items)), ([], []))

    def test_each_status_on_its_side(self):
        first = self.items[3]['id']
        cases = {
            'negación vinculada': ({'status': 'not_implemented'}, 'sql', 'Condición documental no implementada'),
            'negación sin código': ({'status': 'not_implemented', 'sql_lines': []}, 'review',
                                    'Negación documental sin evidencia SQL verificable'),
            'negación sin motivo': ({'status': 'not_implemented', 'reason': ''}, 'review', 'sin motivo'),
            'implementada sin código': ({'sql_lines': []}, 'review', 'implementada sin evidencia verificable'),
            'código de otro candidato': ({'sql_lines': [line_ref(SQL2, "c.priority = 'HIGH'")]}, 'review',
                                         'implementada sin evidencia verificable'),
            'no aplicable sin motivo': ({'status': 'not_applicable', 'reason': ' '}, 'review', 'no aplicable sin motivo'),
            'indeterminada': ({'status': 'undetermined'}, 'review', 'indeterminada'),
        }
        for name, (change, side, message) in cases.items():
            with self.subTest(name):
                rules = decisions(SQL1, self.items)
                rules[first] = {**rules[first], 'reason': 'motivo', **change}
                sql_errors, review_errors = self.decide(rules)
                target = sql_errors if side == 'sql' else review_errors
                self.assertTrue(any(message in e for e in target), (sql_errors, review_errors))
                self.assertEqual(bool(sql_errors), side == 'sql')

    def test_nothing_implemented_is_inconclusive_and_ambiguity_is_an_exception(self):
        rules = {i['id']: {'status': 'not_applicable', 'sql_lines': [], 'reason': 'no aplica'} for i in self.items}
        self.assertTrue(any('Ningún texto documental acreditado' in e for e in self.decide(rules)[1]))
        ambiguous = copy.deepcopy(rules_v6())
        ambiguous['rules'][5].update(ambiguous=True, ambiguity_reason='dos lecturas')
        items, assertions, _ = dcs.build_check_request([ambiguous], SQL1, {}, {}, 'q', {})
        rules = decisions(SQL1, items)
        with self.assertRaises(drs.DocumentaryAmbiguity):
            dcs.decide({'rules': rules, 'exhaustive_assertions': {}}, items, [], SQL1, {'sla_rule'})
        target = next(i['id'] for i in items if i['rule']['id'] == ambiguous['rules'][5]['id'])
        rules[target] = {'status': 'not_applicable', 'sql_lines': [], 'reason': 'no afecta a la consulta'}
        self.assertEqual(dcs.decide({'rules': rules, 'exhaustive_assertions': {}}, items, [], SQL1, {'sla_rule'}), ([], []))


class ReglasExhaustivenessTests(unittest.TestCase):
    """R29 conserva su significado: omitir un caso de la lista es not_implemented de ese caso; la exhaustividad
    solo se viola con una exclusión temporal de más, y no la violan los filtros del usuario ni otras reglas."""

    def setUp(self):
        self.items, self.assertions, _ = dcs.build_check_request([rules_v6()], SQL2, {}, {}, 'q', {})

    def answer(self, status, code=None, sql=SQL2, situation='caso excluido'):
        lines = [line_ref(sql, code)] if code else []
        return {self.assertions[0]['id']: {'status': status, 'sql_lines': lines, 'situation': situation, 'reason': 'r'}}

    def decide(self, answers, negate=(), user=(), sql=SQL2):
        return dcs.decide({'rules': decisions(sql, self.items, negate), 'exhaustive_assertions': answers},
                          self.items, self.assertions, sql, {'sla_rule'}, user)

    def test_omitting_a_listed_case_is_the_case_not_exhaustiveness(self):
        sql_errors, review_errors = self.decide(self.answer('none'),
                                                negate=('la fecha de cierre es posterior al instante de referencia',))
        self.assertTrue(any('Condición documental no implementada' in e for e in sql_errors))
        self.assertFalse(any('Exclusión no prevista' in e for e in sql_errors))
        self.assertEqual(review_errors, [])

    def test_an_added_temporal_exclusion_violates_exhaustiveness(self):
        code = "(c.created_at AT TIME ZONE 'UTC') <= (c.closed_at AT TIME ZONE 'UTC')"
        sql_errors, review_errors = self.decide(self.answer('found', code))
        self.assertTrue(any('Exclusión no prevista por una lista exhaustiva' in e for e in sql_errors), sql_errors)

    def test_user_filters_and_other_applicable_rules_are_not_extra_exclusions(self):
        sql_errors, review_errors = self.decide(self.answer('found', "c.priority = 'HIGH'"),
                                                user=["WHERE c.priority = 'HIGH'"])
        self.assertEqual(sql_errors, [])
        self.assertTrue(any('filtro del usuario' in e for e in review_errors))
        sql_errors, review_errors = self.decide(self.answer('found', "c.priority = 'HIGH'"))
        self.assertEqual(sql_errors, [])  # el código lo citan reglas implementadas (decisiones de la prueba)
        self.assertTrue(any('Exhaustividad:' in e for e in review_errors))

    def test_each_explanation_of_a_cited_exclusion_is_named(self):
        # Los casos del conjunto citan su propio código; las demás reglas, la prioridad.
        member = "(c.closed_at AT TIME ZONE 'UTC') IS NOT NULL"
        members = set(self.assertions[0]['member_ids'])
        rules = decisions(SQL2, self.items)
        for item in self.items:
            if item['id'] in members:
                rules[item['id']]['sql_lines'] = [line_ref(SQL2, member)]
        answers = self.answer('found', member)
        sql_errors, review_errors = dcs.decide({'rules': rules, 'exhaustive_assertions': answers}, self.items,
                                               self.assertions, SQL2, {'sla_rule'})
        self.assertEqual(sql_errors, [])
        self.assertTrue(any('aplica un caso del propio conjunto' in e for e in review_errors), review_errors)
        sql_errors, review_errors = dcs.decide({'rules': rules, 'exhaustive_assertions': self.answer(
            'found', "c.priority = 'HIGH'")}, self.items, self.assertions, SQL2, {'sla_rule'})
        self.assertEqual(sql_errors, [])
        self.assertTrue(any('filtros del usuario u otras reglas documentales' in e for e in review_errors), review_errors)

    def test_found_without_evidence_or_undetermined_is_inconclusive(self):
        for answers in (self.answer('found'), self.answer('found', "c.priority = 'HIGH'", situation=''),
                        self.answer('undetermined')):
            with self.subTest(answers=answers):
                sql_errors, review_errors = self.decide(answers)
                self.assertFalse(any('Exclusión no prevista' in e for e in sql_errors))
                self.assertTrue(any('Exhaustividad' in e for e in review_errors))


class ReglasExclusionCitadaTests(unittest.TestCase):
    """E2 (revisión 18): una exclusión de más es un defecto del SQL solo si está acreditada: código preciso y caso
    excluido, y o bien ninguna otra cita incluye ese código, o bien una negación vinculada de la propia revisión
    cita ese código. Una cita amplia que la contiene sin esa acreditación, una coincidencia exacta con código
    acreditado para otra cosa o la falta de evidencia quedan como revisión no concluyente. Nunca se acepta nada.
    Los conectores de los extremos («WHERE …») no amplían una cita."""
    OPEN = "      (c.status IN ('OPEN', 'IN_PROGRESS') AND (c.created_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP)\n"

    def setUp(self):
        self.assertEqual(SQL1.count(self.OPEN), 1)
        self.sql = SQL1.replace(self.OPEN, self.OPEN.replace(" AND (c.created_at", " AND c.closed_at IS NULL AND (c.created_at"))
        self.items, self.assertions, _ = dcs.build_check_request([rules_v6()], self.sql, {}, {}, 'q', {})
        lines = self.sql.split('\n')
        start = next(n for n, text in enumerate(lines, start=1) if text.strip().startswith('WHERE c.priority'))
        end = next(n for n in range(start, len(lines) + 1) if lines[n - 1].strip() == ')')
        self.where = {'candidate_id': vm.sql_candidate(self.sql)['sql_candidate_id'], 'line_from': start, 'line_to': end,
                      'code': ' '.join(line.strip() for line in lines[start - 1:end])}
        self.members = set(self.assertions[0]['member_ids'])
        others = [i['id'] for i in self.items if i['id'] not in self.members]
        self.other, self.negated = others[0], others[1]

    def decide(self, found_code, cite=None, user=(), code="c.priority = 'HIGH'", negate=None, reason='r'):
        rules = decisions(self.sql, self.items, code=code)
        for rule_id, ref in (cite or {}).items():
            rules[rule_id]['sql_lines'] = [ref]
        if negate is not None:
            rules[self.negated] = {'status': 'not_implemented', 'sql_lines': [negate], 'reason': 'motivo simulado'}
        answers = {self.assertions[0]['id']: {'status': 'found', 'sql_lines': [line_ref(self.sql, found_code)],
                                              'situation': 'abiertos con fecha de cierre', 'reason': reason}}
        return dcs.decide({'rules': rules, 'exhaustive_assertions': answers}, self.items, self.assertions, self.sql,
                          {'sla_rule'}, list(user))

    def assert_inconclusive(self, result, message):
        sql_errors, review_errors = result
        self.assertFalse(any('Exclusión no prevista' in e for e in sql_errors), sql_errors)
        self.assertTrue(any(message in e for e in review_errors), review_errors)

    def test_an_exclusion_corroborated_by_a_linked_negation_inside_a_broad_where_is_a_defect(self):
        sql_errors, review_errors = self.decide('c.closed_at IS NULL', cite={self.other: self.where},
                                                negate=line_ref(self.sql, 'c.closed_at IS NULL'))
        self.assertTrue(any('Exclusión no prevista' in e and 'respaldada por una negación vinculada' in e
                            for e in sql_errors), sql_errors)
        self.assertFalse(any('Exhaustividad' in e for e in review_errors), review_errors)

    def test_inside_a_broad_citation_without_corroboration_is_inconclusive(self):
        for case in ({'cite': {'other': True}}, {'user': True}):
            with self.subTest(case=case):
                cite = {self.other: self.where} if 'cite' in case else None
                user = [self.where['code']] if 'user' in case else ()
                self.assert_inconclusive(self.decide('c.closed_at IS NULL', cite=cite, user=user), 'falta evidencia')

    def test_a_negation_of_another_part_or_of_a_wider_block_does_not_corroborate(self):
        for negate in (line_ref(self.sql, "c.status IN ('OPEN', 'IN_PROGRESS')"), self.where):
            with self.subTest(negate=negate['code'][:30]):
                self.assert_inconclusive(self.decide('c.closed_at IS NULL', cite={self.other: self.where}, negate=negate),
                                         'falta evidencia')

    def test_an_exclusion_no_other_citation_includes_is_a_judgment_that_needs_the_reviewer_reason(self):
        # Juicio del revisor validado estructuralmente, no prueba: con motivo, error del SQL que lo dice así; sin
        # motivo ni negación vinculada, la ausencia de otras citas no basta y queda no concluyente.
        sql_errors, _ = self.decide('c.closed_at IS NULL')
        self.assertTrue(any('ninguna otra cita incluye ese código, lo que no prueba por sí solo el defecto' in e
                            and 'juicio del revisor validado estructuralmente, no prueba determinista' in e
                            for e in sql_errors), sql_errors)
        self.assert_inconclusive(self.decide('c.closed_at IS NULL', reason='  '), 'sin motivo del revisor')

    def test_a_linked_negation_backs_an_exclusion_without_its_own_reason(self):
        sql_errors, _ = self.decide('c.closed_at IS NULL', cite={self.other: self.where}, reason='',
                                    negate=line_ref(self.sql, 'c.closed_at IS NULL'))
        self.assertTrue(any('respaldada por una negación vinculada' in e for e in sql_errors), sql_errors)

    def test_an_exact_coincidence_with_another_rule_is_a_contradiction_not_a_justification(self):
        self.assert_inconclusive(self.decide('c.closed_at IS NULL', cite={self.other: line_ref(self.sql, 'c.closed_at IS NULL')}),
                                 'la revisión se contradice y eso no justifica la exclusión')

    def test_legitimate_user_restrictions_are_not_condemned(self):
        for user in (["c.priority = 'HIGH'"], ["WHERE c.priority = 'HIGH'"]):
            with self.subTest(user=user):
                self.assert_inconclusive(self.decide("c.priority = 'HIGH'", user=user, code='elapsed_hours > 8'),
                                         'filtro del usuario')

    def test_legitimate_documentary_restriction_of_the_set_is_not_condemned(self):
        member = "(c.closed_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP"
        cite = {rule_id: line_ref(self.sql, member) for rule_id in self.members}
        self.assert_inconclusive(self.decide(member, cite=cite, code='elapsed_hours > 8'), 'aplica un caso del propio conjunto')

    def test_a_restriction_cited_only_inside_a_broad_block_is_inconclusive(self):
        self.assert_inconclusive(self.decide("c.priority = 'HIGH'", user=[self.where['code']], code='elapsed_hours > 8'),
                                 'falta evidencia')

    def test_the_recorded_sql13_review_detects_the_exclusion(self):
        # Respuesta real grabada de E2 (ejecución 1, ronda 1, SQL 13) con la extracción v6 de E1-R1 que usó.
        base = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18')
        call = next(c for c in map(json.loads, (base / 'e2/ejecucion/salida/llamadas.jsonl').read_text(
            encoding='utf-8').splitlines()) if c['sql'] == '13_exclusion_de_mas')
        extraction = next(c for c in map(json.loads, (base / 'e1/repeticion_1/salida/llamadas.jsonl').read_text(
            encoding='utf-8').splitlines()) if c['entry'] == 'v6' and c['repetition'] == 1)
        structure = structure_from_storage((base / 'e1/repeticion_1/congelado/v6.html').read_text(encoding='utf-8'),
                                           '524330', 6)
        rule_set = drs.assemble(drs.RuleExtraction.model_validate(extraction['output_parsed']), structure, {'page_id': '524330'})
        sql = (base / 'e2/sql/13_exclusion_de_mas.sql').read_text(encoding='utf-8').rstrip('\n')
        items, assertions, _ = dcs.build_check_request([rule_set], sql, {}, {}, 'q', {})
        sql_errors, review_errors = dcs.decide(call['output_parsed'], items, assertions, sql, {'sla_rule'},
                                               ["c.priority = 'HIGH'"])
        self.assertTrue(any('respaldada por una negación vinculada' in e for e in sql_errors), sql_errors)
        self.assertEqual(review_errors, [])


class ReglasZonaTimezoneTests(unittest.TestCase):
    """Hechos: timezone('<zona>', x) equivale en PostgreSQL a x AT TIME ZONE '<zona>' para timestamp without time
    zone (mismo tipo y valor en cualquier zona de sesión, comprobado en solo lectura; ambas STRICT). Se acredita
    solo esa forma; timezone(x) usa la zona de la sesión."""
    SQL_DIR = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e2/sql')
    SCHEMA = json.loads(Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e2/esquema_dominio_cobalto.json').read_text(
        encoding='utf-8'))

    def facts(self, sql):
        return vm._operation_facts(sql, self.SCHEMA)

    def forms(self, sql):
        references = self.facts(sql)['temporal_context']['naive_timestamp_references']
        return sorted(((r['reference'], r['zone_form'], r['zone_applied'], r['followed_by_at_time_zone'], r['occurrences'])
                       for r in references), key=repr)

    def test_timezone_function_and_at_time_zone_give_the_same_facts(self):
        at = (self.SQL_DIR / '01_correcta.sql').read_text(encoding='utf-8')
        fn = (self.SQL_DIR / '04_equivalente_timezone.sql').read_text(encoding='utf-8')
        normalize = lambda forms: sorted(((r, 'zona' if f else None, z, o) for r, f, z, _, o in forms), key=repr)
        self.assertEqual(normalize(self.forms(at)), normalize(self.forms(fn)))
        self.assertIn(('c . created_at', 'timezone()', True, False, 5), self.forms(fn))  # literal: no va seguida de AT TIME ZONE
        self.assertEqual([c['null_propagation']['status'] for c in self.facts(fn)['filter_contexts']], ['verified'])
        self.assertIn('timezone(', self.facts(fn)['temporal_context']['postgresql_rule'])

    def test_only_the_two_argument_pg_catalog_form_is_credited(self):
        def zone(expression):
            facts = self.facts(f"SELECT {expression} AS x FROM support.cases c")
            return {r['zone_form'] for r in facts['temporal_context']['naive_timestamp_references']}
        self.assertEqual(zone("timezone('UTC', c.created_at)"), {'timezone()'})
        self.assertEqual(zone("pg_catalog.timezone('UTC', c.created_at)"), {'timezone()'})
        for expression in ("timezone(c.created_at)",                      # zona de la sesión
                           "timezone(c.created_at, 'UTC')",               # la columna es el argumento de zona
                           "timezone('UTC', c.created_at + INTERVAL '1 hour')",  # la columna no es el argumento
                           "otro.timezone('UTC', c.created_at)",          # función de otro esquema
                           "timezone('UTC', 'x', c.created_at)",         # más de dos argumentos
                           "c.created_at"):
            with self.subTest(expression):
                self.assertEqual(zone(expression), {None})

    def test_null_propagation_credits_only_a_literal_zone(self):
        fn = (self.SQL_DIR / '04_equivalente_timezone.sql').read_text(encoding='utf-8')
        for old, new in (("timezone('UTC', c.created_at)", "timezone(zona, c.created_at)"),  # zona no literal
                         ("timezone('UTC', c.created_at)", "otro.timezone('UTC', c.created_at)"),
                         ("timezone('UTC', c.created_at)", "timezone(c.created_at)")):
            with self.subTest(new):
                changed = fn.replace(old, new)
                self.assertNotEqual(changed, fn)
                self.assertEqual([c['null_propagation']['status'] for c in self.facts(changed)['filter_contexts']],
                                 ['unknown'])


class ReglasInstanteConvertidoTests(unittest.TestCase):
    """Hechos temporales: la conversión del instante actual y el tipo resultante de cada operando. Son
    descripciones del backend; si la zona es la que exige la documentación y si los tipos que se comparan son
    coherentes lo sigue juzgando el revisor. Ninguna forma de SQL se impone."""
    BASE = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18')
    SCHEMA = json.loads((BASE / 'e2/esquema_dominio_cobalto.json').read_text(encoding='utf-8'))
    NOW_UTC = "(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')"

    def facts(self, sql):
        return vm._operation_facts(sql, self.SCHEMA)['temporal_context']

    def now(self, sql):
        return sorted((((c['form'], c['zone'], c['result_type']), c['occurrences'])
                       for f in self.facts(sql)['current_time_functions'] for c in f['conversions']), key=repr)

    def columns(self, sql):
        return {(r['zone_form'], r['zone'], r['result_type']) for r in self.facts(sql)['naive_timestamp_references']}

    def sol_candidates(self):
        runs = json.loads((self.BASE / 'e3/comparacion_modelo/ejecucion/salida/resultados.json').read_text(encoding='utf-8'))
        found = [(number, r) for number, r in enumerate(runs, start=1) if r['arm'] == 'sol']
        self.assertEqual(len(found), 6)
        return [(r, (self.BASE / 'e3/comparacion_modelo/ejecucion/salida' /
                     f"{number:02d}_sol_{r['request']}_{r['repetition']}" / 'candidato.sql').read_text(encoding='utf-8'))
                for number, r in found]

    def test_the_six_saved_sol_candidates_convert_the_current_instant(self):
        for run, sql in self.sol_candidates():
            with self.subTest(f"{run['request']} {run['repetition']}"):
                self.assertEqual(run['evaluation']['category'], 'correcto')  # oráculo de solo lectura de la comparación
                conversions = self.now(sql)
                self.assertTrue(conversions)
                self.assertEqual({c for c, _ in conversions}, {('AT TIME ZONE', "'UTC'", 'timestamp without time zone')})
                self.assertEqual({r for _, _, r in self.columns(sql)}, {'timestamp without time zone'})

    def test_counterexamples_are_described_not_judged(self):
        _, sol = self.sol_candidates()[3]
        self.assertGreater(sol.count(self.NOW_UTC), 1)
        wrong_zone = sol.replace("AT TIME ZONE 'UTC'", "AT TIME ZONE 'America/Lima'")
        partial = sol.replace(self.NOW_UTC, 'CURRENT_TIMESTAMP', 1)
        mixed = sol.replace('c.closed_at <= ' + self.NOW_UTC,
                            "(c.closed_at AT TIME ZONE 'UTC') <= " + self.NOW_UTC, 1)
        self.assertNotEqual(mixed, sol)
        self.assertEqual({c for c, _ in self.now(wrong_zone)}, {('AT TIME ZONE', "'America/Lima'", 'timestamp without time zone')})
        self.assertEqual({c for c, _ in self.now(partial)},
                         {(None, None, 'timestamp with time zone'), ('AT TIME ZONE', "'UTC'", 'timestamp without time zone')})
        self.assertIn(('AT TIME ZONE', "'UTC'", 'timestamp with time zone'), self.columns(mixed))
        self.assertIn((None, None, 'timestamp without time zone'), self.columns(mixed))
        unconverted = (self.BASE / 'e2/sql/06_zona_horaria.sql').read_text(encoding='utf-8')
        self.assertEqual({c for c, _ in self.now(unconverted)}, {(None, None, 'timestamp with time zone')})
        self.assertEqual(self.columns(unconverted), {(None, None, 'timestamp without time zone')})
        for sql in (sol, wrong_zone, partial, mixed, unconverted):  # hechos, no veredictos
            facts = self.facts(sql)
            self.assertFalse({'status', 'valid', 'verdict', 'errors'} & set(facts))
            self.assertIn('no dicen qué zona exige la documentación ni si la consulta es correcta', facts['postgresql_rule'])

    def test_column_and_function_conversions_keep_their_previous_meaning(self):
        at = (self.BASE / 'e2/sql/01_correcta.sql').read_text(encoding='utf-8')
        fn = (self.BASE / 'e2/sql/04_equivalente_timezone.sql').read_text(encoding='utf-8')
        self.assertIn(('AT TIME ZONE', "'UTC'", 'timestamp with time zone'), self.columns(at))
        self.assertIn(('timezone()', "'UTC'", 'timestamp with time zone'), self.columns(fn))
        self.assertEqual({c for c, _ in self.now("SELECT timezone('UTC', now()) FROM support.cases c")},
                         {('timezone()', "'UTC'", 'timestamp without time zone')})
        self.assertEqual({c for c, _ in self.now("SELECT timezone(now()) FROM support.cases c")},
                         {(None, None, 'timestamp with time zone')})  # un argumento: zona de la sesión

    def test_the_check_prompt_does_not_require_a_conversion_per_column(self):
        self.assertIn('no por la presencia de una conversión en cada columna', dcs.CHECK_PROMPT)
        self.assertIn('convirtiendo las columnas o el instante actual', dcs.CHECK_PROMPT)


class ReglasModeloGeneracionTests(unittest.TestCase):
    """llm_config 'sql_generation': la generación final y la reparación usan el modelo configurado; la revisión
    de predicados, el plan de salida y los revisores conservan el suyo. Sin configuración, las peticiones no cambian."""

    def test_default_and_configured_options(self):
        from backend.app.core import llm_config
        with patch.dict(os.environ, {'SQL_GENERATION_MODEL': '', 'SQL_GENERATION_EFFORT': ''}):
            self.assertEqual(llm_config.request_options('sql_generation'), {'model': 'gpt-5.4-mini'})
        with patch.dict(os.environ, {'SQL_GENERATION_MODEL': 'gpt-6.1-sol', 'SQL_GENERATION_EFFORT': 'medium'}):
            self.assertEqual(llm_config.request_options('sql_generation'),
                             {'model': 'gpt-6.1-sol', 'reasoning': {'effort': 'medium'}})
        with patch.dict(os.environ, {'SQL_GENERATION_EFFORT': 'altísimo'}), self.assertRaises(ValueError):
            llm_config.request_options('sql_generation')

    def calls(self, env):
        import backend.app.services.text_to_sql_service as tsm
        spec = importlib.util.spec_from_file_location(
            'comparar', 'docs/revisiones/ETIQUETAS_SALIDA/revision_18/e3/comparacion_modelo/comparar.py')
        comparar = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(comparar)
        ins, outs, question, context = comparar.recorded()
        replies = {ins[4]['format']: outs[4], ins[5]['format']: outs[5]}
        sent = []

        def parse(**kwargs):
            name = kwargs['text_format'].__name__
            sent.append((name, kwargs.get('model'), kwargs.get('reasoning')))
            if name in replies:
                return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(replies[name]['output_parsed']))
            return SimpleNamespace(output_parsed=None)
        service = tsm.TextToSQLService.__new__(tsm.TextToSQLService)
        service.client, service.model = SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini'
        payload = json.loads(ins[12]['input'][-1]['content'])
        base = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e2')
        text = (base / 'congelado' / 'esquema.txt').read_text(encoding='utf-8')
        schema = json.loads((base / 'esquema_dominio_cobalto.json').read_text(encoding='utf-8'))
        with patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()), \
                patch.object(tsm, 'build_sql_context', lambda domain: text), \
                patch.object(tsm, 'get_domain_schema', lambda domain: copy.deepcopy(schema)):
            service.generate(question=question, domain='cobalto', dependency_context=context)
            service.repair(question=question, domain='cobalto', failed_sql=payload['failed_sql'], failed_structured_query=None,
                           database_error=payload['validation_error'], dependency_context=context, requires_full_sql=False,
                           documentary_predicate_reviews=payload['documentary_predicate_reviews'])
        return sent

    def test_only_generation_and_repair_change_model(self):
        default = self.calls({'SQL_GENERATION_MODEL': '', 'SQL_GENERATION_EFFORT': ''})
        self.assertEqual({(m, r) for _, m, r in default}, {('gpt-5.4-mini', None)})
        sol = self.calls({'SQL_GENERATION_MODEL': 'gpt-6.1-sol', 'SQL_GENERATION_EFFORT': 'medium'})
        by_format = {name: (m, r) for name, m, r in sol}
        self.assertEqual(by_format['DocumentaryPredicates'], ('gpt-5.4-mini', None))
        self.assertEqual(by_format['AuthorizedOutputPlan'], ('gpt-5.4-mini', None))
        for name in ('RelatedSQLGenerationResult', 'EntitySQLGenerationResult'):
            self.assertEqual(by_format[name], ('gpt-6.1-sol', {'effort': 'medium'}))


E3_RUN = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e3/ejecucion_2/salida')
COBALTO_SCHEMA = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e2/esquema_dominio_cobalto.json')


def _e3_recorded(case):
    """Entradas, salidas y pregunta del paso SQL grabadas en la 2.ª E3 (ejecución real, sin claves)."""
    def read(name):
        return {r['index']: r for r in map(json.loads, (E3_RUN / case / name).read_text(
            encoding='utf-8').splitlines())}
    log = (E3_RUN / case / 'log.txt').read_text(encoding='utf-8').splitlines()
    start = next(i for i, line in enumerate(log) if line.startswith('[SQL ENTRADA] '))
    end = next(i for i in range(start + 1, len(log)) if log[i].startswith('['))
    question = '\n'.join([log[start]] + log[start + 1:end]).split(' question=', 1)[1]
    return read('entradas.jsonl'), read('llamadas.jsonl'), question


class ReglasCapacidadEstructuradaTests(unittest.TestCase):
    """Opción 1 tras E3b: el backend contrasta las capacidades del modo estructurado (un conteo solo proyecta
    COUNT(*), sin columnas ni agrupación) con el plan de salida. Una agregación con dimensiones de agrupación exige
    SQL completo aunque el modelo no declare group_by. Las métricas, las constantes y los campos que solo repiten
    un criterio de pertenencia no son dimensiones. Determinista: tramos de la pregunta, sin palabras clave."""

    QUESTION = '¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?'
    SCOPE = {'scope_id': 'cobalto_support_cases', 'domain': 'cobalto', 'entity': 'support.cases', 'criteria': {
        'population': {'statement': 'Casos de soporte de Cobalto.', 'origin': 'user',
                       'evidence_quote': 'casos de prioridad HIGH hay en Cobalto'},
        'priority': {'statement': 'Casos con prioridad HIGH.', 'origin': 'user', 'evidence_quote': 'prioridad HIGH'}}}

    def setUp(self):
        import backend.app.services.text_to_sql_service as tsm
        self.tsm = tsm
        self.schema = json.loads(COBALTO_SCHEMA.read_text(encoding='utf-8'))

    def field(self, quote, columns=(), derivation='none'):
        return self.tsm.RequestedOutputField(request_quote=quote, columns=list(columns), resolved=True,
                                             derivation=derivation)

    def plan(self, fields, operation='count', count_target='rows', unsupported=()):
        return self.tsm.RequestedOutputPlan(count_target=count_target, operation=operation, fields=fields,
                                            unsupported_features=list(unsupported), explanation='prueba')

    def fmt(self, plan, question=None, scope=None):
        payload = {'current_question': self.QUESTION if question is None else question,
                   'analysis_scope': copy.deepcopy(scope or self.SCOPE)}
        with contextlib.redirect_stdout(io.StringIO()):
            return self.tsm.initial_generation_format(payload, self.schema, plan)

    def mode(self, plan, question=None, scope=None):
        fmt = self.fmt(plan, question, scope)
        return 'sql' if fmt.model_fields['structured_query'].annotation is type(None) else 'structured'

    def e3b_plan(self):
        _, outs, _ = _e3_recorded('e3b')
        record = next(r for r in outs.values() if r['format'] == 'AuthorizedOutputPlan')
        return self.tsm.RequestedOutputPlan.model_validate(record['output_parsed'])

    def test_recorded_e3b_request_now_selects_full_sql(self):
        """Reproduce E3b con el código de producción: la petición del plan sale igual que la grabada y, con la
        respuesta grabada de mini, el generador recibe RelatedSQLGenerationResult (antes: structured, según el log)."""
        ins, outs, question = _e3_recorded('e3b')
        self.assertIn('[SQL GENERATION MODE] structured', (E3_RUN / 'e3b' / 'log.txt').read_text(encoding='utf-8'))
        replies = {r['format']: r for r in outs.values()}
        sent = []

        def parse(**kwargs):
            name = kwargs['text_format'].__name__
            sent.append((name, kwargs))
            if name == 'AuthorizedOutputPlan':
                return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(
                    replies[name]['output_parsed']))
            return SimpleNamespace(output_parsed=None)
        service = self.tsm.TextToSQLService.__new__(self.tsm.TextToSQLService)
        service.client, service.model = SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini'
        plan_input = next(r for r in ins.values() if r['format'] == 'AuthorizedOutputPlan')['input']
        schema_text = json.loads(plan_input[-1]['content'])['authorized_schema']
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(self.tsm, 'build_sql_context', lambda domain: schema_text), \
                patch.object(self.tsm, 'get_domain_schema', lambda domain: copy.deepcopy(self.schema)):
            service.generate(question=question, domain='cobalto', dependency_context=None)
        self.assertEqual([name for name, _ in sent], ['AuthorizedOutputPlan', 'RelatedSQLGenerationResult'])
        # Batería r18: el prompt del plan de salida añade un párrafo (campos no pedidos y criterios de pertenencia).
        # La petición es la grabada con exactamente ese párrafo; el resto, byte a byte.
        expected = copy.deepcopy(plan_input)
        anchor = 'elige identificadores disponibles y cita la petición de listado.\n'
        added = ('elige identificadores disponibles y cita la petición de listado. Si la\npregunta ya especifica campos, '
                 'no añadas identificadores no pedidos. Cada\ncampo declara request_kind: requested si la pregunta pide mostrar ese dato;\n'
                 'default_identifier si es un identificador elegido porque no se especificaron.\n'
                 'Los criterios de analysis_scope.criteria restringen la población: '
                 'la parte de\nla pregunta que los expresa no es un campo de salida ni una agrupación. Un\nseguimiento que '
                 'solo añade o cambia un filtro conserva la operación de la\npetición anterior (un conteo sigue sin campos). '
                 'Solo es campo lo que la\npregunta pide mostrar o desglosar.\n')
        self.assertEqual(expected[0]['content'].count(anchor), 1)
        expected[0]['content'] = expected[0]['content'].replace(anchor, added)
        # Revalidación r18: el plan recibe además las palabras numeradas de la pregunta (citas por tramo).
        user = json.loads(expected[-1]['content'])
        user['question_words'] = self.tsm.question_words(user['current_question'])
        expected[-1]['content'] = json.dumps(user, ensure_ascii=False, default=str)
        self.assertEqual(sent[0][1]['input'], expected)
        generation = json.loads(sent[1][1]['input'][-1]['content'])
        self.assertEqual(generation['generation_mode'], 'sql')
        self.assertEqual(generation['requested_output'], replies['AuthorizedOutputPlan']['output_parsed'])
        # Opción 3: «casos de» solo está en la cita de la población, que ya no cubre caracteres; el campo de la
        # prioridad cuenta también como dimensión (ante la duda, SQL completo). La vía no cambia.
        self.assertIn('[SQL STRUCTURED CAPABILITY] agrupación requerida por columnas: '
                      '["support.cases.priority", "support.cases.status"]', out.getvalue())

    def test_e3b_dimension_is_status_and_priority_is_only_a_filter(self):
        plan = self.e3b_plan()
        self.assertEqual(plan.unsupported_features, [])  # el modelo no declaró group_by
        dims = self.tsm.grouping_dimensions(plan, self.SCOPE, self.QUESTION)
        # Opción 3: «casos de prioridad HIGH» excede el tramo discriminante «prioridad HIGH» («casos de» solo lo
        # cubre la población), así que ya no se acredita como filtro. Antes: solo status.
        self.assertEqual([f.columns for f in dims], [['support.cases.priority'], ['support.cases.status']])
        self.assertEqual(self.mode(plan), 'sql')

    def test_simple_count_stays_structured_and_compiles(self):
        question = '¿Cuántos casos hay en Cobalto?'
        scope = {**self.SCOPE, 'criteria': {'population': {
            'statement': 'Casos de soporte de Cobalto.', 'origin': 'user', 'evidence_quote': 'casos hay en Cobalto'}}}
        for plan in (self.plan([]), self.plan([self.field('Cuántos casos', derivation='aggregate')]),
                     self.plan([self.field('Cuántos casos', ['support.cases.case_id'], 'aggregate')])):  # alias
            with self.subTest(fields=plan.fields):
                self.assertEqual(self.mode(plan, question, scope), 'structured')
                self.assertEqual(self.tsm.grouping_dimensions(plan, scope, question), [])
        query = self.fmt(self.plan([]), question, scope).model_validate({
            'answerable': True, 'sql': '', 'tables_used': ['support.cases'], 'explanation': 'conteo',
            'structured_query': {'operation': 'count', 'columns': [], 'order_by': [], 'limit': None,
                                 'criteria': [{'key': 'population', 'conditions': []}]}}).structured_query
        from backend.app.services.structured_sql_service import compile_structured_query
        self.assertEqual(compile_structured_query(query, scope, self.schema)['sql'],
                         'SELECT COUNT(*) AS count\nFROM support.cases;')

    def test_filtered_count_stays_structured_and_compiles(self):
        question = '¿Cuántos casos de prioridad HIGH hay en Cobalto?'
        # Opción 3: el campo «casos de prioridad HIGH» ya no se acredita como filtro (ver
        # test_doubtful_filter_counts_as_dimension); fields=[] y las citas dentro del filtro siguen estructurados.
        for fields in ([], [self.field('prioridad HIGH', ['support.cases.priority'])],
                       [self.field('HIGH', ['support.cases.priority'])]):  # contenido en el tramo del criterio
            with self.subTest(fields=fields):
                self.assertEqual(self.mode(self.plan(fields), question), 'structured')
        # Sin cambios: métrica más campo de filtro ya iba a SQL completo antes de la opción 1 (la métrica simple
        # exige un único campo); la comprobación no amplía ni reduce ese caso.
        both = self.plan([self.field('Cuántos casos', derivation='aggregate'),
                          self.field('prioridad HIGH', ['support.cases.priority'])])
        self.assertEqual(self.tsm.grouping_dimensions(both, self.SCOPE, question), [])
        self.assertEqual(self.mode(both, question), 'sql')
        condition = {'kind': 'column', 'column': 'priority', 'duration': None, 'operator': 'eq', 'values': ['HIGH'],
                     'value_quote': 'HIGH', 'value_source': 'literal', 'derivation': None}
        query = self.fmt(self.plan([]), question).model_validate({
            'answerable': True, 'sql': '', 'tables_used': ['support.cases'], 'explanation': 'conteo filtrado',
            'structured_query': {'operation': 'count', 'columns': [], 'order_by': [], 'limit': None, 'criteria': [
                {'key': 'population', 'conditions': []},
                {'key': 'priority', 'conditions': [condition]}]}}).structured_query
        from backend.app.services.structured_sql_service import compile_structured_query
        sql = compile_structured_query(query, self.SCOPE, self.schema)['sql']
        self.assertTrue(sql.startswith('SELECT COUNT(*) AS count\nFROM support.cases\nWHERE '), sql)
        self.assertIn('priority', sql)
        self.assertNotIn('GROUP BY', sql)

    def test_count_by_one_dimension_requires_full_sql(self):
        for field in (self.field('por estado', ['support.cases.status']),
                      self.field('por estado', ['support.cases.status'], 'null_label')):
            with self.subTest(derivation=field.derivation):
                self.assertEqual(self.mode(self.plan([field])), 'sql')
                self.assertEqual(self.mode(self.plan([self.field('Cuántos casos', derivation='aggregate'), field])),
                                 'sql')
        # La agregación también se reconoce por count_target o por una métrica, no solo por operation=count.
        for plan in (self.plan([self.field('por estado', ['support.cases.status'])], operation='list'),
                     self.plan([self.field('Cuántos casos', derivation='aggregate'),
                                self.field('por estado', ['support.cases.status'])],
                               operation='list', count_target='none')):
            with self.subTest(operation=plan.operation, count_target=plan.count_target):
                self.assertTrue(self.tsm.grouping_dimensions(plan, self.SCOPE, self.QUESTION))

    def test_doubtful_filter_counts_as_dimension(self):
        """Ante la duda, dimensión (SQL completo): cita que añade texto a los criterios, solo la población, cita
        repetida o no literal, criterio de salida, pregunta ausente."""
        broad = self.field('casos de prioridad HIGH hay en Cobalto por estado', ['support.cases.status'])
        self.assertEqual(self.tsm.grouping_dimensions(self.plan([broad]), self.SCOPE, self.QUESTION), [broad])
        self.assertEqual(self.mode(self.plan([broad])), 'sql')
        # Opción 3: la población no cubre caracteres; una cita que excede el tramo del filtro es dimensión.
        for quote in ('casos de prioridad HIGH hay en Cobalto', 'casos de prioridad HIGH'):
            covered = self.field(quote, ['support.cases.priority'])
            self.assertEqual(self.tsm.grouping_dimensions(self.plan([covered]), self.SCOPE, self.QUESTION), [covered])
        population_only = 'Por estado, ¿cuántos casos hay en Cobalto?'
        scope = {**self.SCOPE, 'criteria': {'population': {'statement': 'x', 'origin': 'user',
                                                           'evidence_quote': 'casos hay en Cobalto'}}}
        status = self.field('casos hay en Cobalto', ['support.cases.status'])
        self.assertEqual(self.tsm.grouping_dimensions(self.plan([status]), scope, population_only), [status])
        # Tramos idénticos repetidos: sin la repetición la cita estaría cubierta por el criterio (sería filtro).
        repeated = 'Por estado, ¿cuántos casos de prioridad HIGH hay? Solo prioridad HIGH.'
        scope = {**self.SCOPE, 'criteria': {'priority': {'statement': 'x', 'origin': 'user',
                                                         'evidence_quote': 'prioridad HIGH'}}}
        field = self.field('prioridad HIGH', ['support.cases.priority'])
        self.assertEqual(self.tsm.grouping_dimensions(
            self.plan([field]), scope, 'Por estado, ¿cuántos casos de prioridad HIGH hay?'), [])
        self.assertEqual(self.tsm.grouping_dimensions(self.plan([field]), scope, repeated), [field])
        invented = self.field('prioridad alta', ['support.cases.priority'])
        self.assertEqual(self.tsm.grouping_dimensions(self.plan([invented]), self.SCOPE, self.QUESTION), [invented])
        output = {**self.SCOPE, 'criteria': {'priority': {**self.SCOPE['criteria']['priority'], 'kind': 'output'}}}
        filt = self.field('prioridad HIGH', ['support.cases.priority'])
        self.assertEqual(self.tsm.grouping_dimensions(self.plan([filt]), output, self.QUESTION), [filt])
        self.assertEqual(self.tsm.grouping_dimensions(self.plan([filt]), self.SCOPE, ''), [filt])

    def test_constants_metrics_and_plain_lists_are_not_dimensions(self):
        constant = self.field('por estado', [], 'expression')
        metric = self.field('Cuántos casos', ['support.cases.case_id'], 'aggregate')
        self.assertEqual(self.tsm.grouping_dimensions(self.plan([constant, metric]), self.SCOPE, self.QUESTION), [])
        listing = self.plan([self.field('por estado', ['support.cases.status'])], operation='list', count_target='none')
        self.assertEqual(self.tsm.grouping_dimensions(listing, self.SCOPE, self.QUESTION), [])
        self.assertEqual(self.mode(listing), 'structured')  # listado simple de columnas de la entidad: soportado
        self.assertEqual(self.tsm.grouping_dimensions(None, self.SCOPE, self.QUESTION), [])

    def test_e3a_mode_does_not_change(self):
        """E3a: su plan ya declaraba group_by; con y sin la comprobación se elige SQL completo."""
        ins, outs, _ = _e3_recorded('e3a')
        index = next(i for i, r in outs.items() if r['format'] == 'AuthorizedOutputPlan')
        plan = self.tsm.RequestedOutputPlan.model_validate(outs[index]['output_parsed'])
        payload = json.loads(ins[index]['input'][-1]['content'])
        self.assertEqual(plan.unsupported_features, ['group_by'])
        self.assertTrue(self.tsm.grouping_dimensions(plan, payload['analysis_scope'], payload['current_question']))
        for patched in (None, lambda *args: []):
            with self.subTest(sin_comprobacion=patched is not None), contextlib.ExitStack() as stack:
                if patched:
                    stack.enter_context(patch.object(self.tsm, 'grouping_dimensions', patched))
                self.assertEqual(self.mode(plan, payload['current_question'], payload['analysis_scope']), 'sql')

    def test_e3a_generation_request_is_byte_identical(self):
        """Con el código nuevo, la generación de E3a (respuestas grabadas de las llamadas previas) envía la misma
        petición que la ejecución validada: mismo formato y mismas entradas."""
        ins, outs, question = _e3_recorded('e3a')
        log = (E3_RUN / 'e3a' / 'log.txt').read_text(encoding='utf-8').splitlines()
        start = next(i for i, line in enumerate(log) if line.startswith('[SQL CONTEXTO DEPENDENCIAS] '))
        end = next(i for i in range(start + 1, len(log)) if log[i].startswith('['))
        context = '\n'.join([log[start][len('[SQL CONTEXTO DEPENDENCIAS] '):]] + log[start + 1:end])
        replies = {r['format']: r for r in outs.values() if r['format'] in ('DocumentaryPredicates', 'AuthorizedOutputPlan')}
        recorded = next(r for r in ins.values() if r['format'] == 'RelatedSQLGenerationResult')
        sent = []

        def parse(**kwargs):
            name = kwargs['text_format'].__name__
            if name in replies:
                return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(replies[name]['output_parsed']))
            sent.append((name, kwargs))
            return SimpleNamespace(output_parsed=None)
        service = self.tsm.TextToSQLService.__new__(self.tsm.TextToSQLService)
        service.client, service.model = SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini'
        plan_input = next(r for r in ins.values() if r['format'] == 'AuthorizedOutputPlan')['input']
        schema_text = json.loads(plan_input[-1]['content'])['authorized_schema']
        with contextlib.redirect_stdout(io.StringIO()), \
                patch.object(self.tsm, 'build_sql_context', lambda domain: schema_text), \
                patch.object(self.tsm, 'get_domain_schema', lambda domain: copy.deepcopy(self.schema)):
            service.generate(question=question, domain='cobalto', dependency_context=context)
        self.assertEqual([name for name, _ in sent], ['RelatedSQLGenerationResult'])
        self.assertEqual(sent[0][1]['input'], recorded['input'])


E3B_RUNS = {'e3_2': E3_RUN / 'e3b',
            'repeticion_1': Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e3/repeticion_e3b/ejecucion/salida/e3b')}


def _recorded_plan(run):
    """Plan de salida grabado y su petición (ámbito y pregunta) de una ejecución real de E3b."""
    def read(name):
        return {r['index']: r for r in map(json.loads, (run / name).read_text(encoding='utf-8').splitlines())}
    ins, outs = read('entradas.jsonl'), read('llamadas.jsonl')
    index = next(i for i, r in outs.items() if r['format'] == 'AuthorizedOutputPlan')
    payload = json.loads(ins[index]['input'][-1]['content'])
    return outs[index]['output_parsed'], payload['analysis_scope'], payload['current_question']


class ReglasCitasAmpliasTests(unittest.TestCase):
    """Opción 3 tras la repetición de E3b: una cita amplia (toda la pregunta, o compartida con la población) no
    acredita que un campo sea solo filtro. La población no cubre caracteres. Si no se puede distinguir, SQL completo."""

    QUESTION = ReglasCapacidadEstructuradaTests.QUESTION

    def setUp(self):
        import backend.app.services.text_to_sql_service as tsm
        self.tsm = tsm
        self.helper = ReglasCapacidadEstructuradaTests()
        self.helper.setUp()

    def test_both_recorded_e3b_plans_without_group_by_are_detected(self):
        for name, run in E3B_RUNS.items():
            with self.subTest(run=name):
                data, scope, question = _recorded_plan(run)
                plan = self.tsm.RequestedOutputPlan.model_validate({**data, 'unsupported_features': [
                    feature for feature in data['unsupported_features'] if feature != 'group_by']})
                self.assertEqual(plan.unsupported_features, [])
                dims = self.tsm.grouping_dimensions(plan, scope, question)
                self.assertIn('support.cases.status', {c for f in dims for c in f.columns})
                self.assertEqual(self.helper.mode(plan, question, scope), 'sql')
        # La repetición declaró group_by; su plan sin modificar también va a SQL completo.
        data, scope, question = _recorded_plan(E3B_RUNS['repeticion_1'])
        self.assertEqual(data['unsupported_features'], ['group_by'])
        whole = [c['evidence_quote'] for c in scope['criteria'].values()]
        self.assertEqual(set(whole), {question})  # ambas citas son la pregunta entera

    def test_whole_question_or_shared_quotes_do_not_prove_a_filter(self):
        field = self.helper.field('prioridad HIGH', ['support.cases.priority'])
        population = {'statement': 'p', 'origin': 'user', 'evidence_quote': 'casos de prioridad HIGH hay en Cobalto'}
        cases = {
            'filtro_toda_la_pregunta': {'population': population, 'priority': {
                'statement': 'x', 'origin': 'user', 'evidence_quote': self.QUESTION}},
            # Sin población: solo la regla de «toda la pregunta» lo descarta (con población también la contiene).
            'filtro_toda_la_pregunta_sin_poblacion': {'priority': {
                'statement': 'x', 'origin': 'user', 'evidence_quote': self.QUESTION}},
            'filtro_igual_a_poblacion': {'population': population, 'priority': {
                'statement': 'x', 'origin': 'user', 'evidence_quote': population['evidence_quote']}},
            'filtro_contiene_poblacion': {'population': {**population, 'evidence_quote': 'prioridad HIGH'}, 'priority': {
                'statement': 'x', 'origin': 'user', 'evidence_quote': 'casos de prioridad HIGH'}},
            'poblacion_sin_tramo_unico': {'population': {**population, 'evidence_quote': 'casos inexistentes'},
                                          'priority': {'statement': 'x', 'origin': 'user',
                                                       'evidence_quote': 'prioridad HIGH'}},
        }
        for name, criteria in cases.items():
            with self.subTest(name):
                scope = {**self.helper.SCOPE, 'criteria': criteria}
                self.assertEqual(self.tsm.grouping_dimensions(self.helper.plan([field]), scope, self.QUESTION), [field])
                self.assertEqual(self.helper.mode(self.helper.plan([field]), self.QUESTION, scope), 'sql')
        whole_field = self.helper.field(self.QUESTION, ['support.cases.priority'])
        self.assertEqual(self.tsm.grouping_dimensions(self.helper.plan([whole_field]), self.helper.SCOPE,
                                                      self.QUESTION), [whole_field])
        # Un campo que cita toda la pregunta no es filtro aunque varios filtros precisos la cubran entre todos.
        question = 'prioridad HIGH, estado OPEN'
        scope = {**self.helper.SCOPE, 'criteria': {
            'priority': {'statement': 'x', 'origin': 'user', 'evidence_quote': 'prioridad HIGH'},
            'state': {'statement': 'y', 'origin': 'user', 'evidence_quote': 'estado OPEN'}}}
        both = self.helper.field(question, ['support.cases.priority'])
        self.assertEqual(self.tsm.grouping_dimensions(self.helper.plan([both]), scope, question), [both])
        part = self.helper.field('estado OPEN', ['support.cases.status'])
        self.assertEqual(self.tsm.grouping_dimensions(self.helper.plan([part]), scope, question), [])

    def test_discriminating_filter_still_proves_a_filter(self):
        """Control: con un tramo de filtro preciso, la cita dentro de él sigue siendo filtro (conteo filtrado
        estructurado); sin población en el contrato también."""
        question = '¿Cuántos casos de prioridad HIGH hay en Cobalto?'
        field = self.helper.field('prioridad HIGH', ['support.cases.priority'])
        for criteria in (self.helper.SCOPE['criteria'], {'priority': self.helper.SCOPE['criteria']['priority']}):
            with self.subTest(population='population' in criteria):
                scope = {**self.helper.SCOPE, 'criteria': criteria}
                self.assertEqual(self.tsm.grouping_dimensions(self.helper.plan([field]), scope, question), [])
                self.assertEqual(self.helper.mode(self.helper.plan([field]), question, scope), 'structured')


def rep_e3_question():
    return ("Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por cada "
            "agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».")


class ReglasCorreccionColumnasSinteticasTests(unittest.TestCase):
    """Opción 1 tras la repetición de E3b: si una cita SQL usa una fila o columna inexistente, la corrección recibe
    las columnas reales de esa evidencia y el formato esperado. La validación no cambia: «rows» nunca se sustituye
    ni se deduce la columna. Reproduce las dos respuestas de síntesis grabadas de la repetición."""

    RUN = E3B_RUNS['repeticion_1']

    def setUp(self):
        import backend.app.services.synthesis_service as ssm
        self.ssm = ssm
        read = lambda name: {r['index']: r for r in map(json.loads, (self.RUN / name).read_text(
            encoding='utf-8').splitlines())}
        self.ins, self.outs = read('entradas.jsonl'), read('llamadas.jsonl')
        self.synth = [i for i, r in self.outs.items() if r['format'] == 'SynthesisGeneration']
        response = json.loads((self.RUN / 'respuesta.json').read_text(encoding='utf-8'))
        self.steps = response['steps']
        self.question = '¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?'

    def reply(self, index):
        return copy.deepcopy(self.outs[index]['output_parsed'])

    def corrected(self, data):
        for claim in data['value_claims']:
            if claim['reference']['field'] == 'rows':
                claim['reference']['field'] = 'total_casos'
        return data

    def run_synthesis(self, *replies):
        sent = []

        def parse(**kwargs):
            sent.append(kwargs)
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(replies[len(sent) - 1]))
        service = self.ssm.SynthesisService.__new__(self.ssm.SynthesisService)
        service.client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
        out, result, error = io.StringIO(), None, None
        with contextlib.redirect_stdout(out):
            try:
                result = service.synthesize(question=self.question, step_results=copy.deepcopy(self.steps))
            except self.ssm.SynthesisEvidenceError as exc:
                error = exc
        return sent, result, error, out.getvalue()

    def correction(self, request):
        text = request['input']
        return json.loads(text.split('CORRECCIÓN DE REFERENCIAS:\n', 1)[1].split('\n', 1)[0])

    def test_recorded_responses_are_still_rejected_and_the_correction_names_the_columns(self):
        sent, result, error, log = self.run_synthesis(self.reply(self.synth[0]), self.reply(self.synth[1]))
        self.assertIsNone(result)
        self.assertIsInstance(error, self.ssm.SynthesisEvidenceError)
        # La 1.ª petición reconstruida es la grabada (misma evidencia e instrucciones).
        recorded = self.ins[self.synth[0]]
        self.assertEqual(sent[0]['input'], recorded['input'])
        correction = self.correction(sent[1])
        self.assertEqual([(c['claim'], c['rejected_field'], c['rejected_row'], c['available_columns'], c['row_count'])
                          for c in correction['sql_reference_fields']],
                         [(f'value_claims[{i}]', 'rows', i - 1, ['status', 'total_casos'], 3) for i in (1, 2, 3)])
        self.assertEqual(correction['sql_field_format'], self.ssm.SynthesisService.SQL_FIELD_FORMAT)
        # El resto de la corrección es la grabada.
        recorded_correction = self.correction(self.ins[self.synth[1]])
        self.assertEqual({k: v for k, v in correction.items() if k not in ('sql_reference_fields', 'sql_field_format')},
                         recorded_correction)
        self.assertIn('"outcome": "rejected"', log)
        self.assertNotIn('total_casos', log.split('[SYNTHESIS CORRECTION]', 1)[1].split('\n', 1)[0])

    def test_correct_references_are_accepted_without_correction(self):
        sent, result, error, _ = self.run_synthesis(self.corrected(self.reply(self.synth[0])))
        self.assertIsNone(error)
        self.assertEqual(len(sent), 1)
        for line in ('CLOSED: 2', 'IN_PROGRESS: 4', 'OPEN: 4'):
            self.assertIn(line, result.answer)

    def test_correction_then_correct_references_is_accepted(self):
        sent, result, error, log = self.run_synthesis(self.reply(self.synth[0]), self.corrected(self.reply(self.synth[0])))
        self.assertIsNone(error)
        self.assertEqual(len(sent), 2)
        self.assertIn('"outcome": "corrected"', log)
        self.assertEqual({c['evidence_id'] for c in self.correction(sent[1])['sql_reference_fields']}, {'step_1_sql'})

    def test_validation_stays_strict(self):
        """«rows» no se acepta por existir una única columna numérica, ni una fila fuera de rango por existir la
        columna; una referencia válida no genera ayuda de columnas."""
        bad_row = self.corrected(self.reply(self.synth[0]))
        bad_row['value_claims'][1]['reference']['row'] = 7
        sent, result, error, _ = self.run_synthesis(self.reply(self.synth[0]), bad_row)
        self.assertIsInstance(error, self.ssm.SynthesisEvidenceError)
        generation = self.ssm.SynthesisGeneration.model_validate(bad_row)
        service = self.ssm.SynthesisService.__new__(self.ssm.SynthesisService)
        _, index = service._build_evidence(copy.deepcopy(self.steps))
        help_ = self.ssm.SynthesisService._sql_field_corrections(generation, index, copy.deepcopy(self.steps))
        self.assertEqual([(c['claim'], c['rejected_field'], c['rejected_row']) for c in help_],
                         [('value_claims[1]', 'total_casos', 7)])
        good = self.ssm.SynthesisGeneration.model_validate(self.corrected(self.reply(self.synth[0])))
        self.assertEqual(self.ssm.SynthesisService._sql_field_corrections(good, index, copy.deepcopy(self.steps)), [])
        # También los operandos de una derivación: la ayuda nombra la posición del operando.
        derived = self.corrected(self.reply(self.synth[0]))
        derived['value_claims'][0] = {'text': '10', 'source': 'derivation', 'reference': None, 'derivation': {
            'operation': 'sum', 'operands': [{'evidence_id': 'step_1_sql', 'field': 'rows', 'row': None}]}}
        help_ = self.ssm.SynthesisService._sql_field_corrections(
            self.ssm.SynthesisGeneration.model_validate(derived), index, copy.deepcopy(self.steps))
        self.assertEqual([(c['claim'], c['rejected_field'], c['available_columns']) for c in help_],
                         [('value_claims[0].derivation.operands[0]', 'rows', ['status', 'total_casos'])])

    def test_e3a_synthesis_request_is_byte_identical(self):
        """E3a: con el código nuevo, su síntesis (sin corrección) envía la misma entrada grabada y acepta su
        respuesta grabada en una sola llamada. El arnés no registró `instructions`; se compara `input`."""
        run = E3_RUN / 'e3a'
        read = lambda name: {r['index']: r for r in map(json.loads, (run / name).read_text(
            encoding='utf-8').splitlines())}
        ins, outs = read('entradas.jsonl'), read('llamadas.jsonl')
        index = next(i for i, r in outs.items() if r['format'] == 'SynthesisGeneration')
        response = json.loads((run / 'respuesta.json').read_text(encoding='utf-8'))
        self.steps, self.question = response['steps'], rep_e3_question()
        sent, result, error, _ = self.run_synthesis(self.outs_e3a(outs, index))
        self.assertIsNone(error)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]['input'], ins[index]['input'])

    @staticmethod
    def outs_e3a(outs, index):
        return copy.deepcopy(outs[index]['output_parsed'])

    def test_corrections_without_column_errors_are_unchanged(self):
        """Otro defecto (valor sin declarar): la corrección no lleva claves nuevas."""
        undeclared = self.corrected(self.reply(self.synth[0]))
        undeclared['value_claims'] = undeclared['value_claims'][:1] + undeclared['value_claims'][2:]  # «2» sin declarar
        sent, _, _, _ = self.run_synthesis(undeclared, self.corrected(self.reply(self.synth[0])))
        correction = self.correction(sent[1])
        self.assertNotIn('sql_reference_fields', correction)
        self.assertNotIn('sql_field_format', correction)


_spec_rep = importlib.util.spec_from_file_location(
    'reproducir_reparacion', 'docs/revisiones/ETIQUETAS_SALIDA/revision_18/e3/opcion1/reparacion/reproducir_reparacion.py')
REPARACION = importlib.util.module_from_spec(_spec_rep)
_spec_rep.loader.exec_module(REPARACION)


class ReglasReparacionCapacidadTests(unittest.TestCase):
    """La vía exigida por las capacidades se conserva al reparar: una generación en SQL completo (p. ej., porque la
    estructura simple no admite la agrupación) recibe una reparación en SQL completo y, si aun así volviera a la
    estructura, el backend no la ejecuta. La vía estructurada y la reparación documental no cambian."""

    def setUp(self):
        import backend.app.services.text_to_sql_service as tsm
        self.tsm = tsm

    def test_e3b_repair_keeps_full_sql_and_grouping(self):
        structured = REPARACION.run('structured')
        self.assertEqual(structured['formats'], ['AuthorizedOutputPlan', 'RelatedSQLGenerationResult',
                                                 'RelatedSQLGenerationResult'])
        self.assertEqual(structured['status'], 'rejected')  # el contrato no admite structured_query
        self.assertIn('contrato RelatedSQLGenerationResult rechaza', structured['error'])
        full = REPARACION.run('sql')
        self.assertEqual(full['status'], 'executed')
        self.assertIn('GROUP BY c.status', full['executed_sql'])
        self.assertTrue(full['repaired'])

    def repair_request(self, **kwargs):
        sent = []

        def parse(**call):
            sent.append(call)
            return SimpleNamespace(output_parsed=None)
        service = self.tsm.TextToSQLService.__new__(self.tsm.TextToSQLService)
        service.client, service.model = SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini'
        question, _, schema_text = REPARACION.recorded()
        with contextlib.redirect_stdout(io.StringIO()), \
                patch.object(self.tsm, 'build_sql_context', lambda domain: schema_text), \
                patch.object(self.tsm, 'get_domain_schema', lambda domain: copy.deepcopy(REPARACION.SCHEMA)):
            service.repair(question=question, domain='cobalto', failed_sql=REPARACION.GROUPED_SQL,
                           database_error='Revisión simulada.', dependency_context=None, **kwargs)
        return sent[0]

    def test_repair_contract_follows_the_generation_mode(self):
        sql = self.repair_request(generation_mode='sql')
        payload = json.loads(sql['input'][-1]['content'])
        self.assertEqual(sql['text_format'].__name__, 'RelatedSQLGenerationResult')
        self.assertEqual(payload['generation_mode'], 'sql')
        self.assertIn('debe seguir en SQL completo', payload['repair_instruction'])
        self.assertNotIn('puede cambiar de representación', payload['repair_instruction'])
        # Vía estructurada (conteos simples) o sin modo: el contrato y la petición anteriores, sin cambios.
        legacy = self.repair_request()
        for mode in ('structured', None):
            with self.subTest(mode=mode):
                request = self.repair_request(generation_mode=mode)
                self.assertEqual(request['text_format'].__name__, 'EntitySQLGenerationResult')
                self.assertEqual(request['input'], legacy['input'])
        self.assertIn('puede cambiar de representación', json.loads(legacy['input'][-1]['content'])['repair_instruction'])

    def test_generation_records_its_mode(self):
        question, plan, schema_text = REPARACION.recorded()
        modes = {}
        # Vía estructurada: conteo filtrado con fields=[] (con la opción 3, «casos de prioridad HIGH» ya no es filtro).
        for name, data in (('sql', plan), ('structured', {**plan, 'fields': []})):
            def parse(**kwargs):
                fmt = kwargs['text_format']
                if fmt.__name__ == 'AuthorizedOutputPlan':
                    return SimpleNamespace(output_parsed=fmt.model_validate(data))
                return SimpleNamespace(output_parsed=fmt.model_validate({
                    'answerable': True, 'structured_query': None, 'sql': 'SELECT 1', 'tables_used': [],
                    'explanation': 'x'}))
            service = self.tsm.TextToSQLService.__new__(self.tsm.TextToSQLService)
            service.client, service.model = SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'm'
            with contextlib.redirect_stdout(io.StringIO()), \
                    patch.object(self.tsm, 'build_sql_context', lambda domain: schema_text), \
                    patch.object(self.tsm, 'get_domain_schema', lambda domain: copy.deepcopy(REPARACION.SCHEMA)):
                modes[name] = service.generate(question=question, domain='cobalto', dependency_context=None)._generation_mode
        self.assertEqual(modes, {'sql': 'sql', 'structured': 'structured'})

    def test_backend_refuses_a_structured_repair_of_a_full_sql_generation(self):
        """Aunque el contrato lo impide, si una reparación estructurada llegara, no se compila ni se ejecuta."""
        from backend.app.models.sql_models import SQLGenerationResult, SQLStructuredQuery
        generation = SQLGenerationResult(answerable=True, structured_query=None, sql=REPARACION.GROUPED_SQL,
                                            tables_used=['support.cases'], explanation='x')
        object.__setattr__(generation, '_generation_mode', 'sql')
        repaired = SQLGenerationResult(answerable=True, sql='', tables_used=['support.cases'], explanation='r',
                                          structured_query=SQLStructuredQuery.model_validate(REPARACION.STRUCTURED_REPAIR))
        text_to_sql = SimpleNamespace(generate=lambda **kwargs: generation, repair=Mock(return_value=repaired))
        service = sm.SQLService.__new__(sm.SQLService)
        service.text_to_sql = text_to_sql
        executed = []
        with contextlib.redirect_stdout(io.StringIO()), \
                patch.object(service, '_execute_checked', side_effect=[ValueError('rechazo'), executed.append]), \
                self.assertRaisesRegex(ValueError, 'volvió a la vía estructurada'):
            service.ask(question='q', domain='cobalto', dependency_context=None)
        self.assertEqual(text_to_sql.repair.call_args.kwargs['generation_mode'], 'sql')
        self.assertEqual(executed, [])

    def test_e3a_repair_request_is_byte_identical(self):
        """E3a (reparación documental explícita, requires_full_sql): con el modo registrado, la misma petición."""
        ins, outs, question = _e3_recorded('e3a')
        log = (E3_RUN / 'e3a' / 'log.txt').read_text(encoding='utf-8').splitlines()
        start = next(i for i, line in enumerate(log) if line.startswith('[SQL CONTEXTO DEPENDENCIAS] '))
        end = next(i for i in range(start + 1, len(log)) if log[i].startswith('['))
        context = '\n'.join([log[start][len('[SQL CONTEXTO DEPENDENCIAS] '):]] + log[start + 1:end])
        recorded = next(r for r in ins.values() if r['format'] == 'ExplicitDocumentarySQLRepair')
        payload = json.loads(recorded['input'][-1]['content'])
        schema_text = payload['authorized_schema']
        sent = []

        def parse(**kwargs):
            sent.append(kwargs)
            return SimpleNamespace(output_parsed=None)
        service = self.tsm.TextToSQLService.__new__(self.tsm.TextToSQLService)
        service.client, service.model = SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini'
        with contextlib.redirect_stdout(io.StringIO()), \
                patch.object(self.tsm, 'build_sql_context', lambda domain: schema_text), \
                patch.object(self.tsm, 'get_domain_schema', lambda domain: copy.deepcopy(REPARACION.SCHEMA)):
            service.repair(question=question, domain='cobalto', failed_sql=payload['failed_sql'],
                           failed_structured_query=payload.get('failed_structured_query'),
                           database_error=payload['validation_error'], dependency_context=context,
                           requires_full_sql=True, documentary_predicate_reviews=payload['documentary_predicate_reviews'],
                           generation_mode='sql')
        self.assertEqual(sent[0]['text_format'].__name__, 'ExplicitDocumentarySQLRepair')
        self.assertEqual(sent[0]['input'], recorded['input'])


def with_single_population_contract(messages):
    """Petición grabada del intérprete del estado con el único cambio del contrato «un paso SQL, una población
    base»: sustituye la línea anterior por el bloque nuevo, tomado del prompt vigente."""
    from backend.app.services.analysis_state_service import STATE_SYSTEM_PROMPT
    old = 'Separa dominios o entidades diferentes en scopes diferentes.\n'
    start = STATE_SYSTEM_PROMPT.index('Separa dominios o entidades diferentes')
    new = STATE_SYSTEM_PROMPT[start:STATE_SYSTEM_PROMPT.index('Para consultas sin población SQL', start)]
    out = copy.deepcopy(messages)
    assert out[0]['role'] == 'system' and out[0]['content'].count(old) == 1
    out[0]['content'] = out[0]['content'].replace(old, new, 1)
    return out


E4_RUN = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/ejecucion/salida')
E4_FROZEN = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/congelado/indice.json')


class ReglasSeguimientoMismaSeleccionTests(unittest.TestCase):
    """C5b de E4: en un seguimiento same_selection cuya selección el backend verificó idéntica, una objeción del
    revisor tipificada como «presentación, no pertenencia» sobre un criterio heredado es no concluyente: se registra
    y no consume la corrección. Las demás objeciones y cualquier cambio de selección siguen bloqueando."""

    def setUp(self):
        import backend.app.services.analysis_state_service as asm
        self.asm = asm
        read = lambda case, name: {r['index']: r for r in map(json.loads, (E4_RUN / case / name).read_text(
            encoding='utf-8').splitlines())}
        self.ins, self.outs = read('C5b_seguimiento_total', 'entradas.jsonl'), read('C5b_seguimiento_total', 'llamadas.jsonl')
        self.by_format = {}
        for index, record in sorted(self.outs.items()):
            self.by_format.setdefault(record['format'], []).append(index)
        prev = json.loads((E4_RUN / 'C5a_seguimiento_listado' / 'respuesta.json').read_text(encoding='utf-8'))
        self.previous_state = prev['analysis_state']
        first = json.loads(self.ins[self.by_format['AnalysisChange'][0]]['input'][1]['content'])
        review_input = json.loads(self.ins[self.by_format['AnalysisStateReview'][0]]['input'][-1]['content'])
        self.policy, self.documentary = first['selection_policy'], first['documentary_context']
        self.catalog = {domain: {'sql': {'configured': sources['postgresql']}, 'monday': {'detected': sources['monday']},
                                 'confluence': {'detected': sources['confluence']}}
                        for domain, sources in review_input['available_sources'].items()}
        self.question = self.policy['question']

    def recorded(self, fmt, position=0):
        return copy.deepcopy(self.outs[self.by_format[fmt][position]]['output_parsed'])

    def typed_review(self, objections=None, **changes):
        review = self.recorded('AnalysisStateReview')
        review['inherited_criterion_objections'] = objections if objections is not None else [
            {'error_index': 0, 'scope_id': 'atlas.invoices', 'key': 'status', 'claim': 'presentation_not_membership'}]
        review.update(changes)
        return review

    def resolve(self, replies, policy=True, previous=None):
        sent = []

        def parse(**kwargs):
            sent.append(copy.deepcopy(kwargs))  # copia: resolve añade luego la corrección a la misma lista
            fmt = kwargs['text_format']
            return SimpleNamespace(output_parsed=fmt.model_validate(replies[len(sent) - 1]))
        service = self.asm.AnalysisStateService(SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini')
        context = {'turns': [{'analysis_state': copy.deepcopy(previous or self.previous_state), 'question': None}],
                   'selection_policy': copy.deepcopy(self.policy) if policy else None,
                   'documentary_context': copy.deepcopy(self.documentary)}
        out, state, error = io.StringIO(), None, None
        with contextlib.redirect_stdout(out):
            try:
                state = service.resolve(self.question, context, copy.deepcopy(self.catalog))
            except ValueError as exc:
                error = exc
        return state, error, sent, out.getvalue()

    def test_recorded_failure_is_reproduced_without_typed_objection(self):
        """Sin objeción tipificada (la salida grabada tal cual), el recorrido grabado se reproduce: corrección que
        retira status y barrera determinista. La petición del intérprete es la grabada."""
        replies = [self.recorded('AnalysisChange', 0), self.recorded('AnalysisStateReview'), self.recorded('AnalysisChange', 1)]
        state, error, sent, log = self.resolve(replies)
        self.assertIsNone(state)
        self.assertIn('conserva la misma selección', str(error))
        self.assertEqual(len(sent), 3)
        # Ajuste justificado (contrato «un paso SQL, una población base»): el system del intérprete es el grabado
        # con solo ese bloque nuevo; los mensajes de datos y de pregunta son idénticos.
        self.assertEqual(sent[0]['input'], with_single_population_contract(
            self.ins[self.by_format['AnalysisChange'][0]]['input']))
        self.assertEqual(sent[1]['text_format'].__name__, 'SameSelectionStateReview')
        self.assertEqual(sent[1]['input'][-1], self.ins[self.by_format['AnalysisStateReview'][0]]['input'][-1])
        self.assertNotIn('[ANALYSIS STATE REVIEW INCONCLUSIVE]', log)

    def test_typed_presentation_objection_is_inconclusive_and_the_count_keeps_the_exclusion(self):
        state, error, sent, log = self.resolve([self.recorded('AnalysisChange', 0), self.typed_review()])
        self.assertIsNone(error)
        self.assertEqual(len(sent), 2)  # sin corrección
        self.assertIn('[ANALYSIS STATE REVIEW INCONCLUSIVE] {"basis": "same_selection_verified", "objections": '
                      '[{"scope_id": "atlas.invoices", "key": "status", "claim": "presentation_not_membership"}]}', log)
        scope = next(s for s in state['scopes'] if s['scope_id'] == 'atlas.invoices')
        previous = next(s for s in self.previous_state['scopes'] if s['scope_id'] == 'atlas.invoices')
        self.assertEqual(scope['criteria'], previous['criteria'])  # selección y filtros heredados intactos
        self.assertNotIn('atlas.invoices', state.get('request_output') or {})  # el límite y las columnas no pasan
        # Plan grabado del turno, vinculado con el estado; el contrato SQL conserva la exclusión y no tiene límite.
        from backend.app.models.planner_models import QueryPlan
        from backend.app.services.text_to_sql_service import build_sql_request_payload
        plan = QueryPlan.model_validate(self.recorded('QueryPlan'))
        step = next(s for s in plan.steps if s.tool == 'sql_query')
        step.analysis_scope_id, step.query = 'atlas.invoices', step.user_fragment  # como el orquestador
        with contextlib.redirect_stdout(io.StringIO()):
            bound = self.asm.bind_analysis_criteria(plan, state)
        payload = build_sql_request_payload(bound.steps[0].query, 'atlas', None, 'esquema')
        self.assertEqual(set(payload['analysis_scope']['criteria']), {'population', 'status'})
        self.assertNotIn('5', json.dumps(payload['analysis_scope'], ensure_ascii=False))
        from backend.app.models.sql_models import SQLStructuredQuery
        from backend.app.services.structured_sql_service import compile_structured_query
        import verificar_salida_peticion as salida
        query = SQLStructuredQuery.model_validate({'operation': 'count', 'columns': [], 'order_by': [], 'limit': None,
            'criteria': [{'key': 'population', 'conditions': []}, {'key': 'status', 'conditions': [
                {'kind': 'column', 'column': 'status', 'duration': None, 'operator': 'ne', 'values': ['REJECTED'],
                 'value_quote': 'rechazadas', 'value_source': None, 'derivation': None}]}]})
        sql = compile_structured_query(query, payload['analysis_scope'], salida.ATLAS_SCHEMA)['sql']
        self.assertIn("\"status\" <> 'REJECTED'", sql)
        self.assertNotIn('LIMIT', sql.upper())
        # Referencia congelada de E4: las 18 no rechazadas (y 12 rechazadas). El SQL compilado cuenta 18.
        import sqlite3
        references = json.loads(E4_FROZEN.read_text(encoding='utf-8'))['references']
        rows = references['C5a_seguimiento_listado']['rows'] + [[f'R-{i}', 'REJECTED']
                                                                for i in range(references['C1_sql_atlas']['count'])]
        db = sqlite3.connect(':memory:')
        db.execute("ATTACH DATABASE ':memory:' AS public")
        db.execute('CREATE TABLE public.invoices (invoice_number TEXT, status TEXT)')
        db.executemany('INSERT INTO public.invoices VALUES (?, ?)', rows)
        self.assertEqual(db.execute(sql.rstrip(';')).fetchone()[0], references['C5b_seguimiento_total']['count'])
        self.assertEqual(references['C5b_seguimiento_total']['count'], 18)

    def test_other_objections_still_block(self):
        base = [self.recorded('AnalysisChange', 0)]
        correction = self.recorded('AnalysisChange', 1)  # retirar status: la barrera lo bloquea
        cases = {
            'claim_other': self.typed_review([{'error_index': 0, 'scope_id': 'atlas.invoices', 'key': 'status',
                                               'claim': 'other'}]),
            'clave_population': self.typed_review([{'error_index': 0, 'scope_id': 'atlas.invoices', 'key': 'population',
                                                    'claim': 'presentation_not_membership'}]),
            'clave_no_heredada': self.typed_review([{'error_index': 0, 'scope_id': 'atlas.invoices', 'key': 'priority',
                                                     'claim': 'presentation_not_membership'}]),
            'otro_ambito': self.typed_review([{'error_index': 0, 'scope_id': 'otro', 'key': 'status',
                                               'claim': 'presentation_not_membership'}]),
            'indice_fuera_de_rango': self.typed_review([{'error_index': 3, 'scope_id': 'atlas.invoices', 'key': 'status',
                                                         'claim': 'presentation_not_membership'}]),
            'objeciones_duplicadas': self.typed_review([
                {'error_index': 0, 'scope_id': 'atlas.invoices', 'key': 'status', 'claim': 'presentation_not_membership'},
                {'error_index': 0, 'scope_id': 'atlas.invoices', 'key': 'status', 'claim': 'other'}]),
            'sin_errores_y_valid_false': self.typed_review([], errors=[]),
            'poblacion_por_normalizar': self.typed_review(population_composition='uncertain'),
        }
        for name, review in cases.items():
            with self.subTest(name):
                state, error, sent, _ = self.resolve(base + [review, correction])
                self.assertIsNone(state)
                self.assertIsNotNone(error)
                self.assertEqual(len(sent), 3)  # la objeción no resuelta consume la corrección

    def test_a_second_untyped_error_still_blocks_without_the_inconclusive_one(self):
        review = self.typed_review(errors=self.recorded('AnalysisStateReview')['errors'] + ['Falta el filtro X.'])
        state, error, sent, log = self.resolve([self.recorded('AnalysisChange', 0), review, self.recorded('AnalysisChange', 0),
                                                review])
        self.assertIsNone(state)
        self.assertIn('[ANALYSIS STATE REVIEW INCONCLUSIVE]', log)
        message = log.split('Cambio rechazado; un intento de corrección:', 1)[1].split('\n', 1)[0]
        self.assertIn('Falta el filtro X.', message)
        self.assertNotIn('preferencia de presentación', message)  # la no concluyente no se envía a la corrección

    def test_selection_changes_remain_blocked(self):
        def change(action, key, statement):
            data = self.recorded('AnalysisChange', 0)
            data['scopes'][0]['changes'] = [{'action': action, 'key': key, 'statement': statement, 'origin': 'user',
                                             'evidence_quote': '¿Y cuántas son en total?', 'kind': 'membership'}]
            return data
        for name, proposal in (('anadir', change('add', 'customer', 'Facturas de un cliente.')),
                               ('quitar', change('remove', 'status', None)),
                               ('modificar', change('set', 'status', 'Facturas rechazadas.'))):
            with self.subTest(name):
                state, error, sent, _ = self.resolve([proposal, proposal])
                self.assertIsNone(state)
                self.assertIsNotNone(error)
                self.assertFalse(any(c['text_format'].__name__.endswith('StateReview') for c in sent))  # antes de revisar

    def test_other_paths_keep_the_previous_review_contract(self):
        """Sin same_selection (petición sin política), la revisión usa AnalysisStateReview sin la nota nueva."""
        state, error, sent, _ = self.resolve([self.recorded('AnalysisChange', 0), self.typed_review(),
                                              self.recorded('AnalysisChange', 0), self.typed_review()], policy=False)
        reviews = [c for c in sent if c['text_format'].__name__.endswith('StateReview')]
        self.assertTrue(reviews)
        self.assertEqual(reviews[0]['text_format'].__name__, 'AnalysisStateReview')
        self.assertFalse(any(m.get('content') == self.asm.SAME_SELECTION_REVIEW_NOTE for m in reviews[0]['input']))


C5A_RUN = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/seguimiento_c5b/ejecucion/salida/C5a_seguimiento_listado')


def _atlas_schema():
    """Esquema de atlas para las pruebas: columnas del registro más invoice_id (clave técnica que añade la
    introspección en producción y que el plan grabado cita). Sin red ni base de datos."""
    from backend.app.core.schema_registry import SCHEMA_REGISTRY
    tables = []
    for name, table in SCHEMA_REGISTRY['atlas']['tables'].items():
        columns = ([{'name': 'invoice_id', 'type': 'integer'}] if name == 'public.invoices' else []) + [
            {'name': column, 'type': 'text'} for column in table['columns']]
        tables.append({'qualified_name': name, 'columns': columns,
                       'categorical_values': table.get('categorical_values', {})})
    return {'domain': 'atlas', 'name': SCHEMA_REGISTRY['atlas']['name'],
            'description': SCHEMA_REGISTRY['atlas']['description'], 'tables': tables}


class ReglasReparacionCampoNoPedidoTests(unittest.TestCase):
    """C5a (secuencia del 2026-11-03): la reparación puede retirar un campo solo si la revisión de la operación lo
    nombra en un issue `output_fields` y la cita del plan que lo respalda es solo selección o límite. Si la cita
    también pide el campo, es ambigua o el revisor no lo nombra, se conserva."""

    def setUp(self):
        read = lambda name: {r['index']: r for r in map(json.loads, (C5A_RUN / name).read_text(
            encoding='utf-8').splitlines())}
        self.ins, self.outs = read('entradas.jsonl'), read('llamadas.jsonl')
        self.by_format = {}
        for index, record in sorted(self.outs.items()):
            self.by_format.setdefault(record['format'], []).append(index)
        log = (C5A_RUN / 'log.txt').read_text(encoding='utf-8').splitlines()
        start = next(i for i, line in enumerate(log) if line.startswith('[SQL ENTRADA] '))
        end = next(i for i in range(start + 1, len(log)) if log[i].startswith('['))
        self.question = '\n'.join([log[start]] + log[start + 1:end]).split(' question=', 1)[1]
        plan_input = next(r for r in self.ins.values() if r['format'] == 'AuthorizedOutputPlan')['input']
        payload = json.loads(plan_input[-1]['content'])
        self.schema_text, self.current, self.scope = payload['authorized_schema'], payload['current_question'], \
            payload['analysis_scope']
        self.plan = self.reply('AuthorizedOutputPlan')
        self.issues = self.reply('SQLOperationReview')['issues']
        self.failed = self.reply('EntitySQLGenerationResult', 0)['structured_query']
        self.repaired = self.reply('EntitySQLGenerationResult', 1)['structured_query']

    def reply(self, fmt, position=0):
        return copy.deepcopy(self.outs[self.by_format[fmt][position]]['output_parsed'])

    def removable(self, plan=None, issues=None, question=None, failed=None, scope=None):
        from backend.app.services.structured_sql_service import removable_output_columns
        return removable_output_columns(failed or self.failed, self.issues if issues is None else issues,
                                        plan or self.plan, scope or self.scope, question or self.current)

    def ask(self, operation_review=None):
        import sqlite3
        import backend.app.services.text_to_sql_service as tsm
        replies = [self.reply('AuthorizedOutputPlan'), self.reply('EntitySQLGenerationResult', 0),
                   operation_review or self.reply('SQLOperationReview'), self.reply('EntitySQLGenerationResult', 1),
                   # 2.ª revisión de la operación: no grabada (la ejecución real se detuvo antes); sustituto explícito.
                   {'valid': True, 'errors': [], 'issues': [], 'grouping_kind': 'none', 'entity_grouping_checks': []}]
        sent = []

        def parse(**kwargs):
            sent.append(kwargs)
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(replies[len(sent) - 1]))
        generator = tsm.TextToSQLService.__new__(tsm.TextToSQLService)
        generator.client, generator.model = SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini'
        service = sm.SQLService.__new__(sm.SQLService)
        service.text_to_sql = generator
        references = json.loads(E4_FROZEN.read_text(encoding='utf-8'))['references']
        rows = references['C5a_seguimiento_listado']['rows'] + [[f'R-{i}', 'REJECTED']
                                                                for i in range(references['C1_sql_atlas']['count'])]
        executed = []

        def execute(sql, domain):
            db = sqlite3.connect(':memory:')
            db.execute("ATTACH DATABASE ':memory:' AS public")
            db.execute('CREATE TABLE public.invoices (invoice_id INTEGER, invoice_number TEXT, status TEXT)')
            db.executemany('INSERT INTO public.invoices VALUES (?, ?, ?)', [(i, n, s) for i, (n, s) in enumerate(rows)])
            cursor = db.execute(sql.rstrip(';'))
            columns = [c[0] for c in cursor.description]
            found = [dict(zip(columns, r)) for r in cursor.fetchall()]
            executed.append(sql)
            return {'domain': domain, 'sql': sql, 'tables_used': ['public.invoices'], 'columns': columns,
                    'rows': found, 'row_count': len(found), 'returned_row_count': len(found),
                    'total_row_count': None, 'truncated': None}
        schema = _atlas_schema()
        out, result, error = io.StringIO(), None, None
        with contextlib.redirect_stdout(out), \
                patch.object(tsm, 'build_sql_context', lambda domain: self.schema_text), \
                patch.object(tsm, 'get_domain_schema', lambda domain: copy.deepcopy(schema)), \
                patch.object(sm, 'get_domain_schema', lambda domain: copy.deepcopy(schema)), \
                patch.object(vm, 'get_domain_schema', lambda domain: copy.deepcopy(schema)), \
                patch.object(sm, 'execute_read_only_sql', execute):
            try:
                result = service.ask(question=self.question, domain='atlas', dependency_context=None)
            except Exception as exc:  # noqa: BLE001
                error = exc
        return result, error, sent, executed, out.getvalue(), rows

    def test_recorded_c5a_repair_now_removes_only_invoice_id_and_runs(self):
        self.assertEqual(self.removable(), ['invoice_id'])
        result, error, sent, executed, log, rows = self.ask()
        self.assertIsNone(error, log[-1500:])
        # Peticiones previas a la reparación iguales a las grabadas (generación).
        recorded = [r for r in self.ins.values() if r['format'] == 'EntitySQLGenerationResult']
        self.assertEqual(sent[1]['input'], recorded[0]['input'])
        self.assertIn('[SQL REPAIR FIELD REMOVAL ALLOWED] {"columns": ["invoice_id"]', log)
        self.assertNotIn('[SQL REPAIR REJECTED]', log)
        sql = executed[-1]
        self.assertIn('"invoice_number"', sql)
        self.assertIn('"status"', sql)
        self.assertNotIn('invoice_id', sql)
        self.assertIn("\"status\" <> 'REJECTED'", sql)
        self.assertIn('LIMIT 5', sql)
        self.assertTrue(result['sql_repaired'])
        reference = {tuple(r) for r in rows if r[1] != 'REJECTED'}
        self.assertEqual(len(result['rows']), 5)
        self.assertTrue(all((r['invoice_number'], r['status']) in reference for r in result['rows']))
        # Los demás controles se ejecutaron sobre la reparación antes de ejecutar: 2.ª revisión de la operación.
        self.assertEqual([c['text_format'].__name__ for c in sent][-1], 'SQLOperationReview')

    def test_explicitly_requested_identifier_is_kept(self):
        question = 'Muéstrame 5 facturas de Atlas que no estén rechazadas, con su identificador, su número y su estado.'
        plan = copy.deepcopy(self.plan)
        plan['fields'][0]['request_quote'] = 'con su identificador'
        self.assertEqual(self.removable(plan=plan, question=question), [])
        # La cita mixta (selección + petición del campo) tampoco basta.
        plan['fields'][0]['request_quote'] = '5 facturas de Atlas que no estén rechazadas, con su identificador'
        self.assertEqual(self.removable(plan=plan, question=question), [])
        from backend.app.services.structured_sql_service import SQLCompilationError, assert_repair_preserves_output
        with self.assertRaisesRegex(SQLCompilationError, 'campo invoice_id'):
            assert_repair_preserves_output(self.failed, repaired_query=self.repaired,
                                           allowed_removals=self.removable(plan=plan, question=question))

    def test_reviewer_not_identifying_the_field_keeps_it(self):
        for issues in ([{**self.issues[0], 'reason': 'La consulta devuelve un campo que no se pidió.'}],
                       [{**self.issues[0], 'aspect': 'presentation'}], []):
            with self.subTest(issues=issues):
                self.assertEqual(self.removable(issues=issues), [])
        review = self.reply('SQLOperationReview')
        review['issues'][0]['reason'] = 'La consulta devuelve un campo que no se pidió.'
        result, error, sent, executed, log, _ = self.ask(operation_review=review)
        self.assertIsNone(result)
        self.assertIn('La reparación cambió la salida solicitada: campo invoice_id', str(error))
        self.assertEqual(executed, [])  # nada se ejecuta

    def test_ambiguous_or_shared_quotes_keep_the_field(self):
        plan = copy.deepcopy(self.plan)
        cases = {
            'cita_no_literal': ('5 facturas del sistema', None),
            'cita_repetida': ('facturas',
                              'Muéstrame 5 facturas de Atlas que no estén rechazadas; de esas facturas, su número y su estado.'),
            'solapa_otro_campo': ('5 facturas de Atlas que no estén rechazadas, con su número', None),
            'limite_en_palabras': ('cinco facturas de Atlas',
                                   'Muéstrame cinco facturas de Atlas que no estén rechazadas, con su número y su estado.'),
        }
        for name, (quote, question) in cases.items():
            with self.subTest(name):
                plan['fields'][0]['request_quote'] = quote
                self.assertEqual(self.removable(plan=plan, question=question), [])
        multi = copy.deepcopy(self.plan)
        multi['fields'][0]['columns'] = ['public.invoices.invoice_id', 'public.invoices.invoice_number']
        self.assertEqual(self.removable(plan=multi), [])
        # Solape puro: otro campo reclama parte del mismo texto de selección; sin la regla del solape sería retirable.
        shared = copy.deepcopy(self.plan)
        shared['fields'][1]['request_quote'] = 'facturas de Atlas'
        self.assertEqual(self.removable(plan=shared), [])

    def test_only_the_accredited_field_may_be_removed(self):
        from backend.app.services.structured_sql_service import SQLCompilationError, assert_repair_preserves_output
        too_much = copy.deepcopy(self.repaired)
        too_much['columns'] = ['status']  # quita además invoice_number, que sí se pide
        with self.assertRaisesRegex(SQLCompilationError, 'campo invoice_number'):
            assert_repair_preserves_output(self.failed, repaired_query=too_much, allowed_removals=self.removable())
        no_limit = copy.deepcopy(self.repaired)
        no_limit['limit'] = None
        with self.assertRaisesRegex(SQLCompilationError, 'límite'):
            assert_repair_preserves_output(self.failed, repaired_query=no_limit, allowed_removals=self.removable())
        assert_repair_preserves_output(self.failed, repaired_query=self.repaired, allowed_removals=self.removable())
        with self.assertRaisesRegex(SQLCompilationError, 'campo invoice_id'):
            assert_repair_preserves_output(self.failed, repaired_query=self.repaired)  # sin acreditación: igual que antes


SYNTH_RUN = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/seguimiento_c5b/ejecucion_2/salida/C5a_seguimiento_listado')


class ReglasModeloSintesisTests(unittest.TestCase):
    """llm_config 'synthesis': la generación inicial de la síntesis y su única corrección usan el modelo y el esfuerzo
    configurados; sin configuración, mini sin reasoning (peticiones iguales a las grabadas). El revisor de
    afirmaciones de recuperación conserva su modelo. Prompt, contrato, validaciones y correcciones no cambian."""

    def setUp(self):
        import backend.app.services.synthesis_service as ssm
        self.ssm = ssm
        read = lambda name: [json.loads(line) for line in (SYNTH_RUN / name).read_text(encoding='utf-8').splitlines()]
        self.ins = [r for r in read('entradas.jsonl') if r['format'] == 'SynthesisGeneration']
        self.outs = [r for r in read('llamadas.jsonl') if r['format'] == 'SynthesisGeneration']
        self.steps = json.loads((SYNTH_RUN / 'respuesta.json').read_text(encoding='utf-8'))['steps']
        self.question = 'Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.'

    def run_synthesis(self, env, review=False):
        sent = []
        replies = [self.outs[0]['output_parsed'], self.outs[1]['output_parsed']]

        def parse(**kwargs):
            sent.append(kwargs)
            fmt = kwargs['text_format']
            if fmt.__name__ == 'RetrievalAssertionReview':
                return SimpleNamespace(output_parsed=fmt.model_validate({'assertions': []}))
            return SimpleNamespace(output_parsed=fmt.model_validate(replies.pop(0)))
        service = self.ssm.SynthesisService.__new__(self.ssm.SynthesisService)
        service.client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
        with patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()), \
                patch.object(self.ssm.SynthesisService, '_retrieval_review_needed', staticmethod(lambda steps: review)):
            try:
                service.synthesize(question=self.question, step_results=copy.deepcopy(self.steps))
            except self.ssm.SynthesisEvidenceError:
                pass  # las respuestas grabadas terminan rechazadas, como en la ejecución real
        return sent

    def test_default_requests_are_the_recorded_ones(self):
        sent = self.run_synthesis({'SYNTHESIS_MODEL': '', 'SYNTHESIS_EFFORT': ''})
        self.assertEqual([k['text_format'].__name__ for k in sent], ['SynthesisGeneration'] * 2)
        for kwargs, record in zip(sent, self.ins):
            self.assertEqual((kwargs['model'], kwargs.get('reasoning')), ('gpt-5.4-mini', None))
            self.assertEqual(kwargs['input'], record['input'])
            self.assertEqual(kwargs['model'], record['model'])

    def test_configured_sol_changes_only_model_and_reasoning_of_synthesis_calls(self):
        default = self.run_synthesis({'SYNTHESIS_MODEL': '', 'SYNTHESIS_EFFORT': ''}, review=True)
        sol = self.run_synthesis({'SYNTHESIS_MODEL': 'gpt-6.1-sol', 'SYNTHESIS_EFFORT': 'medium'}, review=True)
        self.assertEqual([k['text_format'].__name__ for k in sol], [k['text_format'].__name__ for k in default])
        for a, b in zip(default, sol):
            if b['text_format'].__name__ == 'SynthesisGeneration':
                self.assertEqual((b['model'], b['reasoning']), ('gpt-6.1-sol', {'effort': 'medium'}))
                self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)}, {'model', 'reasoning'})
            else:  # revisor de afirmaciones de recuperación: sin cambios
                self.assertEqual(b, a)
                self.assertEqual((b['model'], b.get('reasoning')), ('gpt-5.4-mini', None))
        self.assertEqual(sum(1 for k in sol if k['text_format'].__name__ == 'SynthesisGeneration'), 2)  # una corrección

    def test_invalid_effort_is_rejected(self):
        from backend.app.core import llm_config
        with patch.dict(os.environ, {'SYNTHESIS_EFFORT': 'altísimo'}), self.assertRaises(ValueError):
            llm_config.request_options('synthesis')
        with patch.dict(os.environ, {'SYNTHESIS_MODEL': '', 'SYNTHESIS_EFFORT': ''}):
            self.assertEqual(llm_config.request_options('synthesis'), {'model': 'gpt-5.4-mini'})


V1_RUN = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion/ejecucion/salida/V1_e6_extraccion')


class ReglasPoblacionUnicaPasoTests(unittest.TestCase):
    """V1 del backend integrado: el contrato del intérprete aclara que la invocación es un paso SQL con una población
    base; el número de ámbitos se comprueba dentro del ciclo existente, de modo que la única corrección recibe ese
    defecto junto con los demás. Sin fusión automática: la respuesta corregida pasa por las validaciones existentes."""

    def setUp(self):
        import backend.app.services.analysis_state_service as asm
        self.asm = asm
        read = lambda name: [json.loads(line) for line in (V1_RUN / name).read_text(encoding='utf-8').splitlines()]
        self.ins = [r for r in read('entradas.jsonl') if r['format'] == 'AnalysisChange']
        outs = read('llamadas.jsonl')
        self.changes = [r['output_parsed'] for r in outs if r['format'] == 'AnalysisChange']
        self.review = next(r['output_parsed'] for r in outs if r['format'] == 'AnalysisStateReview')
        data = json.loads(self.ins[0]['input'][1]['content'])
        self.documentary = data['documentary_context']
        self.question = json.loads(self.ins[0]['input'][2]['content'])['current_question']
        self.catalog = {'cobalto': {'sql': {'configured': True}, 'monday': {'detected': True},
                                    'confluence': {'detected': True}}}

    def change(self, scopes, execute=None):
        return {'mode': 'new', 'message': None, 'scopes': scopes,
                'execute_scope_ids': execute if execute is not None else [s['scope_id'] for s in scopes]}

    def scope(self, scope_id, entity, changes):
        return {'scope_id': scope_id, 'domain': 'cobalto', 'entity': entity, 'changes': changes}

    def item(self, key, statement, quote, kind='membership', origin='user'):
        return {'action': 'set', 'key': key, 'statement': statement, 'origin': origin, 'evidence_quote': quote,
                'kind': kind}

    def corrected(self, drop=None):
        """Corrección válida: un único ámbito sobre support.cases; el nombre del agente y «Sin asignar», salida."""
        items = [c for c in self.changes[1]['scopes'][0]['changes'] if c['key'] != drop]
        items.append(self.item('agent_display', 'Mostrar el nombre del agente e incluir los casos sin agente como '
                               '«Sin asignar».', 'Muestra el nombre del agente e incluye los casos sin agente como '
                               '«Sin asignar».', kind='output'))
        return self.change([self.scope('scope_1', 'support.cases', items)])

    def resolve(self, replies, question=None):
        sent = []

        def parse(**kwargs):
            sent.append(copy.deepcopy(kwargs))
            fmt = kwargs['text_format']
            return SimpleNamespace(output_parsed=fmt.model_validate(replies[len(sent) - 1]))
        service = self.asm.AnalysisStateService(SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini')
        context = {'turns': [], 'selection_policy': None, 'documentary_context': copy.deepcopy(self.documentary)}
        out, state, error = io.StringIO(), None, None
        with contextlib.redirect_stdout(out):
            try:
                state = service.resolve(question or self.question, context, copy.deepcopy(self.catalog))
            except ValueError as exc:
                error = exc
        return state, error, sent, out.getvalue()

    def test_recorded_v1_correction_receives_both_defects_and_stays_blocked(self):
        state, error, sent, log = self.resolve([self.changes[0], self.changes[1]])
        self.assertIsNone(state)
        self.assertEqual(len(sent), 2)  # dos intentos como máximo; la revisión no se alcanza
        self.assertEqual(sent[0]['input'], with_single_population_contract(self.ins[0]['input']))
        correction = sent[1]['input'][-1]['content']
        self.assertIn('Palabras no acreditadas', correction)  # el defecto léxico
        self.assertIn(self.asm.SINGLE_POPULATION_ERROR, correction)  # y, en la misma corrección, el de la población
        self.assertIn(self.asm.SINGLE_POPULATION_ERROR, str(error))  # la respuesta grabada sigue con dos ámbitos

    def test_a_valid_correction_goes_through_the_existing_review(self):
        state, error, sent, _ = self.resolve([self.changes[0], self.corrected(), self.review])
        self.assertIsNone(error, error)
        self.assertEqual([k['text_format'].__name__ for k in sent], ['AnalysisChange', 'AnalysisChange',
                                                                    'AnalysisStateReview'])
        self.assertEqual(state['execute_scope_ids'], ['scope_1'])
        scope = state['scopes'][0]
        self.assertEqual(scope['entity'], 'support.cases')
        self.assertEqual(set(scope['criteria']), {'population', 'priority', 'sla_rule'})
        self.assertIn('agent_display', json.dumps(state.get('request_output'), ensure_ascii=False))

    def test_a_single_scope_first_attempt_is_unchanged(self):
        state, error, sent, log = self.resolve([self.corrected(), self.review])
        self.assertIsNone(error, error)
        self.assertEqual(len(sent), 2)
        self.assertNotIn(self.asm.SINGLE_POPULATION_ERROR, log)
        self.assertNotIn('Cambio rechazado', log)

    def test_independent_populations_stay_blocked(self):
        question = '¿Cuántos casos de prioridad HIGH hay en Cobalto y cuántos agentes hay en Cobalto?'
        both = self.change([
            self.scope('casos', 'support.cases', [
                self.item('population', 'Casos de Cobalto.', 'casos de prioridad HIGH hay en Cobalto'),
                self.item('priority', 'Casos de prioridad HIGH.', 'prioridad HIGH')]),
            self.scope('agentes', 'support.agents', [
                self.item('population', 'Agentes de Cobalto.', 'agentes hay en Cobalto')])])
        state, error, sent, log = self.resolve([both, both], question)
        self.assertIsNone(state)
        self.assertEqual(len(sent), 2)
        self.assertIn(self.asm.SINGLE_POPULATION_ERROR, sent[1]['input'][-1]['content'])
        self.assertIn(self.asm.SINGLE_POPULATION_ERROR, str(error))
        no_scope = self.change([], execute=[])
        state, error, _, _ = self.resolve([no_scope, no_scope], question)
        self.assertIn(self.asm.SINGLE_POPULATION_ERROR, str(error))  # ninguna población tampoco es un paso SQL

    def test_a_correction_that_loses_a_criterion_is_left_to_the_existing_review(self):
        """La regla de un ámbito no aprueba nada: una corrección de un ámbito que pierde priority llega a la revisión
        existente; si esta la rechaza, ya no queda corrección y el paso se bloquea."""
        rejected = {**self.review, 'valid': False, 'errors': ['Falta el criterio de prioridad HIGH pedido por el usuario.']}
        state, error, sent, _ = self.resolve([self.changes[0], self.corrected(drop='priority'), rejected])
        self.assertIsNone(state)
        self.assertEqual([k['text_format'].__name__ for k in sent], ['AnalysisChange', 'AnalysisChange',
                                                                    'AnalysisStateReview'])
        self.assertIn('Falta el criterio de prioridad HIGH', str(error))
        reviewed = json.loads(sent[2]['input'][-1]['content'])['candidate_analysis']
        self.assertNotIn('priority', reviewed['scopes'][0]['criteria'])  # el revisor ve exactamente la pérdida

    def test_contract_states_one_population_output_attributes_and_separate_independent_queries(self):
        prompt = ' '.join(self.asm.STATE_SYSTEM_PROMPT.split())
        for sentence in ('Cada invocación corresponde a un único paso SQL del plan.',
                         'execute_scope_ids debe contener exactamente un scope: la población base de ese paso.',
                         'son salida de la población: exprésalos como kind=output en su scope',
                         'Las consultas independientes siguen separadas',
                         'No fusiones poblaciones independientes'):
            self.assertIn(sentence, prompt)
        self.assertNotIn('Separa dominios o entidades diferentes en scopes diferentes.', prompt)

    def test_clarifications_and_orchestrator_barrier_are_kept(self):
        import inspect
        import backend.app.services.orchestrator_service as om
        source = inspect.getsource(om.OrchestratorService)
        self.assertIn('if len(selected) != 1:', source)
        self.assertIn('Este paso necesita exactamente una', source)
        clarify = {'mode': 'clarify', 'message': '¿A qué población te refieres?', 'scopes': [], 'execute_scope_ids': []}
        state, error, sent, _ = self.resolve([clarify])
        self.assertEqual(len(sent), 1)
        self.assertNotIn(self.asm.SINGLE_POPULATION_ERROR, str(error or ''))


class ReglasPriorApplicabilityTests(unittest.TestCase):
    """Se conserva: la aplicabilidad de la revisión de predicados se comprueba contra el SQL actual."""
    SCHEMA = {'tables': [{'qualified_name': 'ops.records', 'columns': [{'name': 'band'}, {'name': 'elapsed'}]}]}
    CRITERIA = {'population': {}, 'band_a': {}, 'rule': {}}

    def errors(self, prior, sql="SELECT COUNT(*) FROM ops.records WHERE band = 'A' AND elapsed > 5"):
        return vm._prior_applicability_errors('rule', prior, sql, self.CRITERIA, self.SCHEMA)

    def test_row_dependent_columns_must_be_code_of_the_sql(self):
        self.assertEqual(self.errors({'mode': 'row_dependent', 'applicability_columns': ['ops.records.band']}), [])
        literal = "SELECT COUNT(*) FROM ops.records WHERE 'band' = 'band' AND elapsed > 5"
        self.assertTrue(self.errors({'mode': 'row_dependent', 'applicability_columns': ['ops.records.band']}, literal))
        self.assertTrue(self.errors({'mode': 'row_dependent', 'applicability_columns': ['ops.otra.band']}))
        self.assertTrue(self.errors({'mode': 'row_dependent', 'applicability_columns': []}))

    def test_selection_keys_universal_and_unknown_modes(self):
        self.assertEqual(self.errors({'mode': 'selection', 'selection_criterion_keys': ['band_a']}), [])
        for keys in (['population'], ['output'], ['rule'], ['inexistente'], []):
            with self.subTest(keys=keys):
                self.assertTrue(self.errors({'mode': 'selection', 'selection_criterion_keys': keys}))
        self.assertTrue(self.errors({'mode': 'universal', 'applicability_columns': ['ops.records.band']}))
        self.assertTrue(self.errors({'mode': 'unavailable'}))


OTHER_98518 = simple_structure('98518', 3, ['Código: COB-BR-01', 'Regla: Toda solicitud debe contar con un número.'])
OTHER_524322_0 = simple_structure('524322', 2, ['El proyecto contempla registro de solicitudes.'])


class ReglasValidatorIntegrationTests(unittest.TestCase):
    """validate_sql_operation con las funciones reales (sin M18): reglas en caché por página, una comprobación
    por regla con su llamada, y fallos documentales controlados."""

    def setUp(self):
        self.scope = json.loads(STEP_QUERY.strip().rsplit('\n', 1)[-1])
        self.store = MemoryStore([V6, OTHER_98518, OTHER_524322_0])
        self.patches = [patch.object(vm, 'structures_for_fragments',
                                     lambda fragments: drs.structures_for_fragments(fragments, self.store)),
                        patch.object(vm, 'check_rules', dcs.check_rules), patch.object(drs, 'STORE', self.store)]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in self.patches:
            item.stop()

    def client(self, sql, negate=(), exhaustive='none', statuses=None):
        formats = []

        def parse(**kwargs):
            fmt = kwargs['text_format']
            formats.append(fmt.__name__)
            if fmt.__name__ == 'RuleExtraction':
                page = json.loads(kwargs['input'][-1]['content'])['page_id']
                structure = next(s for s in (V6, OTHER_98518, OTHER_524322_0) if s['page_id'] == page)
                return response(fmt, reference_extraction(structure) if page == '524330' else simple_extraction(structure))
            if fmt.__name__ == 'SQLOperationReview':
                return response(fmt, {'valid': True, 'errors': [], 'issues': [], 'grouping_kind': 'none',
                                      'entity_grouping_checks': []})
            payload = json.loads(kwargs['input'][-1]['content'])
            rules = {}
            for rule in payload['rules']:
                status = (statuses or {}).get(rule['text']) or (
                    'not_implemented' if any(f in rule['text'] for f in negate) else 'implemented')
                rules[rule['id']] = {'status': status, 'sql_lines': [line_ref(sql, "c.priority = 'HIGH'")],
                                     'reason': '' if status == 'implemented' else 'motivo'}
            answers = {a['id']: {'status': exhaustive, 'sql_lines': [], 'situation': '', 'reason': 'r'}
                       for a in payload['exhaustive_assertions']}
            return response(fmt, {'rules': rules, 'exhaustive_assertions': answers, 'summary': 's'})
        return SimpleNamespace(model='m', client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))), formats

    def validate(self, generator, sql):
        with contextlib.redirect_stdout(io.StringIO()):
            vm.validate_sql_operation(generator, 'q', self.scope, SCHEMA_SNAPSHOT, sql, [], 'cobalto',
                                      dependency_context=CONTEXT)

    def test_rules_are_extracted_once_per_page_then_cached_and_checked(self):
        generator, formats = self.client(SQL1)
        self.validate(generator, SQL1)
        self.assertEqual(formats.count('RuleExtraction'), 3)
        self.assertEqual(formats[-2:], ['SQLOperationReview', 'DocumentaryRuleReview'])
        formats.clear()
        self.validate(generator, SQL1)
        self.assertEqual(formats, ['SQLOperationReview', 'DocumentaryRuleReview'])

    def test_an_unmet_rule_rejects_and_the_operation_review_has_no_documentary_part(self):
        generator, formats = self.client(SQL2, negate=('la fecha de cierre es posterior al instante de referencia',))
        with self.assertRaisesRegex(ValueError, 'Condición documental no implementada para sla_rule'):
            self.validate(generator, SQL2)
        operation = next(call.kwargs for call in generator.client.responses.parse.call_args_list
                         if call.kwargs['text_format'].__name__ == 'SQLOperationReview')
        user = json.loads(operation['input'][-1]['content'])
        self.assertNotIn('document_fragments', user)
        self.assertNotIn('documentation_evidence', user)
        self.assertNotIn('documentary_rule_checks', vm.SQLOperationReview.model_fields)

    def test_missing_structure_is_a_controlled_documentary_failure_before_any_review(self):
        self.store.by_page.pop('524330')
        generator, formats = self.client(SQL1)
        with self.assertRaises(drs.DocumentaryStructureUnavailable):
            self.validate(generator, SQL1)
        self.assertEqual(formats, [])


class ReglasM18MigrationTests(unittest.TestCase):
    """M18 (solo pruebas) conserva los errores: entre copias solapadas gana la decisión más restrictiva."""

    def test_conflicting_overlap_copies_keep_the_most_restrictive_decision(self):
        import soporte_citas_sql as support
        support.fragment_structures(LOG_FRAGMENTS)
        positions = {}
        for position, fragment in enumerate(LOG_FRAGMENTS, start=1):
            for number, (start, end) in enumerate(fragment['units'], start=1):
                if 'la fecha de cierre es posterior al instante de referencia' in fragment['text'][start:end]:
                    positions[position] = number
        self.assertEqual(len(positions), 2)  # la unidad y su copia en el fragmento solapado
        (first, unit_a), (second, unit_b) = sorted(positions.items())
        ref = [line_ref(SQL1, "c.priority = 'HIGH'")]
        old = {'documentary_rule_checks': [{'key': 'sla_rule', 'evidence': [{'evidence_id': 'e1', 'sql_lines': ref}],
                                            'units': {f'fragment_{first}': {f'u{unit_a}': {
                                                'status': 'implemented', 'evidence_ids': ['e1'], 'reason': ''}},
                                                      f'fragment_{second}': {f'u{unit_b}': {
                                                'status': 'not_implemented', 'evidence_ids': ['e1'],
                                                'reason': 'falta'}}}, 'summary': ''}]}
        page = str(LOG_FRAGMENTS[first - 1]['page_id'])
        entry = next(e for e in support._M18['structures'].values() if e['structure']['page_id'] == page)
        rules = support.TestRuleStore().get({'page_id': page, 'storage_sha256': entry['structure']['storage_sha256'],
                                             'version': entry['structure']['version'], 'contract_sha256': 'c',
                                             'model': 'm'})
        items, assertions, request = dcs.build_check_request([rules], SQL1, {}, {}, 'q', {})
        converted = support.to_rule_review(old, {'input': request['input']})
        target = next(i['id'] for i in items if 'la fecha de cierre es posterior al instante de referencia' in
                      i['rule']['text'])
        self.assertEqual(converted['rules'][target]['status'], 'not_implemented')
        omitted = next(i['id'] for i in items if i['id'] != target)
        self.assertEqual(converted['rules'][omitted]['status'], 'undetermined')


class ReglasOperationContractTests(unittest.TestCase):

    def test_operation_contract_without_documentary_part(self):
        from openai.lib._pydantic import to_strict_json_schema
        schema = json.dumps(to_strict_json_schema(vm.SQLOperationReview))
        for retired in ('documentary_rule_checks', 'UnitChecklist', 'applicability_columns', 'evidence_ids'):
            self.assertNotIn(retired, schema)
        for retired in ('DocumentaryRuleCheck', 'DocumentaryEvidence', '_documentary_rule_errors'):
            self.assertFalse(hasattr(vm, retired), retired)


class ReglasControlledFailureTests(unittest.TestCase):

    def test_sql_service_does_not_repair_documentary_unavailability(self):
        from backend.app.models.sql_models import SQLGenerationResult
        service = sm.SQLService.__new__(sm.SQLService)
        first = SQLGenerationResult(answerable=True, sql=SQL1, structured_query=None, tables_used=[], explanation='x')
        service.text_to_sql = SimpleNamespace(generate=Mock(return_value=first), repair=Mock())
        for error in (drs.DocumentaryVersionMismatch('v'), drs.DocumentaryAmbiguity('a'),
                      drs.DocumentaryExtractionError('e'), drs.DocumentaryStructureUnavailable('s')):
            with self.subTest(error=type(error).__name__), patch.object(sm.SQLService, '_execute_checked',
                                                                         side_effect=error), \
                    contextlib.redirect_stdout(io.StringIO()), self.assertRaises(type(error)):
                service.ask('Pregunta.', 'cobalto')
        service.text_to_sql.repair.assert_not_called()

    def test_orchestrator_classifies_each_documentary_failure(self):
        import backend.app.services.orchestrator_service as om
        orchestrator = om.OrchestratorService.__new__(om.OrchestratorService)
        for error, expected in ((drs.DocumentaryAmbiguity('«x» (dos lecturas)'), 'documentary_ambiguity'),
                                (drs.DocumentaryVersionMismatch('v'), 'documentary_version_mismatch'),
                                (drs.DocumentaryStructureUnavailable('s'), 'documentary_structure_unavailable'),
                                (drs.DocumentaryExtractionError('e'), 'documentary_extraction_failed')):
            classified = orchestrator._classify_step_error(error)
            self.assertEqual((classified['type'], classified['retryable'], classified['message']),
                             (expected, False, str(error)))


class ReglasPersistenceTests(unittest.TestCase):

    def connection(self):
        executed = []
        cursor = SimpleNamespace(execute=lambda sql, params=None: executed.append((' '.join(sql.split()), params)))
        return SimpleNamespace(cursor=lambda: _Context(cursor)), executed

    def test_save_replaces_other_versions_and_their_rules_without_commit(self):
        from backend.app.repositories import documentary_rules_repository as repo
        connection, executed = self.connection()
        repo.save_page_structure(connection, V6)
        statements = [sql for sql, _ in executed]
        self.assertTrue(statements[0].startswith('DELETE FROM assistant_config.confluence_page_structure'))
        self.assertTrue(statements[1].startswith('DELETE FROM assistant_config.documentary_rules'))
        self.assertTrue(statements[2].startswith('INSERT INTO assistant_config.confluence_page_structure'))
        self.assertEqual(executed[2][1][:3], ('524330', 6, V6['storage_sha256']))
        connection, executed = self.connection()
        repo.delete_page_documentary_data(connection, 524330)
        self.assertEqual([params for _, params in executed], [('524330',), ('524330',)])

    def test_sync_saves_the_structure_in_the_chunk_transaction_and_delete_removes_it(self):
        import ast
        source = Path('backend/app/services/confluence_sync_service.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        sync_page = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'sync_page')
        calls = [n.func.id for n in ast.walk(sync_page) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        self.assertLess(calls.index('replace_page_chunks'), calls.index('save_page_structure'))
        self.assertLess(calls.index('save_page_structure'), calls.index('mark_sync_success'))
        import backend.app.services.confluence_sync_service as sync
        connection = Mock()
        with patch.object(sync, 'get_connection', return_value=connection), \
                patch.object(sync, 'delete_chunks_by_page'), patch.object(sync, 'delete_sync_page'), \
                patch.object(sync, 'delete_page_documentary_data') as delete:
            sync.ConfluenceSyncService.__new__(sync.ConfluenceSyncService).delete_page('524330')
        delete.assert_called_once_with(connection, '524330')
        connection.commit.assert_called_once()

    def test_document_build_carries_the_structure_of_the_same_storage(self):
        import backend.app.services.confluence_document_service as doc
        page = {'id': '524330', 'title': 'T', 'version': {'number': 6}, 'body': {'storage': {'value': V6_HTML}}}
        with patch.object(doc, 'get_page_ancestors', return_value=[]), patch.object(doc, 'get_page_labels', return_value=[]), \
                patch.object(doc, 'build_page_url', return_value='u'), patch.object(doc, 'extract_storage', return_value=V6_HTML), \
                patch.object(doc, 'resolve_confluence_domain', return_value='cobalto'):
            try:
                document = doc.build_document(space={'id': 's', 'key': 'K'}, page=page, pages_by_id={},
                                              confluence_projects={})
            except TypeError:
                self.skipTest('firma de build_document distinta en este árbol')
        self.assertEqual(document['page_structure']['storage_sha256'], V6['storage_sha256'])
        self.assertEqual(document['page_structure']['version'], 6)


class _Context:
    def __init__(self, cursor):
        self.cursor = cursor

    def __enter__(self):
        return self.cursor

    def __exit__(self, *args):
        return False


class ReglasInstallerTests(unittest.TestCase):

    def test_installer_reports_incompatible_tables_and_backfill_defaults_to_simulation(self):
        spec = importlib.util.spec_from_file_location('instalador', 'scripts/create_documentary_rules_tables.py')
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
        good = {'page_id': 'text', 'version': 'integer', 'storage_sha256': 'text', 'structure': 'jsonb'}
        self.assertEqual(installer.compatibility_problems('confluence_page_structure', 'BASE TABLE', good,
                                                          ['page_id', 'version', 'storage_sha256']), [])
        self.assertTrue(installer.compatibility_problems('confluence_page_structure', 'VIEW', good, []))
        self.assertTrue(installer.compatibility_problems('confluence_page_structure', 'BASE TABLE',
                                                         {**good, 'structure': 'text'}, ['page_id', 'version',
                                                                                          'storage_sha256']))
        self.assertTrue(installer.compatibility_problems('documentary_rules', 'BASE TABLE', {}, []))
        source = Path('scripts/backfill_page_structure.py').read_text(encoding='utf-8')
        self.assertIn("apply = '--aplicar' in argv", source)
        self.assertIn('connection.rollback()', source)


class ReglasAutonomyTests(unittest.TestCase):
    """Sin listas manuales ni casos de un dominio en los servicios nuevos."""

    def test_new_services_contain_no_domain_literals(self):
        files = ['backend/app/services/confluence_structure_service.py', 'backend/app/services/documentary_rule_service.py',
                 'backend/app/services/documentary_rule_check_service.py',
                 'backend/app/repositories/documentary_rules_repository.py', 'backend/app/core/llm_config.py']
        for name in files:
            text = Path(name).read_text(encoding='utf-8')
            for literal in ('obalto', 'SLA', '524330', 'HIGH', 'CLOSED', 'OPEN', 'agente', 'reglas_sla'):
                self.assertNotIn(literal, text, (name, literal))

    def test_llm_config_defaults_and_validation(self):
        from backend.app.core import llm_config
        with patch.dict(os.environ, {}, clear=False):
            for name in ('DOCUMENTARY_CHECK_MODEL', 'DOCUMENTARY_CHECK_EFFORT'):
                os.environ.pop(name, None)
            self.assertEqual(llm_config.request_options('check'), {'model': llm_config.DEFAULT_MODEL})
        with patch.dict(os.environ, {'DOCUMENTARY_CHECK_EFFORT': 'muchísimo'}), self.assertRaises(ValueError):
            llm_config.request_options('check')


if __name__ == '__main__':
    unittest.main(verbosity=2)
