"""Regresión acumulada: identificadores alfanuméricos en la síntesis.

Validación manual de D13, pregunta 2: el SQL fue correcto, pero la síntesis se
rechazó.
- Intento 1: value_undeclared en answer_values[1..5]:identifier.
- Intento 2: claim_not_single_value en value_claims[1,3,5,7,9] y
  value_undeclared en answer_values[0]:number.

Diagnóstico por reproducción local, con filas sintéticas de la misma forma:
solo la hipótesis de DECLARACIONES reproduce exactamente esos códigos y
posiciones.
- Intento 1: no declaró los identificadores.
- Intento 2: declaró pares (identificador, estado), donde los estados son
  palabras sin valor, y omitió el número.
Las hipótesis de extracción (identificador partido) y de comparación
(referencia equivocada) producen firmas distintas.

Cambios:
- la corrección enumera los valores de answer que exigen declaración
  (answer_values), calculados con el mismo extractor que valida;
- el extractor trata como identificadores completos los códigos con guion
  tipográfico y los que empiezan por cifras.
Antes, "2001-ABC" y "2001-FAC" se reducían al mismo número.

No hay excepciones por prefijo, por estas facturas ni por la pregunta; la
validación no se relaja.

Real: SynthesisService (evidencia, validación, corrección y fuentes).
Simulado: respuestas LLM de la síntesis.
"""
from verificar_poblacion_catalogo import *

QUESTION_IDS = 'Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.'
ROWS = [{'invoice_number': f'FAC-{n}', 'status': s} for n, s in
        [(2001, 'PROCESSED'), (2002, 'PROCESSED'), (2004, 'PENDING'), (2006, 'PROCESSED'), (2007, 'PROCESSED')]]
ANSWER = 'Estas son 5 facturas de Atlas que no están rechazadas:\n' + '\n'.join(
    f"- {row['invoice_number']}: {row['status']}" for row in ROWS)
OPERATION = [op('Muéstrame 5 facturas de Atlas que no estén rechazadas', ['step_1_sql'], True)]


def listing_steps(rows=ROWS):
    return {'step_1': {'step_id': 'step_1', 'tool': 'sql_query', 'domain': 'atlas', 'status': 'success', 'result': {
        'generated_sql': "SELECT \"invoice_number\", \"status\" FROM public.invoices WHERE (\"status\" <> 'REJECTED') LIMIT 5;",
        'columns': ['invoice_number', 'status'], 'rows': copy.deepcopy(rows), 'row_count': len(rows),
        'returned_row_count': len(rows), 'total_row_count': len(rows), 'truncated': False}}}


def id_claims(rows=ROWS):
    return [ev(row['invoice_number'], 'step_1_sql', 'invoice_number', index) for index, row in enumerate(rows)]


def status_claims(rows=ROWS):
    return [ev(row['status'], 'step_1_sql', 'status', index) for index, row in enumerate(rows)]


def logged_first():
    """Forma del intento 1 registrado: solo declara el número pedido."""
    return gen(ANSWER, ['step_1_sql'], OPERATION, claims=[asked('5')])


def logged_second():
    """Forma del intento 2 registrado: pares (identificador, estado), sin el número."""
    return gen(ANSWER, ['step_1_sql'], OPERATION,
               claims=[claim for pair in zip(id_claims(), status_claims()) for claim in pair])


def compliant():
    return gen(ANSWER, ['step_1_sql'], OPERATION, claims=[asked('5')] + id_claims())


def signature(generation, steps=None):
    steps = steps or listing_steps()
    service = SynthesisService.__new__(SynthesisService)
    with contextlib.redirect_stdout(io.StringIO()):
        _, index = service._build_evidence(steps)
    defects = []
    SynthesisService._generation_issues(QUESTION_IDS, generation, index, steps, defects)
    return [(defect['code'], defect['refs'][0]) for defect in defects]


def correction_payload(service):
    text = generation_calls(service)[1]['input'].split('CORRECCIÓN DE REFERENCIAS:\n', 1)[1]
    return json.loads(text.split('\n', 1)[0]), text


class DiagnosisTests(unittest.TestCase):
    """Qué hipótesis reproduce la firma registrada."""

    def test_declarations_reproduce_the_logged_signature(self):
        self.assertEqual(signature(logged_first()),
                         [('value_undeclared', f'answer_values[{i}]:identifier') for i in range(1, 6)])
        # Ajuste (D20, declaraciones de palabras): con la regla anterior esta
        # forma daba además claim_not_single_value en value_claims[1,3,5,7,9]
        # (la firma registrada). Los estados coinciden exactamente con su campo
        # y ya no son defectos; el número sin declarar sigue rechazándose.
        self.assertEqual(signature(logged_second()),
                         [('value_undeclared', 'answer_values[0]:number')])

    def test_extraction_and_comparison_hypotheses_produce_other_signatures(self):
        wrong_field = [ev(row['invoice_number'], 'step_1_sql', 'status', i) for i, row in enumerate(ROWS)]
        self.assertTrue(all(code == 'value_mismatch' for code, _ in
                            signature(gen(ANSWER, ['step_1_sql'], OPERATION, claims=[asked('5')] + wrong_field))))
        self.assertEqual(signature(compliant()), [])


