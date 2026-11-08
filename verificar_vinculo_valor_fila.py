"""Vínculo valor-fila en síntesis y comprobación del día actual (sin red ni LLM). Dominios inventados: sin reglas por caso."""
from verificar_cierre_pre_mediciones import *

import contextlib
import io
import json
import unittest
from pathlib import Path

from backend.app.models.synthesis_models import SynthesisGeneration, ValueClaim
from backend.app.services import value_binding_service as vb
from backend.app.services.synthesis_service import SynthesisEvidenceError, SynthesisService
from verificar_suficiencia_operaciones import run as run_synthesis, gen as make_gen, ev as make_ev
from verificar_tamano_resultados import step as make_step

E = 'paso_sql'


def vf_ev(text, field, row=None, evidence=E):
    return ValueClaim(text=text, source='evidence_value', reference={'evidence_id': evidence, 'field': field, 'row': row})


def vf_gen(answer, claims, used=(E,)):
    return SynthesisGeneration(answer=answer, used_evidence_ids=list(used), evidence_sufficient=True, operations=[], value_claims=list(claims))


def vf_index(rows):
    return {E: {'evidence_id': E, 'step_id': 'paso', 'tool': 'sql_query', 'data': {'rows': rows}}}


def vf_classes(body, rows, claims):
    return [item['clase'] for item in vb.analyze(vf_gen(body, claims), vf_index(rows))]


def vf_blocking(body, rows, claims):
    return [c for c in vf_classes(body, rows, claims) if c in vb.BLOCKING]


GROUPS = [{'zona': 'Norte', 'pedidos': 7, 'dias': 3}, {'zona': 'Sur', 'pedidos': 3, 'dias': 9}, {'zona': 'Este', 'pedidos': 12, 'dias': 3}]
TOTALS = [vf_ev('7', 'pedidos', 0), vf_ev('3', 'pedidos', 1), vf_ev('12', 'pedidos', 2)]


class VinculoValorIntercambiadoTests(unittest.TestCase):
    def test_correct_pairs_are_bound(self):
        self.assertEqual(set(vf_classes('- Norte: 7\n- Sur: 3\n- Este: 12', GROUPS, TOTALS)), {'vinculado'})

    def test_swapped_values_are_a_contradiction(self):
        self.assertEqual(vf_classes('- Norte: 3\n- Sur: 7\n- Este: 12', GROUPS, TOTALS).count('contradiccion_valor'), 2)

    def test_table_row(self):
        self.assertEqual(vf_classes('| Norte | 3 |', GROUPS, TOTALS), ['contradiccion_valor'])

    def test_prose_is_split_only_when_it_names_several_rows(self):
        self.assertEqual(vf_classes('Hay 3 en Norte, 7 en Sur y 12 en Este.', GROUPS, TOTALS).count('contradiccion_valor'), 2)

    def test_uses_declared_field_not_any_number_of_the_row(self):
        self.assertEqual(vf_classes('- Norte: 3', GROUPS, [vf_ev('3', 'pedidos', 1)]), ['contradiccion_valor'])
        self.assertEqual(vf_classes('- Norte: 3', GROUPS, [vf_ev('3', 'dias', 0)]), ['vinculado'])

    def test_declared_row_with_equal_value_is_not_a_contradiction(self):
        rows = [{'zona': 'Norte', 'pedidos': 4}, {'zona': 'Sur', 'pedidos': 4}, {'zona': 'Este', 'pedidos': 2}]
        claims = [vf_ev('4', 'pedidos', 0), vf_ev('2', 'pedidos', 2)]
        self.assertEqual(set(vf_classes('- Norte: 4\n- Sur: 4\n- Este: 2', rows, claims)), {'vinculado'})

    def test_claim_without_row_still_uses_the_named_row(self):
        self.assertEqual(vf_classes('- Norte: 3', GROUPS, [vf_ev('3', 'pedidos')]), ['contradiccion_valor'])

    def test_invalid_reference_is_left_to_its_own_check(self):
        self.assertEqual(vf_classes('- Norte: 7', GROUPS, [vf_ev('7', 'no_existe', 0)]), ['referencia_invalida'])
        self.assertEqual(vf_classes('- Norte: 7', GROUPS, [vf_ev('7', 'dias', 0)]), ['referencia_invalida'])

    def test_numbered_list_marker_is_not_a_value(self):
        self.assertEqual(vf_classes('1. Norte: 7', GROUPS, TOTALS), ['vinculado'])


