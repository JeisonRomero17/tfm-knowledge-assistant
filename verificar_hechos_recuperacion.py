"""Regresión acumulada: hechos de recuperación redactados por el backend (opción A).

Separa tres capas: hechos de recuperación (backend, desde result_size, una sola
vez al principio), contenido de negocio (cuerpo del modelo, que no puede
afirmar recuperación ni suficiencia) y suficiencia (frases fijas solo para
causas verificadas). Un revisor LLM localiza afirmaciones de recuperación; su
cita literal solo acredita procedencia y la detección depende del LLM.

Simulado: respuestas del LLM (síntesis y revisor) y cursor de PostgreSQL.
"""
from verificar_diagnostico_sintesis import *
import httpx
from openai import APIError
from backend.app.models.synthesis_models import RetrievalAssertion, RetrievalAssertionReview
from backend.app.services.execution_scope_service import VERIFIED_CAUSE_NOTES, sufficiency_notes

LIST_ALL_Q = 'Lista todos los registros.'
# Cuerpo real de la ronda 2, caso 3 (trace 5e9b551c5fac).
REAL_BODY = ('No puedo listar todos los registros porque la evidencia recuperada está truncada: se '
             'obtuvieron 100 filas con identificadores del 1 al 100, pero no se confirma el total completo '
             'ni si existen más registros.')
REAL_ASSERTIONS = [
    {'quote': 'No puedo listar todos los registros', 'kind': 'retrieval_insufficiency'},
    {'quote': 'la evidencia recuperada está truncada', 'kind': 'partial'},
    {'quote': 'se obtuvieron 100 filas', 'kind': 'retrieved_count'},
    {'quote': 'no se confirma el total completo ni si existen más registros', 'kind': 'more_unknown'},
]
CLEAN_BODY = 'Registros recuperados: identificadores del 1 al 100.'
ID_CLAIMS = [ev('1', 'list_sql', 'record_id'), ev('100', 'list_sql', 'record_id')]


def review(*items):
    return RetrievalAssertionReview(assertions=[RetrievalAssertion(**item) for item in items])


def listing_steps():
    return {'list': step('list', 'sql_query', truncated_listing(), domain='demo')}


def listing_gen(body, claims=ID_CLAIMS, sufficient=False):
    return gen(body, ['list_sql'], [op(LIST_ALL_Q, ['list_sql'], True, resolved=False)],
               sufficient=sufficient, claims=claims)


def run_review(steps, generations, reviews, question=LIST_ALL_Q):
    service = synth(*generations, reviews=reviews)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        try:
            result = service.synthesize(question=question, step_results=steps)
        except SynthesisEvidenceError as exc:
            result = exc
    calls = service.client.responses.parse.call_args_list
    reviewer_calls = [c for c in calls if c.kwargs['text_format'] is RetrievalAssertionReview]
    return result, output.getvalue(), reviewer_calls, generation_calls(service)


def review_logs(log):
    return [json.loads(line.split(' ', 3)[3]) for line in log.splitlines()
            if line.startswith('[SYNTHESIS RETRIEVAL REVIEW]')]


class RetrievalFactsTests(unittest.TestCase):
    # 1. Hechos por estado.
    def test_facts_by_state_are_backend_texts(self):
        cases = {
            'truncado, total desconocido': ({'s': step('s', 'sql_query', truncated_listing())},
                                             'la herramienta recuperó solo las primeras 100 filas del resultado; el total no se calculó.'),
            'truncado, total conocido': ({'s': step('s', 'monday_search', monday_text_result(total=12, top_k=5))},
                                         'la herramienta recuperó 5 de 12 elementos.'),
            'indeterminado': ({'s': step('s', 'monday_search', {'items': monday_items(3)})},
                              'la herramienta recuperó 3 elementos; no se pudo confirmar que el resultado esté completo.'),
            'incoherente': ({'s': step('s', 'monday_search', {'items': monday_items(5), 'count': 3})},
                            'sus datos de tamaño son incoherentes'),
        }
        for name, (steps, expected) in cases.items():
            with self.subTest(name=name):
                answer = append_scope('Cuerpo.', steps)
                self.assertTrue(answer.startswith('**Resultados limitados o no confirmados**'))
                self.assertIn(expected, answer)
        self.assertEqual(append_scope('Cuerpo.', {'s': step('s', 'sql_query', count_result(4))}), 'Cuerpo.')

    def test_compound_lists_only_the_partial_query(self):
        steps = {'list': step('list', 'sql_query', truncated_listing()), 'count': step('count', 'sql_query', count_result(101))}
        answer = append_scope('Cuerpo.', steps)
        block = answer.split('\n\nCuerpo.', 1)[0]
        self.assertEqual(block.count('\n- '), 1)

    # 2. Ubicación y orden.
    def test_facts_once_at_top_then_body_sufficiency_and_criteria(self):
        steps = {'s': step('s', 'monday_search', {'items': monday_items(3), 'applied_criteria': [
            {'column': 'Estado', 'operator': 'in', 'values': ['Abierta']}]}, domain='demo')}
        answer = append_scope('Cuerpo.', steps, sufficiency_notes(['completeness_unconfirmed']))
        order = [answer.index(text) for text in ('**Resultados limitados o no confirmados**', 'Cuerpo.',
                                                 '**Respuesta incompleta**', '**Criterios aplicados**')]
        self.assertEqual(order, sorted(order))
        self.assertEqual(answer.count('Resultados limitados'), 1)


