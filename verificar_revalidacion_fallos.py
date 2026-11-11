"""Fallos de la revalidación (8880be2, R1): P1 y P7, con las salidas reales grabadas, y sus regresiones (sin red ni LLM).

Fuente: cierre_pre_mediciones/bateria_revalidacion/salida/R1 (evidencia de d951e72, sin modificar).
- P1: el revisor del estado devolvió valid=false con un único error cuyo texto dice que no hay defecto. Corrección:
  comprobaciones por criterio (criterion_checks) antes de los defectos tipificados (defects); errors fuera del esquema del
  modelo; coherencia tipada. No se lee el texto: un error de una salida antigua sigue bloqueando.
- P7: el plan de salida citó «con su estado» (la pregunta dice «y su estado») y la validación literal lo rechazó.
  Corrección: el modelo señala el tramo por índices de palabras (request_span) y el backend copia el texto exacto.
  La exigencia literal se conserva: una cita no literal o un tramo no válido se siguen rechazando.
"""
from verificar_bateria_fallos import *

import copy
import io
import json
import contextlib
import unittest
from pathlib import Path
from types import SimpleNamespace

from backend.app.services import analysis_state_service as rv_asm
from backend.app.services import text_to_sql_service as rv_tsm

REVAL = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/bateria_revalidacion/salida/R1')
_RV_OUT, _RV_IN = {}, {}


def rv_output(attempt):
    if not _RV_OUT:
        for line in (REVAL / 'registro' / 'respuestas.jsonl').read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            body = row.get('body') or {}
            texts = [c['text'] for o in body.get('output') or [] for c in o.get('content') or [] if c.get('text')]
            _RV_OUT[row['attempt']] = texts[-1] if texts else None
    return _RV_OUT[attempt]


def rv_input(attempt):
    if not _RV_IN:
        for line in (REVAL / 'registro' / 'entradas.jsonl').read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            _RV_IN[row['attempt']] = row['body'] if isinstance(row['body'], dict) else json.loads(row['body'])
    body = _RV_IN[attempt]
    return json.loads([m for m in body['input'] if m.get('role') == 'user'][-1]['content'])


P1_TEXT = '¿Cuántos casos de Cobalto se crearon hoy?'
CATALOG = {'cobalto': {'sql': {'configured': True}, 'monday': {'detected': False}, 'confluence': {'detected': False}}}


def p1_replies(review=None):
    replies = {'QueryPlan': [rv_output(27)], 'AnalysisChange': [rv_output(28), rv_output(29)],
               'AnalysisStateReview': [review if review is not None else rv_output(30)]}
    return replies


def p1_candidate():
    with contextlib.redirect_stdout(io.StringIO()):
        return rv_asm.merge_analysis_change(None, rv_asm.AnalysisChange.model_validate_json(rv_output(29)), P1_TEXT, CATALOG)


def typed_review(checks=(), defects=(), valid=True):
    scope = p1_candidate()['scopes'][0]['scope_id']
    return json.dumps({'criterion_checks': [{'scope_id': scope, **item} for item in checks],
                       'defects': [{'scope_id': scope, **item} for item in defects],
                       'population_composition': 'base_only', 'normalization_preserves_selection': True,
                       'population_issues': [], 'valid': valid}, ensure_ascii=False)


SATISFIED = [{'key': 'population', 'status': 'satisfied', 'reason': 'Casos de Cobalto.'},
             {'key': 'created_date', 'status': 'satisfied', 'reason': 'Creados hoy: lo pide la pregunta.'}]