class VinculoEtiquetaIntercambiadaTests(unittest.TestCase):
    ROWS = [{'codigo': 'FAC-1', 'estado': 'PAGADA', 'importe': 10}, {'codigo': 'FAC-2', 'estado': 'PAGADA', 'importe': 20},
            {'codigo': 'FAC-3', 'estado': 'ANULADA', 'importe': 30}]
    IDS = [vf_ev('FAC-1', 'codigo', 0), vf_ev('FAC-3', 'codigo', 2)]

    def test_key_with_label_of_other_row_is_a_contradiction(self):
        self.assertIn('contradiccion_etiqueta', vf_classes('- FAC-1 — ANULADA', self.ROWS, self.IDS))

    def test_correct_key_and_label_are_accepted(self):
        self.assertEqual(vf_blocking('- FAC-1 — PAGADA\n- FAC-3 — ANULADA', self.ROWS, self.IDS), [])

    def test_negated_label_is_not_a_contradiction(self):
        self.assertEqual(vf_blocking('FAC-1 no está ANULADA.', self.ROWS, self.IDS), [])

    def test_two_labels_without_a_key_are_not_a_contradiction(self):
        rows = [{'estado': 'PAGADA', 'cliente': 'Acme'}, {'estado': 'ANULADA', 'cliente': 'Beta'}, {'estado': 'PAGADA', 'cliente': 'Beta'}]
        self.assertEqual(vf_blocking('Acme — ANULADA', rows, []), [])

    def test_monday_items_swapped_status(self):
        index = {f'i{n}': {'evidence_id': f'i{n}', 'step_id': 'm', 'tool': 'monday_search',
                           'data': {'id': str(n), 'name': name, 'column_values': [{'id': 'estado', 'text': status}]}}
                 for n, (name, status) in enumerate([('Diseño de red', 'En curso'), ('Migración', 'Listo')])}
        found = vb.analyze(vf_gen('- Diseño de red — Listo', [], used=index), index)
        self.assertEqual([f['clase'] for f in found], ['contradiccion_etiqueta'])

    def test_monday_correct_status_is_accepted(self):
        index = {f'i{n}': {'evidence_id': f'i{n}', 'step_id': 'm', 'tool': 'monday_search',
                           'data': {'id': str(n), 'name': name, 'column_values': [{'id': 'estado', 'text': status}]}}
                 for n, (name, status) in enumerate([('Diseño de red', 'En curso'), ('Migración', 'Listo')])}
        self.assertEqual(vb.analyze(vf_gen('- Diseño de red — En curso', [], used=index), index), [])


class VinculoNombresParecidosTests(unittest.TestCase):
    def test_longer_name_wins(self):
        rows = [{'agente': 'Ana', 'casos': 2}, {'agente': 'Ana María', 'casos': 5}]
        claims = [vf_ev('2', 'casos', 0), vf_ev('5', 'casos', 1)]
        self.assertEqual(vf_classes('- Ana María: 5\n- Ana: 2', rows, claims), ['vinculado', 'vinculado'])
        self.assertEqual(vf_classes('- Ana María: 2', rows, claims), ['contradiccion_valor'])

    def test_word_inside_another_word_is_not_a_mention(self):
        rows = [{'estado': 'OPEN', 'n': 2}, {'estado': 'REOPENED', 'n': 5}]
        claims = [vf_ev('2', 'n', 0), vf_ev('5', 'n', 1)]
        self.assertEqual(vf_classes('- REOPENED: 5', rows, claims), ['vinculado'])
        self.assertEqual(vf_classes('- REOPENED: 2', rows, claims), ['contradiccion_valor'])

    def test_hyphenated_code_is_one_entity(self):
        rows = [{'codigo': 'A-1', 'n': 2}, {'codigo': 'A-10', 'n': 5}]
        self.assertEqual(vf_blocking('- A-10: 5', rows, [vf_ev('5', 'n', 1), vf_ev('A-10', 'codigo', 1)]), [])


class VinculoTraduccionTests(unittest.TestCase):
    ROWS = [{'estado': 'IN_PROGRESS', 'n': 4}, {'estado': 'CLOSED', 'n': 2}]
    CLAIMS = [vf_ev('4', 'n', 0), vf_ev('2', 'n', 1)]

    def test_translated_label_is_not_checked_and_does_not_block(self):
        self.assertEqual(vf_classes('- En curso: 4\n- Cerrados: 2', self.ROWS, self.CLAIMS), ['sin_entidad', 'sin_entidad'])

    def test_swapped_translated_values_are_not_detected_documented_limit(self):
        self.assertEqual(vf_blocking('- En curso: 2\n- Cerrados: 4', self.ROWS, self.CLAIMS), [])


