"""Regresión acumulada: contrato coherente de límites de recuperación y falta de información.

- Límites de recuperación de Monday/SQL (parcial, más filas, totales, filas
  recuperadas y su efecto en la operación): los redacta solo el backend; el
  revisor los busca en el cuerpo.
- Falta de información en la evidencia (dato, documento o regla ausente, parte
  no respondible, fuente que falló): el modelo la explica; el revisor no la
  extrae y la corrección exige conservarla.

Contenido sintético; simulado: respuestas del LLM y cursor.
"""
import re
from verificar_hechos_recuperacion import *

RULE_Q = 'Lista todos los registros y dime qué umbral documentado se aplica.'
MISSING_DOC = 'La documentación recuperada no define el umbral solicitado.'
LISTING_BODY = 'Registros: identificadores del 1 al 100.'
RETRIEVAL_PHRASE = 'No puedo listar todos porque el resultado está truncado.'


def rag_step(text='Política general de registros sin umbrales.'):
    return step('doc', 'rag_search', [{'text': text, 'chunk_id': 'c1', 'page_title': 'Política'}], domain='demo')


def mixed_steps():
    return {'list': step('list', 'sql_query', truncated_listing(), domain='demo'), 'doc': rag_step()}


def mixed_gen(body, claims=ID_CLAIMS):
    return gen(body, ['list_sql', 'doc_rag_1'], [
        op('Lista todos los registros', ['list_sql'], True, resolved=False),
        op('dime qué umbral documentado se aplica', ['doc_rag_1'], False, resolved=False)],
        sufficient=False, claims=claims)


class AssembledContractTests(unittest.TestCase):
    def test_no_instruction_forces_declaring_what_the_reviewer_forbids(self):
        prompt = SYNTHESIS_SYSTEM_PROMPT
        for removed in ('indícalo claramente', 'Los hechos de recuperación y la suficiencia los redacta'):
            self.assertNotIn(removed, prompt)
        # Toda instrucción de explicar o aclarar se refiere a falta de información.
        for line in prompt.splitlines():
            if re.search(r'\b(explica|aclara|indica|informa)\b', line, re.I):
                self.assertNotRegex(line, r'parcial|truncad|más registros|más elementos|filas recuperadas')
        # La explicación útil de la falta de información se conserva.
        for kept in ('explica brevemente en\n  answer qué información falta',
                     'explica qué dato no está en la evidencia',
                     'si falta un dato, un documento o una regla, explícalo tú brevemente',
                     'indica qué dato no está definido en la evidencia recuperada'):
            self.assertIn(kept, prompt)
        self.assertIn('Los límites de recuperación de Monday o\n  PostgreSQL no son falta de información', prompt)

    def test_reviewer_and_schema_target_only_retrieval_limits(self):
        reviewer = SynthesisService.RETRIEVAL_REVIEW_PROMPT
        self.assertIn('LÍMITES DE RECUPERACIÓN', reviewer)
        self.assertIn('explicaciones de que falta información en la evidencia', reviewer)
        self.assertIn('avisos de que una fuente no pudo consultarse', reviewer)
        kinds = RetrievalAssertion.model_fields['kind'].annotation.__args__
        self.assertIn('retrieval_insufficiency', kinds)
        self.assertNotIn('sufficiency', kinds)
        with self.assertRaises(Exception):
            RetrievalAssertion(quote='x', kind='sufficiency')

    def test_rules_have_no_business_examples(self):
        for text in (SynthesisService.RETRIEVAL_REVIEW_PROMPT, SYNTHESIS_SYSTEM_PROMPT):
            for specific in ('Boreal', 'Atlas', 'Cobalto', 'factura', 'umbral solicitado'):
                self.assertNotIn(specific, text)