class RevalP1RevisorEstadoTests(unittest.TestCase):
    def prepare(self, review=None):
        _, plan, service = prepare_replies(P1_TEXT, p1_replies(review), domain='cobalto')
        return plan.steps[0], service

    def test_the_recorded_review_still_blocks(self):
        recorded = json.loads(rv_output(30))
        self.assertFalse(recorded['valid'])
        self.assertIn('no hay error de selección', recorded['errors'][0])
        step, service = self.prepare()
        self.assertEqual(formats(service), ['AnalysisChange', 'AnalysisChange', 'AnalysisStateReview'])
        self.assertIn('Revisión del alcance SQL', step.preparation_error)
        self.assertIn('created_date', step.preparation_error)

    def test_satisfied_checks_without_defects_accept(self):
        self.assertIn('created_date', p1_candidate()['scopes'][0]['criteria'])
        step, _ = self.prepare(typed_review(SATISFIED))
        self.assertIsNone(step.preparation_error)
        self.assertIn('"created_date"', step.query)

    def test_a_defect_on_a_key_declared_satisfied_is_contradictory_and_blocks(self):
        review = typed_review(SATISFIED, [{'key': 'created_date', 'fragment': None, 'reason': 'Restringe correctamente.'}], valid=False)
        step, _ = self.prepare(review)
        self.assertIn('Revisión contradictoria del alcance', step.preparation_error)

    def test_a_real_defect_blocks_with_its_key_and_fragment(self):
        checks = [SATISFIED[0], {'key': 'created_date', 'status': 'defect', 'reason': 'Debe ser hoy, no ayer.'}]
        review = typed_review(checks, [{'key': 'created_date', 'fragment': 'se crearon hoy', 'reason': 'El criterio fija ayer.'}], valid=False)
        step, _ = self.prepare(review)
        for text in ('key=created_date', 'fragmento=«se crearon hoy»', 'El criterio fija ayer.'):
            self.assertIn(text, step.preparation_error)

    def test_a_missing_restriction_blocks(self):
        review = typed_review(SATISFIED, [{'key': None, 'fragment': 'de Cobalto', 'reason': 'Falta el proyecto.'}], valid=False)
        step, _ = self.prepare(review)
        self.assertIn('restricción ausente', step.preparation_error)

    def test_a_defect_check_without_its_defect_still_blocks(self):
        checks = [SATISFIED[0], {'key': 'created_date', 'status': 'defect', 'reason': 'Criterio incorrecto.'}]
        step, _ = self.prepare(typed_review(checks, [], valid=False))
        self.assertIn('key=created_date; Criterio incorrecto.', step.preparation_error)

    def test_invalid_without_defects_and_all_satisfied_blocks(self):
        step, _ = self.prepare(typed_review(SATISFIED, [], valid=False))
        self.assertIn('Revisión contradictoria del alcance: valid=false sin defectos', step.preparation_error)

    def test_valid_with_a_defect_still_blocks(self):
        review = typed_review([SATISFIED[0], {'key': 'created_date', 'status': 'defect', 'reason': 'x'}],
                              [{'key': 'created_date', 'fragment': None, 'reason': 'Criterio incorrecto.'}], valid=True)
        step, _ = self.prepare(review)
        self.assertIn('Criterio incorrecto.', step.preparation_error)

    def test_the_model_schema_has_checks_first_and_no_free_errors(self):
        for model in (rv_asm.AnalysisStateReview, rv_asm.SameSelectionStateReview):
            schema = model.model_json_schema()
            with self.subTest(model=model.__name__):
                self.assertEqual(list(schema['properties'])[:2], ['criterion_checks', 'defects'])
                self.assertNotIn('errors', schema['properties'])
        self.assertIn('Registra primero en criterion_checks', rv_asm.STATE_REVIEW_PROMPT)

    def test_inherited_objections_point_to_defects(self):
        review = rv_asm.SameSelectionStateReview.model_validate({
            'valid': False, 'criterion_checks': [], 'population_composition': 'base_only', 'normalization_preserves_selection': True,
            'population_issues': [], 'defects': [{'scope_id': 's', 'key': 'limite', 'fragment': None, 'reason': 'Es presentación.'}],
            'inherited_criterion_objections': [{'error_index': 0, 'scope_id': 's', 'key': 'limite', 'claim': 'presentation_not_membership'}]})
        with_errors = review.model_copy(update={'errors': rv_asm.review_defect_errors(review)})
        resolved = rv_asm.inherited_presentation_objections(with_errors, {'s': ['limite']})
        self.assertEqual([(index, item.key) for index, item in resolved], [(0, 'limite')])


