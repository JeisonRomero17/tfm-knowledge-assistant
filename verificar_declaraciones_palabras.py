"""Regresión acumulada: palabras declaradas en value_claims (D20).

Ejecución diagnóstica real (SYNTHESIS_CLAIMS_DEBUG_DIR), pregunta 2 de D13:
- Intento 1: el cuerpo tenía "5" y cinco identificadores, todos declarados y
  coincidentes con la evidencia ("5" con result_summary.total_count). Además
  declaró cada estado (PROCESSED/PENDING) como evidence_value del campo status
  de su fila: claim_not_single_value en value_claims[2,4,6,8,10], con cero
  valores reconocidos (no varios).
- Corrección: "<estado>: text debe contener un único valor" y, a la vez,
  values_found=0 → "retíralo de value_claims".
- Intento 2: retiró la frase con el "5", conservó los estados:
  claim_not_single_value en value_claims[1,3,5,7,9].

Inconsistencia demostrada: el contrato describía evidence_value como "valor de
un campo de una evidencia citada" (un estado lo es), el mensaje pedía que el
text contuviera un valor y la granularidad pedía retirarlo; la validación
rechazaba una respuesta cuyos valores estaban todos declarados y respaldados.

Corrección:
- una declaración sin valores reconocidos no respalda ningún valor; solo se
  admite como evidence_value cuyo campo citado contiene exactamente ese texto
  (celda o campo igual; fragmento documental literal);
- cualquier otra (otro texto, otra fila, otro campo, evidencia no citada,
  question_parameter, derivation o texto vacío) se sigue rechazando, con un
  mensaje que pide retirarla;
- la granularidad de la corrección solo enumera las declaraciones rechazadas;
- contrato y prompt dicen lo mismo.
Sin excepciones por pregunta, proyecto o prefijo, sin reintentos nuevos.

Real: SynthesisService (evidencia, validación, corrección y fuentes).
Simulado: respuestas LLM de la síntesis.
"""
from verificar_diagnostico_declaraciones import *
from backend.app.models.synthesis_models import ValueClaim

BODY_1 = 'Estas son 5 facturas de Atlas que no están rechazadas:\n' + '\n'.join(
    f"- {row['invoice_number']} — {row['status']}" for row in ROWS)
BODY_2 = BODY_1.split('\n', 1)[1]


def pairs():
    return [claim for pair in zip(id_claims(), status_claims()) for claim in pair]


def observed_first():
    """Estructura observada del intento 1 (identificadores sintéticos)."""
    return gen(BODY_1, ['step_1_sql'], OPERATION,
               claims=[ev('5', 'step_1_sql', 'result_summary.total_count')] + pairs())


def observed_second():
    """Estructura observada del intento 2: sin la frase del "5"."""
    return gen(BODY_2, ['step_1_sql'], OPERATION, claims=pairs())


def with_claims(*claims, body=BODY_1):
    return gen(body, ['step_1_sql'], OPERATION,
               claims=[ev('5', 'step_1_sql', 'result_summary.total_count')] + id_claims() + list(claims))


def issues(generation, steps=None):
    steps = steps or listing_steps()
    service = SynthesisService.__new__(SynthesisService)
    with contextlib.redirect_stdout(io.StringIO()):
        _, index = service._build_evidence(steps)
    defects = []
    found = SynthesisService._generation_issues(QUESTION_IDS, generation, index, steps, defects)
    return [(d['code'], d['refs'][0]) for d in defects], found['value_claim_issues']


class ObservedRunTests(unittest.TestCase):
    """La estructura observada en real, con la regla corregida."""

    def test_observed_attempts_have_no_defects(self):
        self.assertEqual(issues(observed_first())[0], [])
        self.assertEqual(issues(observed_second())[0], [])

    def test_observed_first_attempt_is_accepted_without_correction(self):
        result, service, log = run(QUESTION_IDS, listing_steps(), observed_first())
        self.assertEqual(len(generation_calls(service)), 1)
        self.assertEqual(corrections(log), [])
        self.assertTrue(result.evidence_sufficient)
        self.assertTrue(result.answer.startswith(BODY_1))
        for row in ROWS:
            self.assertIn(row['invoice_number'], result.answer)

    def test_status_words_are_not_values(self):
        for row in ROWS:
            self.assertEqual(SynthesisService._value_tokens(row['status']), [])