class VinculoVariasMetricasTests(unittest.TestCase):
    def test_two_metrics_of_one_row(self):
        self.assertEqual(vf_classes('- Sur: 3 pedidos, 9 días', GROUPS, [vf_ev('3', 'pedidos', 1), vf_ev('9', 'dias', 1)]), ['vinculado', 'vinculado'])

    def test_metric_of_another_row_is_detected(self):
        self.assertIn('contradiccion_valor', vf_classes('- Norte: 7 pedidos, 9 días', GROUPS, [vf_ev('7', 'pedidos', 0), vf_ev('9', 'dias', 1)]))

    def test_metrics_swapped_within_a_row_are_not_detected_documented_limit(self):
        self.assertEqual(vf_blocking('- Sur: 9 pedidos, 3 días', GROUPS, [vf_ev('9', 'dias', 1), vf_ev('3', 'pedidos', 1)]), [])


class VinculoValoresRepetidosTests(unittest.TestCase):
    def test_equal_values_in_two_rows(self):
        self.assertEqual(set(vf_classes('- Norte: 3\n- Este: 3', GROUPS, [vf_ev('3', 'dias', 0)])), {'vinculado'})

    def test_label_of_several_rows_is_not_unequivocal(self):
        rows = [{'zona': 'Norte', 'mes': 'enero', 'n': 2}, {'zona': 'Norte', 'mes': 'febrero', 'n': 5}, {'zona': 'Sur', 'mes': 'enero', 'n': 7}]
        self.assertEqual(vf_classes('- Norte: 7', rows, [vf_ev('7', 'n', 2)]), ['filas_no_unicas'])
        self.assertEqual(vf_classes('- Norte: 5', rows, [vf_ev('5', 'n', 1)]), ['filas_no_unicas'])


class VinculoDerivadosTests(unittest.TestCase):
    def derived(self, text, *operands):
        return ValueClaim(text=text, source='derivation', derivation={
            'operation': 'sum', 'operands': [{'evidence_id': E, 'field': 'pedidos', 'row': i} for i in operands]})

    def test_total_without_entity(self):
        self.assertEqual(vf_classes('El total es 22.', GROUPS, [self.derived('22', 0, 1, 2)]), ['derivado'])

    def test_derived_value_next_to_entity_is_not_blocked(self):
        self.assertEqual(vf_classes('- Norte: 22 acumulados', GROUPS, [self.derived('22', 0, 1, 2)]), ['derivado'])

    def test_result_size_claim_is_other_source(self):
        claim = vf_ev('3', 'result_summary.returned_count')
        self.assertEqual(vf_classes('Aquí tienes 3 zonas:', GROUPS, [claim]), ['otra_fuente'])


class VinculoNoInterpretableTests(unittest.TestCase):
    def test_several_entities_in_one_clause(self):
        self.assertEqual(vf_blocking('Norte e Este tienen 7 y 12 respectivamente', GROUPS, TOTALS), [])
        self.assertIn('varias_entidades', vf_classes('Norte e Este tienen 7 y 12 respectivamente', GROUPS, TOTALS))

    def test_comparison_in_one_row(self):
        self.assertEqual(vf_classes('Norte supera los 3.', GROUPS, TOTALS), ['no_interpretable_comparacion'])

    def test_negation(self):
        self.assertEqual(vf_classes('Norte no tiene 3.', GROUPS, TOTALS), ['no_interpretable_comparacion'])

    def test_value_without_entity(self):
        self.assertEqual(vf_classes('Hay 3 zonas con pocos pedidos.', GROUPS, TOTALS), ['sin_entidad'])

    def test_single_row_result_is_out_of_scope(self):
        self.assertEqual(vf_classes('Norte: 9', [{'zona': 'Norte', 'pedidos': 7}], [vf_ev('9', 'pedidos', 0)]), [])

    def test_uncited_evidence_is_out_of_scope(self):
        self.assertEqual(vb.analyze(vf_gen('- Norte: 3', TOTALS, used=()), vf_index(GROUPS)), [])

    def test_summary_never_contains_text_or_values(self):
        findings = vb.analyze(vf_gen('- Norte: 3\nHay 3 zonas.', TOTALS), vf_index(GROUPS))
        text = json.dumps(vb.summary(findings), ensure_ascii=False)
        self.assertNotIn('Norte', text)
        self.assertEqual(vb.summary(findings)['contradicciones'], 1)
        self.assertEqual(vb.summary(findings)['no_comprobados'], 1)