class RetrievalReviewTests(unittest.TestCase):
    # 4. Contradicción del log real.
    def test_real_contradiction_is_detected_and_corrected(self):
        result, log, reviewer_calls, generations = run_review(
            listing_steps(), [listing_gen(REAL_BODY), listing_gen(CLEAN_BODY)],
            [review(*REAL_ASSERTIONS), review()])
        self.assertNotIsInstance(result, Exception, log)
        self.assertEqual((len(reviewer_calls), len(generations)), (2, 2))
        self.assertIn('retrieval_assertions', generations[1]['input'])
        self.assertIn('no se confirma el total completo', generations[1]['input'])
        body = result.answer.split('\n\n')[2]
        self.assertEqual(body, CLEAN_BODY)
        self.assertTrue(result.answer.startswith('**Resultados limitados o no confirmados**'))
        self.assertNotIn('no se confirma', result.answer)

    def test_persistent_contradiction_is_withheld_within_budget(self):
        # Contrato de salida parcial: si solo persisten afirmaciones de
        # recuperación, el cuerpo no se publica y se responde con hechos del backend.
        result, log, reviewer_calls, generations = run_review(
            listing_steps(), [listing_gen(REAL_BODY), listing_gen(REAL_BODY)],
            [review(*REAL_ASSERTIONS), review(*REAL_ASSERTIONS)])
        self.assertTrue(result.partial_synthesis)
        self.assertFalse(result.evidence_sufficient)
        self.assertNotIn('no se confirma', result.answer)
        self.assertEqual((len(reviewer_calls), len(generations)), (2, 2))
        self.assertEqual(corrections(log)[-1]['outcome'], 'partial_synthesis')

    # 6. Opción A: una afirmación coherente también se corrige.
    def test_consistent_retrieval_assertion_is_still_corrected(self):
        consistent = 'La lista es parcial: identificadores del 1 al 100.'
        _, _, reviewer_calls, generations = run_review(
            listing_steps(), [listing_gen(consistent), listing_gen(CLEAN_BODY)],
            [review({'quote': 'La lista es parcial', 'kind': 'partial'}), review()])
        self.assertEqual((len(reviewer_calls), len(generations)), (2, 2))

    # 5. Fallos del revisor: el cuerpo no se publica como validado.
    def test_reviewer_failures_do_not_publish_the_body(self):
        failures = {
            'cita no literal': review({'quote': 'texto que no aparece', 'kind': 'partial'}),
            'cita vacía': review({'quote': '   ', 'kind': 'partial'}),
            'estructura inválida': SimpleNamespace(assertions='no es una lista'),
            'excepción': RuntimeError('fallo simulado'),
        }
        for name, failure in failures.items():
            with self.subTest(name=name):
                result, log, reviewer_calls, generations = run_review(
                    listing_steps(), [listing_gen(CLEAN_BODY)], [failure])
                self.assertIsInstance(result, SynthesisEvidenceError)
                self.assertEqual((len(reviewer_calls), len(generations)), (1, 1))
                self.assertEqual(review_logs(log)[-1]['outcome'], 'failed')

    def test_provider_error_is_not_masked(self):
        error = APIError('fallo del proveedor', httpx.Request('POST', 'https://example.invalid'), body=None)
        service = synth(listing_gen(CLEAN_BODY), reviews=[error])
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(APIError):
            service.synthesize(question=LIST_ALL_Q, step_results=listing_steps())

    def test_reviewer_not_invoked_for_complete_or_rag_only(self):
        complete = {'count': step('count', 'sql_query', count_result(4))}
        _, _, reviewer_calls, _ = run_review(complete, [gen('Hay 4.', ['count_sql'],
            [op('¿Cuántos hay?', ['count_sql'], False)], claims=[ev('4', 'count_sql', 'count')])], [],
            question='¿Cuántos hay?')
        self.assertEqual(reviewer_calls, [])
        rag = {'doc': {'tool': 'rag_search', 'status': 'success', 'domain': 'demo',
                       'result': [{'text': 'Regla documentada.', 'chunk_id': 'c1'}]}}
        _, _, reviewer_calls, _ = run_review(rag, [gen('Regla documentada.', ['doc_rag_1'],
            [op('¿Qué dice la regla?', ['doc_rag_1'], False)])], [], question='¿Qué dice la regla?')
        self.assertEqual(reviewer_calls, [])

    # 7. Cantidades de negocio legítimas.
    def test_business_quantity_is_not_prohibited_by_the_backend(self):
        steps = {'list': step('list', 'sql_query', truncated_listing()), 'count': step('count', 'sql_query', count_result(101))}
        question = 'Dame algunos ejemplos de registros y dime cuántos hay en total.'
        body = 'Ejemplos: 1 y 2. Hay 101 registros.'
        result, log, reviewer_calls, generations = run_review(steps, [gen(body, ['list_sql', 'count_sql'], [
            op('Dame algunos ejemplos de registros', ['list_sql'], False),
            op('dime cuántos hay en total', ['count_sql'], False)], claims=[
            ev('1', 'list_sql', 'record_id'), ev('2', 'list_sql', 'record_id'), ev('101', 'count_sql', 'count')])],
            [review()], question=question)
        self.assertNotIsInstance(result, Exception, log)
        self.assertTrue(result.evidence_sufficient)
        self.assertIn('Hay 101 registros.', result.answer)
        self.assertEqual(len(generations), 1)
        reviewer_prompt = reviewer_calls[0].kwargs['instructions']
        self.assertIn('cantidades de negocio presentes en los datos', reviewer_prompt)