class ThreeSituationsTests(unittest.TestCase):
    # 1. Resultado incompleto de una herramienta.
    def test_incomplete_tool_result_is_written_by_backend_only(self):
        body = RETRIEVAL_PHRASE + ' ' + LISTING_BODY
        result, log, reviewer_calls, generations = run_review(
            listing_steps(), [listing_gen(body), listing_gen(LISTING_BODY)],
            [review({'quote': 'No puedo listar todos porque el resultado está truncado',
                     'kind': 'retrieval_insufficiency'}), review()])
        self.assertNotIsInstance(result, Exception, log)
        self.assertEqual((len(reviewer_calls), len(generations)), (2, 2))
        sections = result.answer.split('\n\n')
        self.assertEqual(sections[0], '**Resultados limitados o no confirmados**')
        self.assertEqual(sections[2], LISTING_BODY)
        self.assertIn(VERIFIED_CAUSE_NOTES['retrieval_limit'], result.answer)
        self.assertNotIn('truncado', result.answer.split('**Respuesta incompleta**')[0].split(sections[1])[1])

    # 2. Falta de información documental.
    def test_missing_documentary_information_is_explained_by_the_model(self):
        for name, result_value in (('fragmento sin el dato', [{'text': 'Política general sin umbrales.', 'chunk_id': 'c1'}]),
                                   ('sin fragmentos', [])):
            with self.subTest(name=name):
                steps = {'doc': step('doc', 'rag_search', result_value, domain='demo')}
                evidence_id = 'doc_rag_1' if result_value else 'doc_rag_empty'
                result, log, reviewer_calls, _ = run_review(steps, [gen(
                    MISSING_DOC, [evidence_id], [op('¿Qué umbral se aplica?', [evidence_id], False, resolved=False)],
                    sufficient=False)], [], question='¿Qué umbral se aplica?')
                self.assertNotIsInstance(result, Exception, log)
                self.assertEqual(reviewer_calls, [])
                self.assertEqual(result.answer, MISSING_DOC)
                self.assertFalse(result.evidence_sufficient)
                self.assertNotIn('**Respuesta incompleta**', result.answer)

    # 3. Petición mixta: límites del backend y explicación del modelo.
    def test_mixed_request_keeps_both_layers_separate(self):
        body = LISTING_BODY + ' ' + MISSING_DOC
        result, log, reviewer_calls, generations = run_review(mixed_steps(), [mixed_gen(body)], [review()], question=RULE_Q)
        self.assertNotIsInstance(result, Exception, log)
        self.assertEqual((len(reviewer_calls), len(generations)), (1, 1))
        sections = result.answer.split('\n\n')
        self.assertEqual(sections[0], '**Resultados limitados o no confirmados**')
        self.assertEqual(sections[2], body)
        self.assertIn(VERIFIED_CAUSE_NOTES['retrieval_limit'], result.answer)
        self.assertIn('retrieval_limit', result.insufficiency_causes)

    def test_mixed_correction_must_keep_the_missing_information_explanation(self):
        # El revisor marca (por error o con razón) una frase de límites; la
        # corrección retira solo esa frase y conserva la explicación de lo que falta.
        first = RETRIEVAL_PHRASE + ' ' + LISTING_BODY + ' ' + MISSING_DOC
        second = LISTING_BODY + ' ' + MISSING_DOC
        result, log, reviewer_calls, generations = run_review(
            mixed_steps(), [mixed_gen(first), mixed_gen(second)],
            [review({'quote': 'el resultado está truncado', 'kind': 'partial'}), review()], question=RULE_Q)
        self.assertNotIsInstance(result, Exception, log)
        correction = generations[1]['input']
        self.assertIn('Retira solo esas afirmaciones', correction)
        self.assertIn('la explicación de qué falta', correction)
        self.assertIn(MISSING_DOC, result.answer)
        self.assertNotIn(RETRIEVAL_PHRASE, result.answer)


class BusinessQuantityAndCorrectionTests(unittest.TestCase):
    def test_business_count_survives_in_mixed_request(self):
        steps = mixed_steps()
        steps['count'] = step('count', 'sql_query', count_result(101), domain='demo')
        body = 'Hay 101 registros. ' + MISSING_DOC
        question = 'Dime cuántos registros hay, lista algunos y qué umbral documentado se aplica.'
        result, log, _, generations = run_review(steps, [gen(body, ['count_sql', 'list_sql', 'doc_rag_1'], [
            op('Dime cuántos registros hay', ['count_sql'], False),
            op('lista algunos', ['list_sql'], False),
            op('qué umbral documentado se aplica', ['doc_rag_1'], False, resolved=False)],
            sufficient=False, claims=[ev('101', 'count_sql', 'count')])], [review()], question=question)
        self.assertNotIsInstance(result, Exception, log)
        self.assertEqual(len(generations), 1)
        self.assertIn('Hay 101 registros.', result.answer)

    def test_correction_budget_and_rejection(self):
        persistent = RETRIEVAL_PHRASE + ' ' + MISSING_DOC
        flagged = review({'quote': 'No puedo listar todos porque el resultado está truncado',
                          'kind': 'retrieval_insufficiency'})
        result, log, reviewer_calls, generations = run_review(
            mixed_steps(), [mixed_gen(persistent), mixed_gen(persistent)], [flagged, flagged], question=RULE_Q)
        # Solo persisten afirmaciones de recuperación: salida parcial del backend.
        self.assertTrue(result.partial_synthesis)
        self.assertNotIn(MISSING_DOC, result.answer)
        self.assertNotIn(RETRIEVAL_PHRASE, result.answer)
        self.assertEqual((len(reviewer_calls), len(generations)), (2, 2))
        self.assertEqual([c['outcome'] for c in corrections(log)], ['retry', 'partial_synthesis'])
        self.assertIn({'code': 'retrieval_assertion_in_body',
                       'refs': ['retrieval_assertions[0]:retrieval_insufficiency']}, corrections(log)[0]['defects'])

    def test_logs_keep_no_body_or_business_content(self):
        _, log, _, _ = run_review(mixed_steps(), [mixed_gen(RETRIEVAL_PHRASE + ' ' + MISSING_DOC),
                                                  mixed_gen(LISTING_BODY + ' ' + MISSING_DOC)],
                                  [review({'quote': 'el resultado está truncado', 'kind': 'partial'}), review()],
                                  question=RULE_Q)
        body_content = ('truncado', 'Registros:', 'identificadores del', 'no define el umbral')
        for line in log.splitlines():
            if line.startswith(('[SYNTHESIS CORRECTION]', '[SYNTHESIS RETRIEVAL REVIEW]')):
                for leaked in body_content + ('umbral',):
                    self.assertNotIn(leaked, line)
            # [SYNTHESIS SUFFICIENCY] registra request_quote, un fragmento de la
            # pregunta del usuario (ya registrada por [API]); nunca el cuerpo.
            if line.startswith('[SYNTHESIS SUFFICIENCY]'):
                for leaked in body_content:
                    self.assertNotIn(leaked, line)


if __name__ == '__main__':
    unittest.main(verbosity=2)
