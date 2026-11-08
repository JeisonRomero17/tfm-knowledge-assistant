"""Controles del prototipo de vínculo valor-fila (sin red ni LLM). Dominios inventados: ninguna regla por caso."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, '.')
from backend.app.models.synthesis_models import SynthesisGeneration, ValueClaim

_spec = importlib.util.spec_from_file_location('prototipo_vinculo', Path(__file__).with_name('prototipo_vinculo.py'))
pv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pv)
E = 'paso_sql'


def ev(text, field, row=None, evidence=E):
    return ValueClaim(text=text, source='evidence_value', reference={'evidence_id': evidence, 'field': field, 'row': row})


def gen(claims, used=(E,)):
    return SynthesisGeneration(answer='x', used_evidence_ids=list(used), evidence_sufficient=True, operations=[], value_claims=list(claims))


def sql_index(rows):
    return {E: {'evidence_id': E, 'step_id': 'paso', 'tool': 'sql_query', 'data': {'rows': rows}}}


def classes(body, rows, claims):
    return [item['clase'] for item in pv.analyze(body, gen(claims), sql_index(rows))]


GROUPS = [{'zona': 'Norte', 'pedidos': 7, 'dias': 3}, {'zona': 'Sur', 'pedidos': 3, 'dias': 9}, {'zona': 'Este', 'pedidos': 12, 'dias': 3}]
TOTALS = [ev('7', 'pedidos', 0), ev('3', 'pedidos', 1), ev('12', 'pedidos', 2)]


class ValorIntercambiadoTests(unittest.TestCase):
    def test_correct_pairs_are_bound(self):
        self.assertEqual(set(classes('- Norte: 7\n- Sur: 3\n- Este: 12', GROUPS, TOTALS)), {'vinculado'})

    def test_swapped_values_are_a_contradiction(self):
        self.assertEqual(classes('- Norte: 3\n- Sur: 7\n- Este: 12', GROUPS, TOTALS).count('contradiccion_valor'), 2)

    def test_prose_is_split_only_when_it_names_several_rows(self):
        self.assertEqual(classes('Hay 3 en Norte, 7 en Sur y 12 en Este.', GROUPS, TOTALS).count('contradiccion_valor'), 2)

    def test_uses_declared_field_not_any_number_of_the_row(self):
        # 3 está en la fila Norte, pero en dias: el campo declarado es pedidos.
        self.assertEqual(classes('- Norte: 3', GROUPS, [ev('3', 'pedidos', 1)]), ['contradiccion_valor'])
        self.assertEqual(classes('- Norte: 3', GROUPS, [ev('3', 'dias', 0)]), ['vinculado'])

    def test_declared_row_with_equal_value_is_not_a_contradiction(self):
        rows = [{'zona': 'Norte', 'pedidos': 4}, {'zona': 'Sur', 'pedidos': 4}, {'zona': 'Este', 'pedidos': 2}]
        self.assertEqual(set(classes('- Norte: 4\n- Sur: 4\n- Este: 2', rows, [ev('4', 'pedidos', 0), ev('2', 'pedidos', 2)])), {'vinculado'})

    def test_claim_without_row_still_uses_the_named_row(self):
        self.assertEqual(classes('- Norte: 3', GROUPS, [ev('3', 'pedidos')]), ['contradiccion_valor'])


class EtiquetaIntercambiadaTests(unittest.TestCase):
    ROWS = [{'codigo': 'FAC-1', 'estado': 'PAGADA', 'importe': 10}, {'codigo': 'FAC-2', 'estado': 'PAGADA', 'importe': 20},
            {'codigo': 'FAC-3', 'estado': 'ANULADA', 'importe': 30}]
    IDS = [ev('FAC-1', 'codigo', 0), ev('FAC-3', 'codigo', 2)]

    def test_key_with_label_of_other_row_is_a_contradiction(self):
        self.assertIn('contradiccion_etiqueta', classes('- FAC-1 — ANULADA', self.ROWS, self.IDS))

    def test_correct_key_and_label(self):
        self.assertNotIn('contradiccion_etiqueta', classes('- FAC-1 — PAGADA\n- FAC-3 — ANULADA', self.ROWS, self.IDS))

    def test_negated_label_is_not_a_contradiction(self):
        self.assertEqual(pv.blocking(pv.analyze('FAC-1 no está ANULADA.', gen(self.IDS), sql_index(self.ROWS))), [])

    def test_monday_items_swapped_status(self):
        index = {f'i{n}': {'evidence_id': f'i{n}', 'step_id': 'm', 'tool': 'monday_search',
                           'data': {'id': str(n), 'name': name, 'column_values': [{'id': 'estado', 'text': status}]}}
                 for n, (name, status) in enumerate([('Diseño de red', 'En curso'), ('Migración', 'Listo')])}
        found = pv.analyze('- Diseño de red — Listo', gen([], used=index), index)
        self.assertEqual([f['clase'] for f in found], ['contradiccion_etiqueta'])


class NombresParecidosTests(unittest.TestCase):
    def test_longer_name_wins(self):
        rows = [{'agente': 'Ana', 'casos': 2}, {'agente': 'Ana María', 'casos': 5}]
        claims = [ev('2', 'casos', 0), ev('5', 'casos', 1)]
        self.assertEqual(classes('- Ana María: 5\n- Ana: 2', rows, claims), ['vinculado', 'vinculado'])
        self.assertEqual(classes('- Ana María: 2', rows, claims), ['contradiccion_valor'])

    def test_word_inside_another_word_is_not_a_mention(self):
        rows = [{'estado': 'OPEN', 'n': 2}, {'estado': 'REOPENED', 'n': 5}]
        claims = [ev('2', 'n', 0), ev('5', 'n', 1)]
        self.assertEqual(classes('- REOPENED: 5', rows, claims), ['vinculado'])
        self.assertEqual(classes('- REOPENED: 2', rows, claims), ['contradiccion_valor'])

    def test_hyphenated_code_is_one_entity(self):
        rows = [{'codigo': 'A-1', 'n': 2}, {'codigo': 'A-10', 'n': 5}]
        self.assertEqual(classes('- A-10: 5', rows, [ev('5', 'n', 1), ev('A-10', 'codigo', 1)]).count('contradiccion_valor'), 0)


class TraduccionTests(unittest.TestCase):
    ROWS = [{'estado': 'IN_PROGRESS', 'n': 4}, {'estado': 'CLOSED', 'n': 2}]
    CLAIMS = [ev('4', 'n', 0), ev('2', 'n', 1)]

    def test_translated_label_is_unresolved_and_does_not_block(self):
        self.assertEqual(classes('- En curso: 4\n- Cerrados: 2', self.ROWS, self.CLAIMS), ['sin_entidad', 'sin_entidad'])

    def test_swapped_translated_values_are_not_detected_documented_limit(self):
        self.assertEqual(pv.blocking(pv.analyze('- En curso: 2\n- Cerrados: 4', gen(self.CLAIMS), sql_index(self.ROWS))), [])


class VariasMetricasTests(unittest.TestCase):
    def test_two_metrics_of_one_row(self):
        self.assertEqual(classes('- Sur: 3 pedidos, 9 días', GROUPS, [ev('3', 'pedidos', 1), ev('9', 'dias', 1)]), ['vinculado', 'vinculado'])

    def test_metric_of_another_row_is_detected(self):
        self.assertIn('contradiccion_valor', classes('- Norte: 7 pedidos, 9 días', GROUPS, [ev('7', 'pedidos', 0), ev('9', 'dias', 1)]))

    def test_metrics_swapped_within_a_row_are_not_detected_documented_limit(self):
        body = '- Sur: 9 pedidos, 3 días'
        claims = [ev('9', 'dias', 1), ev('3', 'pedidos', 1)]
        self.assertEqual(pv.blocking(pv.analyze(body, gen(claims), sql_index(GROUPS))), [])


class ValoresRepetidosTests(unittest.TestCase):
    def test_equal_values_in_two_rows(self):
        self.assertEqual(set(classes('- Norte: 3\n- Este: 3', GROUPS, [ev('3', 'dias', 0)])), {'vinculado'})

    def test_same_label_in_two_rows_accepts_either_value(self):
        rows = [{'zona': 'Norte', 'mes': 'enero', 'n': 2}, {'zona': 'Norte', 'mes': 'febrero', 'n': 5}, {'zona': 'Sur', 'mes': 'enero', 'n': 7}]
        self.assertEqual(classes('- Norte: 5', rows, [ev('5', 'n', 1)]), ['vinculado'])
        self.assertEqual(classes('- Norte: 7', rows, [ev('7', 'n', 2)]), ['contradiccion_valor'])


class TotalesDerivadosTests(unittest.TestCase):
    def derived(self, text, *operands):
        return ValueClaim(text=text, source='derivation', derivation={
            'operation': 'sum', 'operands': [{'evidence_id': E, 'field': 'pedidos', 'row': i} for i in operands]})

    def test_total_without_entity_is_not_a_contradiction(self):
        self.assertEqual(classes('El total es 22.', GROUPS, [self.derived('22', 0, 1, 2)]), ['derivado'])

    def test_derived_value_next_to_entity_is_not_blocked(self):
        self.assertEqual(classes('- Norte: 22 acumulados', GROUPS, [self.derived('22', 0, 1, 2)]), ['derivado'])


class NoInterpretableTests(unittest.TestCase):
    def test_several_entities_with_values_in_one_clause_do_not_block(self):
        found = pv.analyze('Norte e Este tienen 7 y 12 respectivamente', gen(TOTALS), sql_index(GROUPS))
        self.assertEqual(pv.blocking(found), [])

    def test_comparison_in_one_row_does_not_block(self):
        self.assertEqual(pv.blocking(pv.analyze('Norte supera los 3.', gen(TOTALS), sql_index(GROUPS))), [])

    def test_negation_does_not_block(self):
        self.assertEqual(pv.blocking(pv.analyze('Norte no tiene 3.', gen(TOTALS), sql_index(GROUPS))), [])

    def test_value_without_entity_does_not_block(self):
        self.assertEqual(classes('Hay 3 zonas con pocos pedidos.', GROUPS, TOTALS), ['sin_entidad'])

    def test_single_row_result_is_out_of_scope(self):
        self.assertEqual(classes('Norte: 9', [{'zona': 'Norte', 'pedidos': 7}], [ev('9', 'pedidos', 0)]), [])


if __name__ == '__main__':
    unittest.main(verbosity=1)