class SeparationAndSufficiencyTests(unittest.TestCase):
    # 3. Separación: el cuerpo no altera hechos ni suficiencia.
    def test_body_does_not_change_facts_or_sufficiency(self):
        results = []
        for body in (CLEAN_BODY, 'Identificadores recuperados del 1 al 100.'):
            result, log, _, _ = run_review(listing_steps(), [listing_gen(body)], [review()])
            self.assertNotIsInstance(result, Exception, log)
            results.append(result)
        facts = [r.answer.split('\n\n')[:2] for r in results]
        self.assertEqual(facts[0], facts[1])
        self.assertEqual([(r.evidence_sufficient, r.insufficiency_causes) for r in results],
                         [(False, ['unresolved_operation', 'retrieval_limit'])] * 2)

    # 8. Frases fijas solo para causas verificadas.
    def test_sentences_only_for_verified_causes(self):
        self.assertEqual(sufficiency_notes(['retrieval_limit']), [VERIFIED_CAUSE_NOTES['retrieval_limit']])
        self.assertEqual(sufficiency_notes(['model_judgment']), [])
        self.assertEqual(sufficiency_notes(['unresolved_operation']), [])
        self.assertEqual(sufficiency_notes(['failed_step']), [])
        self.assertEqual(len(sufficiency_notes(['completeness_unconfirmed', 'unanswerable_part', 'unlinked_result'])), 3)

    def test_unknown_cause_keeps_flag_without_inventing_a_reason(self):
        steps = {'count': step('count', 'sql_query', count_result(4))}
        result, log, _, _ = run_review(steps, [gen('Hay 4.', ['count_sql'], [op('¿Cuántos hay?', ['count_sql'], False)],
                                                   sufficient=False, claims=[ev('4', 'count_sql', 'count')])],
                                       [], question='¿Cuántos hay?')
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.insufficiency_causes, ['model_judgment'])
        self.assertNotIn('**Respuesta incompleta**', result.answer)

    def test_verified_cause_sentence_is_rendered(self):
        result, log, _, _ = run_review(listing_steps(), [listing_gen(CLEAN_BODY)], [review()])
        self.assertIn('**Respuesta incompleta**', result.answer)
        self.assertIn(VERIFIED_CAUSE_NOTES['retrieval_limit'], result.answer)

    # 9. Diagnóstico sin texto citado.
    def test_diagnostics_carry_kinds_not_quotes(self):
        _, log, _, _ = run_review(listing_steps(), [listing_gen(REAL_BODY), listing_gen(CLEAN_BODY)],
                                  [review(*REAL_ASSERTIONS), review()])
        first = corrections(log)[0]
        self.assertIn({'code': 'retrieval_assertion_in_body', 'refs': ['retrieval_assertions[3]:more_unknown']},
                      first['defects'])
        self.assertEqual([entry['kinds'] for entry in review_logs(log)],
                         [['retrieval_insufficiency', 'partial', 'retrieved_count', 'more_unknown'], []])
        for line in log.splitlines():
            if line.startswith(('[SYNTHESIS CORRECTION]', '[SYNTHESIS RETRIEVAL REVIEW]')):
                for leaked in ('no se confirma', 'truncada', 'No puedo listar', '100 filas'):
                    self.assertNotIn(leaked, line)

    # 10. Reglas generales y sin sustitución de texto.
    def test_rules_are_general_and_body_is_never_rewritten(self):
        prompt = SynthesisService.RETRIEVAL_REVIEW_PROMPT
        block = SYNTHESIS_SYSTEM_PROMPT.split('TAMAÑO DE LOS RESULTADOS:', 1)[1].split('IDIOMA', 1)[0]
        for text in (prompt, block):
            for specific in ('Boreal', 'Atlas', 'factura', 'intento', '101', '100'):
                self.assertNotIn(specific, text)
        result, _, _, _ = run_review(listing_steps(), [listing_gen(CLEAN_BODY)], [review()])
        self.assertIn('\n\n' + CLEAN_BODY + '\n\n', result.answer)


if __name__ == '__main__':
    unittest.main(verbosity=2)