class NonValueRejectionsTests(unittest.TestCase):
    """Una palabra sin respaldo exacto sigue invalidando la respuesta."""

    def test_unsupported_words(self):
        cases = {
            'otra fila': ev('PENDING', 'step_1_sql', 'status', 0),
            'otro campo': ev('PROCESSED', 'step_1_sql', 'invoice_number', 0),
            'mayúsculas distintas': ev('processed', 'step_1_sql', 'status', 0),
            'traducción': ev('Procesada', 'step_1_sql', 'status', 0),
            'evidencia inexistente': ev('PROCESSED', 'step_9_sql', 'status', 0),
            'fila inexistente': ev('PROCESSED', 'step_1_sql', 'status', 9),
            'sin referencia': ValueClaim(text='PROCESSED', source='evidence_value'),
            'parámetro de la pregunta': asked('rechazadas'),
            'derivación': ValueClaim(text='PROCESSED', source='derivation', derivation={
                'operation': 'sum', 'operands': [{'evidence_id': 'step_1_sql', 'field': 'status', 'row': 0}]}),
            'texto vacío': ev('', 'step_1_sql', 'status', 0),
            'resumen del resultado': ev('PROCESSED', 'step_1_sql', 'result_summary.measures'),
        }
        for name, claim in cases.items():
            with self.subTest(name=name):
                defects, messages = issues(with_claims(claim))
                self.assertEqual(defects, [('claim_not_single_value', 'value_claims[6]')])
                self.assertEqual(len(messages), 1)
                self.assertIn('no es un valor ni coincide exactamente con el campo citado', messages[0])
                self.assertIn('retíralo de value_claims', messages[0])

    def test_uncited_evidence_is_not_support(self):
        generation = gen(BODY_1, [], [op('Muéstrame 5 facturas', [], True)],
                         claims=[ev('PROCESSED', 'step_1_sql', 'status', 0)])
        self.assertIn(('claim_not_single_value', 'value_claims[0]'), issues(generation)[0])

    def test_words_never_cover_values(self):
        generation = gen(BODY_1, ['step_1_sql'], OPERATION, claims=status_claims())
        self.assertEqual(issues(generation)[0],
                         [('value_undeclared', 'answer_values[0]:number')]
                         + [('value_undeclared', f'answer_values[{i}]:identifier') for i in range(1, 6)])

    def test_value_rejections_are_unchanged(self):
        invented = gen(BODY_1.replace('FAC-2007', 'FAC-9999'), ['step_1_sql'], OPERATION,
                       claims=[asked('5')] + id_claims()[:4] + [ev('FAC-9999', 'step_1_sql', 'invoice_number', 4)]
                       + status_claims())
        self.assertEqual(issues(invented)[0], [('value_mismatch', 'value_claims[5]')])
        grouped = with_claims(ev('PROCESSED 5', 'step_1_sql', 'status', 0))
        self.assertEqual(issues(grouped)[0], [('value_mismatch', 'value_claims[6]')])
        several = with_claims(ev('FAC-2001 y FAC-2002', 'step_1_sql', 'invoice_number'))
        defects, messages = issues(several)
        self.assertEqual(defects, [('claim_not_single_value', 'value_claims[6]')])
        self.assertEqual(messages, ['FAC-2001 y FAC-2002: text debe contener un único valor'])

    def test_unsupported_word_still_fails_after_the_single_correction(self):
        bad = with_claims(ev('PENDING', 'step_1_sql', 'status', 0))
        service = synth(bad, bad)
        log = io.StringIO()
        with contextlib.redirect_stdout(log), self.assertRaises(SynthesisEvidenceError):
            service.synthesize(question=QUESTION_IDS, step_results=listing_steps())
        self.assertEqual([c['outcome'] for c in corrections(log.getvalue())], ['retry', 'rejected'])
        self.assertEqual(len(generation_calls(service)), 2)


class DocumentWordTests(unittest.TestCase):
    """En un fragmento documental, la palabra debe ser literal en su texto."""

    def steps(self):
        return {'doc': step('doc', 'rag_search', [{'text': 'Estado vigente: Aprobado por comité.',
                                                    'chunk_id': 'c1', 'page_title': 'Política'}], domain='demo')}

    def check(self, text):
        generation = gen('La política figura como Aprobado.', ['doc_rag_1'],
                         [op('Muéstrame 5 facturas', ['doc_rag_1'], False)],
                         claims=[ev(text, 'doc_rag_1', 'text')])
        return issues(generation, self.steps())[0]

    def test_literal_and_non_literal(self):
        self.assertEqual(self.check('Aprobado'), [])
        self.assertEqual(self.check('Rechazado'), [('claim_not_single_value', 'value_claims[0]')])
        self.assertEqual(self.check('aprobado'), [('claim_not_single_value', 'value_claims[0]')])


class CorrectionAndContractTests(unittest.TestCase):
    """La corrección, el contrato y el prompt dicen lo mismo que la validación."""

    def test_granularity_lists_only_rejected_claims(self):
        bad = with_claims(*status_claims(), ev('PENDING', 'step_1_sql', 'status', 0))
        _, service, _ = run(QUESTION_IDS, listing_steps(), bad, observed_first())
        payload, text = correction_payload(service)
        self.assertEqual(payload['value_claim_granularity'],
                         [{'claim': 'value_claims[11]', 'text': 'PENDING', 'values_found': 0}])
        self.assertEqual(len(payload['value_claim_issues']), 1)
        self.assertNotIn('debe contener un único valor', payload['value_claim_issues'][0])
        self.assertIn('values_found=0 indica que ese text no es un valor: retíralo', text)

    def test_contract_and_prompt_state_the_rule(self):
        fields = ValueClaim.model_fields
        self.assertIn('texto exacto del campo citado', fields['text'].description)
        self.assertNotIn('valor de un campo', fields['source'].description)
        self.assertIn('una palabra igual al campo', fields['source'].description)
        self.assertRegex(SYNTHESIS_SYSTEM_PROMPT,
                         r'(?s)Una palabra declarada no respalda ningún valor.*exactamente ese\s+texto'
                         r'.*question_parameter o derivation\s+invalida la respuesta')


if __name__ == '__main__':
    unittest.main(verbosity=2)