class CorrectionPathTests(unittest.TestCase):
    """Primer intento y recorrido de corrección (síntesis simulada)."""

    def test_correction_lists_the_values_to_declare(self):
        result, service, _ = run(QUESTION_IDS, listing_steps(), logged_first(), compliant())
        payload, text = correction_payload(service)
        self.assertEqual(payload['answer_values'],
                         [{'position': 0, 'text': '5', 'kind': 'number'}]
                         + [{'position': i, 'text': row['invoice_number'], 'kind': 'identifier'}
                            for i, row in enumerate(ROWS, start=1)])
        self.assertIn('no declares nada más', text)
        self.assertTrue(result.evidence_sufficient)
        self.assertTrue(result.answer.startswith(ANSWER))
        for row in ROWS:
            self.assertIn(row['invoice_number'], result.answer)

    def test_logged_second_attempt_is_still_rejected(self):
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SynthesisEvidenceError):
            synth(logged_first(), logged_second()).synthesize(question=QUESTION_IDS, step_results=listing_steps())

    def test_first_attempt_without_identifier_claims_needs_the_correction(self):
        _, service, log = run(QUESTION_IDS, listing_steps(), logged_first(), compliant())
        self.assertEqual(len(generation_calls(service)), 2)
        self.assertEqual([c['outcome'] for c in corrections(log)], ['retry', 'corrected'])


class IdentifierExtractionTests(unittest.TestCase):
    """Los identificadores alfanuméricos son valores completos."""

    def tokens(self, text):
        return [(kind, raw) for kind, _, raw in SynthesisService._value_tokens(text)]

    def test_complete_identifiers(self):
        for text in ['FAC-2001', '**FAC-2001**', '(FAC-2001)', 'FAC-2001:', '| FAC-2001 |', 'FAC2001',
                     'fac-2001', 'FAC-2001-B', 'FAC_2001', 'FAC‑2001', 'FAC–2001',
                     '2001-FAC', '2001_FAC']:
            with self.subTest(text=ascii(text)):
                tokens = self.tokens(text)
                self.assertEqual(len(tokens), 1, tokens)
                self.assertEqual(tokens[0][0], 'identifier')

    def test_numbers_dates_and_times_are_unchanged(self):
        for text, expected in [('2026-10-28', 'date'), ('28/10/2026', 'date'), ('14:30', 'time'),
                               ('1.234,56', 'number'), ('-5', 'number'), ('5', 'number'), ('2001', 'number')]:
            with self.subTest(text=text):
                self.assertEqual([kind for kind, _ in self.tokens(text)], [expected])
        self.assertEqual(self.tokens('del 2001 al 2005'), [('number', '2001'), ('number', '2005')])

    def test_typographic_hyphen_matches_the_ascii_evidence(self):
        answer = 'La factura FAC‑2001 está procesada.'
        generation = gen(answer, ['step_1_sql'], OPERATION, claims=[ev('FAC‑2001', 'step_1_sql', 'invoice_number', 0)])
        self.assertEqual(signature(generation), [])


class RejectionsKeptTests(unittest.TestCase):
    """Se conservan los rechazos."""

    def test_invented_identifier(self):
        answer = ANSWER.replace('FAC-2007', 'FAC-9999')
        claims = [asked('5')] + id_claims()[:4] + [ev('FAC-9999', 'step_1_sql', 'invoice_number', 4)]
        self.assertIn(('value_mismatch', 'value_claims[5]'), signature(gen(answer, ['step_1_sql'], OPERATION, claims=claims)))

    def test_invented_digit_first_identifier_no_longer_matches_by_its_number(self):
        rows = [{'invoice_number': '2001-FAC', 'status': 'PROCESSED'}]
        steps = listing_steps(rows)
        answer = 'La factura 2001-ABC está procesada.'
        generation = gen(answer, ['step_1_sql'], OPERATION, claims=[ev('2001-ABC', 'step_1_sql', 'invoice_number', 0)])
        self.assertEqual(signature(generation, steps), [('value_mismatch', 'value_claims[0]')])

    def test_grouped_and_word_claims(self):
        grouped = gen(ANSWER, ['step_1_sql'], OPERATION,
                      claims=[asked('5'), ev('FAC-2001 y FAC-2002', 'step_1_sql', 'invoice_number')] + id_claims()[2:])
        self.assertIn(('claim_not_single_value', 'value_claims[1]'), signature(grouped))
        # Ajuste (D20): un estado que no coincide con su fila se rechaza; el
        # estado exacto de su campo ya no es un defecto.
        words = gen(ANSWER, ['step_1_sql'], OPERATION,
                    claims=[asked('5')] + id_claims() + [ev('PENDING', 'step_1_sql', 'status', 0)])
        self.assertIn(('claim_not_single_value', 'value_claims[6]'), signature(words))
        exact = gen(ANSWER, ['step_1_sql'], OPERATION, claims=[asked('5')] + id_claims() + status_claims()[:1])
        self.assertEqual(signature(exact), [])

    def test_unsupported_values(self):
        as_parameter = gen(ANSWER, ['step_1_sql'], OPERATION,
                           claims=[asked('5'), asked('FAC-2001')] + id_claims()[1:])
        self.assertIn(('question_parameter_absent', 'value_claims[1]'), signature(as_parameter))
        missing = gen(ANSWER, ['step_1_sql'], OPERATION, claims=id_claims())
        self.assertIn(('value_undeclared', 'answer_values[0]:number'), signature(missing))


if __name__ == '__main__':
    unittest.main(verbosity=2)