def sql_step(rows):
    return make_step('s', 'sql_query', {'rows': rows, 'columns': list(rows[0]), 'generated_sql': 'SELECT 1', 'tables': [], 'row_count': len(rows),
                                        'returned_row_count': len(rows), 'total_row_count': len(rows), 'truncated': False}, domain='demo')


class VinculoFlujoSintesisTests(unittest.TestCase):
    QUESTION = '¿Cuántos pedidos hay por zona?'

    def generation(self, answer):
        return make_gen(answer, ['s_sql'], claims=[make_ev('7', 's_sql', 'pedidos', 0), make_ev('3', 's_sql', 'pedidos', 1), make_ev('12', 's_sql', 'pedidos', 2)])

    def steps(self):
        return {'s': sql_step(GROUPS)}

    def issues(self, answer, defects=None):
        _, index = SynthesisService.__new__(SynthesisService)._build_evidence(self.steps())
        with contextlib.redirect_stdout(io.StringIO()) as output:
            found = SynthesisService._generation_issues(self.QUESTION, self.generation(answer), index, self.steps(), defects=defects)
        return found, output.getvalue()

    def test_contradiction_is_a_value_claim_issue_with_code_and_no_values_in_refs(self):
        defects = []
        found, _ = self.issues('- Norte: 3\n- Sur: 7\n- Este: 12', defects)
        self.assertTrue(found['value_claim_issues'])
        contradiction = [d for d in defects if d['code'] == 'value_row_contradiction']
        self.assertEqual(contradiction[0]['refs'], ['s_sql.pedidos'])

    def test_label_contradiction_is_a_value_claim_issue_with_code(self):
        steps = {'s': sql_step(VinculoEtiquetaIntercambiadaTests.ROWS)}
        generation = make_gen('- FAC-1 — ANULADA', ['s_sql'], claims=[make_ev('FAC-1', 's_sql', 'codigo', 0)])
        _, index = SynthesisService.__new__(SynthesisService)._build_evidence(steps)
        defects = []
        with contextlib.redirect_stdout(io.StringIO()):
            found = SynthesisService._generation_issues('¿Qué facturas hay?', generation, index, steps, defects=defects)
        self.assertTrue(any('filas distintas' in issue for issue in found['value_claim_issues']))
        self.assertEqual([d['refs'] for d in defects if d['code'] == 'label_row_contradiction'], [['s']])

    def test_correct_answer_has_no_issue_and_logs_only_counts(self):
        found, log = self.issues('- Norte: 7\n- Sur: 3\n- Este: 12')
        self.assertEqual(found['value_claim_issues'], [])
        line = next(l for l in log.splitlines() if l.startswith('[SYNTHESIS VALUE BINDING]'))
        self.assertIn('"contradicciones": 0', line)
        self.assertNotIn('Norte', line)

    def test_not_checked_answer_is_published_and_logged_as_not_checked(self):
        found, log = self.issues('Norte e Este tienen 7 y 12 respectivamente; Sur, 3.')
        self.assertEqual([i for i in found['value_claim_issues'] if 'fila' in i], [])
        self.assertIn('no_comprobados', log)

    def test_single_correction_then_accepted(self):
        result, service, _ = run_synthesis(self.QUESTION, self.steps(), self.generation('- Norte: 3\n- Sur: 7\n- Este: 12'),
                                           self.generation('- Norte: 7\n- Sur: 3\n- Este: 12'))
        self.assertIn('Norte: 7', result.answer)
        self.assertEqual(service.client.responses.parse.call_count, 2)

    def test_persisting_contradiction_is_never_published(self):
        bad = self.generation('- Norte: 3\n- Sur: 7\n- Este: 12')
        with self.assertRaises(SynthesisEvidenceError):
            run_synthesis(self.QUESTION, self.steps(), bad, bad)

    def test_analysis_failure_neither_validates_nor_blocks(self):
        with patch.object(vb, 'analyze', side_effect=RuntimeError('fallo')):
            found, log = self.issues('- Norte: 3')
        self.assertIn('no_comprobado', log)
        self.assertEqual([i for i in found['value_claim_issues'] if 'fila' in i], [])