class RevalP7CitaTests(unittest.TestCase):
    ATTEMPT = 81

    def payload(self):
        payload = rv_input(self.ATTEMPT)
        payload.pop('question_words', None)
        return payload

    def schema(self):
        return {'domain': 'atlas', 'tables': [{'qualified_name': 'public.invoices', 'columns': [
            {'name': name} for name in ('invoice_id', 'invoice_number', 'status', 'created_at')]}]}

    def plan(self, output):
        sent = []

        def parse(**kwargs):
            sent.append(kwargs)
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate_json(output))
        client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
        with contextlib.redirect_stdout(io.StringIO()):
            return rv_tsm.plan_requested_output(client, 'mock', self.payload(), self.schema()), sent

    def spans(self, mapping):
        """Fixture: la salida grabada de R1 con cada cita sustituida por el tramo que pide el contrato nuevo."""
        output = json.loads(rv_output(self.ATTEMPT))
        words = rv_tsm.question_words(self.payload()['current_question'])
        for field in output['fields']:
            first, last = mapping[field['columns'][0]]
            field.pop('request_quote')
            field['request_span'] = {'from_word': first, 'to_word': last}
        return json.dumps(output, ensure_ascii=False), words

    def test_the_recorded_paraphrase_is_still_rejected(self):
        output = json.loads(rv_output(self.ATTEMPT))
        self.assertEqual([f['request_quote'] for f in output['fields']], ['3 facturas', 'con su número', 'con su estado'])
        with self.assertRaisesRegex(ValueError, 'no tiene una cita literal'):
            self.plan(rv_output(self.ATTEMPT))

    def test_a_span_yields_the_exact_text_and_the_plan_passes(self):
        words = rv_tsm.question_words(self.payload()['current_question'])
        self.assertEqual([w['w'] for w in words[9:14]], ['con', 'su', 'número', 'y', 'su'])
        output, _ = self.spans({'public.invoices.invoice_id': (1, 2), 'public.invoices.invoice_number': (9, 11),
                                'public.invoices.status': (12, 14)})
        plan, sent = self.plan(output)
        self.assertEqual([(f.columns, f.request_quote) for f in plan.fields],
                         [(['public.invoices.invoice_number'], 'con su número'), (['public.invoices.status'], 'y su estado.')])
        request = json.loads(sent[0]['input'][-1]['content'])
        self.assertEqual(request['question_words'], words)
        for field in plan.fields:
            self.assertIn(field.request_quote, self.payload()['current_question'])

    def test_invalid_spans_are_still_rejected(self):
        for span in ((12, 30), (14, 12), (-1, 2)):
            output, _ = self.spans({'public.invoices.invoice_id': (1, 2), 'public.invoices.invoice_number': (9, 11),
                                    'public.invoices.status': span})
            with self.subTest(span=span), self.assertRaisesRegex(ValueError, 'no tiene una cita literal'):
                self.plan(output)

    def test_span_text_is_exactly_the_question(self):
        question = 'Muéstrame  3 facturas, «con» su número.'
        words = rv_tsm.question_words(question)
        self.assertEqual(rv_tsm.question_span_text(question, rv_tsm.QuestionSpan(from_word=1, to_word=3)), '3 facturas, «con»')
        self.assertIsNone(rv_tsm.question_span_text(question, rv_tsm.QuestionSpan(from_word=0, to_word=len(words))))

    def test_the_generation_receives_the_quote_not_the_span(self):
        output, _ = self.spans({'public.invoices.invoice_id': (1, 2), 'public.invoices.invoice_number': (9, 11),
                                'public.invoices.status': (12, 14)})
        plan, _ = self.plan(output)
        dumped = json.dumps(rv_tsm.requested_output_payload(plan), ensure_ascii=False)
        self.assertNotIn('request_span', dumped)
        self.assertIn('"request_quote": "y su estado."', dumped)

    def test_the_model_schema_asks_for_spans_not_quotes(self):
        field = rv_tsm.RequestedOutputField.model_json_schema()
        self.assertIn('request_span', field['properties'])
        self.assertNotIn('request_quote', field['properties'])


class RevalConservacionTests(unittest.TestCase):
    """Salidas reales de la batería y de la revalidación por las etapas cambiadas: el resultado no cambia."""

    def test_recorded_output_plans_keep_their_quotes(self):
        total = 0
        for round_, turn in bat_all_turns():
            for attempt, name in bat_turn_attempts(round_, turn):
                if name == 'AuthorizedOutputPlan':
                    plan = rv_tsm.RequestedOutputPlan.model_validate_json(bat_output(round_, attempt))
                    question = bat_input(round_, attempt)['current_question']
                    total += 1
                    self.assertEqual(rv_tsm.with_span_quotes(plan, question), plan)
        self.assertGreater(total, 30)

    def test_recorded_state_reviews_produce_the_same_errors(self):
        total = 0
        for round_, turn in bat_all_turns():
            for attempt, name in bat_turn_attempts(round_, turn):
                if name == 'AnalysisStateReview':
                    review = rv_asm.AnalysisStateReview.model_validate_json(bat_output(round_, attempt))
                    total += 1
                    self.assertEqual(rv_asm.review_defect_errors(review), [])
                    self.assertEqual(rv_asm.review_contradictions(review), [])
                    self.assertEqual(review.errors, json.loads(bat_output(round_, attempt))['errors'])
        self.assertGreater(total, 40)

    def test_the_recorded_p1_and_p7_of_the_revalidation_still_fail_as_recorded(self):
        step, _ = RevalP1RevisorEstadoTests().prepare()
        self.assertIsNotNone(step.preparation_error)
        with self.assertRaises(ValueError):
            RevalP7CitaTests().plan(rv_output(81))


class RevalContratosRevisionTests(unittest.TestCase):
    """Revisión de los contratos de revisión con veredicto: ninguno deja al modelo un campo de errores de texto libre."""

    def test_no_review_contract_exposes_free_text_errors_to_the_model(self):
        from backend.app.services import sql_semantic_validator_service as vm
        from backend.app.services.conversation_scope_review_service import ScopeReview
        from backend.app.services.conversation_clarification_service import FreeTextClarificationReview
        for model in (rv_asm.AnalysisStateReview, rv_asm.SameSelectionStateReview, rv_asm.PopulationCompositionReview,
                      vm.SQLOperationReview, vm.SQLCriteriaReview, ScopeReview, FreeTextClarificationReview,
                      rv_tsm.DocumentaryPredicateReview):
            with self.subTest(model=model.__name__):
                self.assertNotIn('errors', model.model_json_schema().get('properties', {}))


if __name__ == '__main__':
    unittest.main(verbosity=1)