class VinculoRespuestaRealGrabadaTests(unittest.TestCase):
    FOLDER = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion/validacion_e3b/salida/E3b')

    def setUp(self):
        self.result = json.loads((self.FOLDER / 'resultado_interno.json').read_text(encoding='utf-8'))
        self.result = self.result.get('result', self.result)
        records = [json.loads(line) for line in (self.FOLDER.parent / 'registro/respuestas.jsonl').read_text(encoding='utf-8').splitlines()]
        text = next(c['text'] for r in records for o in r['body']['output'] for c in o.get('content') or []
                    if c.get('text') and 'value_claims' in c['text'])
        self.generation = SynthesisGeneration.model_validate_json(text)

    def findings(self, answer):
        _, index = SynthesisService.__new__(SynthesisService)._build_evidence(self.result['steps'])
        return vb.analyze(self.generation.model_copy(update={'answer': answer}), index)

    def test_recorded_answer_is_accepted(self):
        self.assertEqual({f['clase'] for f in self.findings(self.generation.answer)}, {'vinculado'})

    def test_recorded_answer_with_exchanged_totals_is_rejected(self):
        exchanged = self.generation.answer.replace('CLOSED: **2**', 'CLOSED: **4**').replace('IN_PROGRESS: **4**', 'IN_PROGRESS: **2**')
        self.assertEqual(sum(f['clase'] == 'contradiccion_valor' for f in self.findings(exchanged)), 2)


class DiaActualTests(unittest.TestCase):
    INSTANT = '2026-11-08T01:00:12.123456Z'
    SCHEMA = {'tables': []}

    def reference(self, sql, current_date='2026-11-08'):
        from backend.app.services.sql_operation_facts_service import temporal_reference
        return temporal_reference(sql, self.INSTANT, self.SCHEMA, current_date)

    def test_supported_forms_are_the_utc_transaction_day(self):
        for expression in ("CURRENT_DATE", "CURRENT_TIMESTAMP::date", "now()::date", "CAST(CURRENT_TIMESTAMP AS date)", "date(now())",
                           "date_trunc('day', CURRENT_TIMESTAMP)", "LOCALTIMESTAMP::date", "(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date"):
            with self.subTest(expression=expression):
                result = self.reference(f'SELECT {expression} FROM t')
                self.assertEqual((result['day_basis'], result['day_verified'], result['transaction_day_utc']),
                                 ('utc_transaction_day', True, '2026-11-08'))

    def test_other_zone_is_not_the_utc_day(self):
        result = self.reference("SELECT (CURRENT_TIMESTAMP AT TIME ZONE 'America/Lima')::date FROM t")
        self.assertEqual((result['day_basis'], result['day_verified']), ('other_zone', False))

    def test_mixed_utc_and_other_zone_is_other_zone(self):
        self.assertEqual(self.reference("SELECT CURRENT_DATE, (now() AT TIME ZONE 'America/Lima')::date FROM t")['day_basis'], 'other_zone')

    def test_instant_without_day_expression_states_no_day(self):
        result = self.reference('SELECT CURRENT_TIMESTAMP - c.created_at FROM t c')
        self.assertEqual((result['day_basis'], result['day_verified']), (None, False))

    def test_unsupported_form_is_not_recognised(self):
        self.assertIsNone(self.reference('SELECT clock_timestamp()::date FROM t')['day_basis'])

    def test_day_is_checked_against_the_value_read_in_the_transaction(self):
        self.assertFalse(self.reference('SELECT CURRENT_DATE FROM t', current_date='2026-11-07')['day_verified'])
        self.assertFalse(self.reference('SELECT CURRENT_DATE FROM t', current_date=None)['day_verified'])

    def notes(self, reference):
        from backend.app.services.execution_scope_service import temporal_notes
        return ' '.join(temporal_notes({'s': {'status': 'success', 'result': {'temporal_reference': reference}}}))

    def test_note_states_the_day_only_when_verified(self):
        self.assertIn('2026-11-08 (día UTC de esta transacción)', self.notes(self.reference('SELECT CURRENT_DATE FROM t')))
        self.assertIn('no comprobado', self.notes(self.reference('SELECT CURRENT_DATE FROM t', current_date='2026-11-07')))
        self.assertNotIn('Día actual', self.notes(self.reference('SELECT now() - c.x FROM t c')))
        self.assertIn('zona indicada', self.notes(self.reference("SELECT (now() AT TIME ZONE 'America/Lima')::date FROM t")))

    def test_undocumented_note_describes_the_comparison_and_assigns_no_zone(self):
        from backend.app.services.sql_operation_facts_service import temporal_reference
        schema = {'tables': [{'qualified_name': 'public.movements', 'columns': [{'name': 'attempted_at', 'type': 'timestamp without time zone'}]}]}
        text = self.notes(temporal_reference('SELECT now() - m.attempted_at FROM public.movements m', self.INSTANT, schema, '2026-11-08'))
        self.assertIn('convirtiendo el valor almacenado con la zona de la sesión (UTC)', text)
        self.assertIn('puede desplazarse', text)
        self.assertNotIn('están en UTC', text)


if __name__ == '__main__':
    unittest.main(verbosity=1)
