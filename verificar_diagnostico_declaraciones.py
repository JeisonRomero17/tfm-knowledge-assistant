"""Regresión acumulada: diagnóstico de las declaraciones de valores (D20).

Repetición real de la pregunta 2 tras la revisión 3 de D13: la selección SQL
fue correcta, pero la síntesis se rechazó otra vez.
- Intento 1: value_undeclared en answer_values[1..5]:identifier.
- Intento 2: solo value_undeclared en answer_values[0]:number.

Los registros solo contienen códigos y posiciones. Las posiciones del intento 2
se calculan sobre SU cuerpo, que el modelo regenera sin ver el anterior, así
que la firma no dice qué número quedó sin declarar. Varias causas producen la
misma firma; este archivo lo demuestra y prueba el diagnóstico optativo
(SYNTHESIS_CLAIMS_DEBUG_DIR) que permite observarlas en una ejecución real.

No cambia la validación: ningún caso se acepta aquí que antes se rechazara.

Real: SynthesisService (evidencia, validación, corrección y diagnóstico).
Simulado: respuestas LLM de la síntesis.
"""
from verificar_exclusion_poblacion import *
import os
import tempfile
from unittest import mock

from backend.app.services.synthesis_service import SYNTHESIS_SYSTEM_PROMPT

CLAIMS_DEBUG = 'SYNTHESIS_CLAIMS_DEBUG_DIR'
OBSERVED_SECOND = [('value_undeclared', 'answer_values[0]:number')]


def ids_only():
    """Hipótesis A: mismo cuerpo; declara los identificadores y omite el "5"."""
    return gen(ANSWER, ['step_1_sql'], OPERATION, claims=id_claims())


NEW_NUMBER_ANSWER = ('Atlas tiene 4 facturas procesadas entre estas 5 facturas no rechazadas:\n'
                     + '\n'.join(f"- {row['invoice_number']}: {row['status']}" for row in ROWS))


def new_number():
    """Hipótesis B: el cuerpo corregido introduce un número nuevo ("4") antes
    del "5"; declara el "5" y los identificadores, pero no el nuevo."""
    return gen(NEW_NUMBER_ANSWER, ['step_1_sql'], OPERATION, claims=[asked('5')] + id_claims())


def run_debug(directory, *generations):
    """Síntesis simulada con el diagnóstico activo; devuelve (resultado o
    excepción, registros, log)."""
    service = synth(*generations)
    output = io.StringIO()
    outcome = None
    with mock.patch.dict(os.environ, {CLAIMS_DEBUG: directory}), contextlib.redirect_stdout(output):
        try:
            outcome = service.synthesize(question=QUESTION_IDS, step_results=listing_steps())
        except SynthesisEvidenceError as exc:
            outcome = exc
    path = os.path.join(directory, 'synthesis_claims_debug.jsonl')
    records = []
    if os.path.exists(path):
        with open(path, encoding='utf-8') as handle:
            records = [json.loads(line) for line in handle]
    return outcome, records, output.getvalue()


class SignatureAmbiguityTests(unittest.TestCase):
    """La firma registrada del intento 2 no identifica la causa."""

    def test_both_hypotheses_reproduce_the_observed_signature(self):
        self.assertEqual(signature(ids_only()), OBSERVED_SECOND)
        self.assertEqual(signature(new_number()), OBSERVED_SECOND)

    def test_first_attempt_signature_is_still_reproduced(self):
        self.assertEqual(signature(logged_first()),
                         [('value_undeclared', f'answer_values[{i}]:identifier') for i in range(1, 6)])

    def test_unstripped_numbering_produces_another_signature(self):
        """Una numeración que el extractor no retira daría varios números.

        El marcador "5." queda cubierto por la declaración del "5" de la
        pregunta: el emparejamiento es por valor, no por posición.
        """
        answer = 'Estas son 5 facturas:\n' + '\n'.join(
            f"**{i}.** {row['invoice_number']}: {row['status']}" for i, row in enumerate(ROWS, start=1))
        found = signature(gen(answer, ['step_1_sql'], OPERATION, claims=[asked('5')] + id_claims()))
        self.assertEqual(found, [('value_undeclared', f'answer_values[{p}]:number') for p in (1, 3, 5, 7)])
        self.assertNotEqual(found, OBSERVED_SECOND)


class CorrectionInputTests(unittest.TestCase):
    """Qué recibe el modelo en la corrección (caracterización, sin cambios)."""

    def test_correction_does_not_carry_the_previous_body_or_claims(self):
        _, service, _ = run(QUESTION_IDS, listing_steps(), logged_first(), compliant())
        payload, text = correction_payload(service)
        first_line = ANSWER.split('\n', 1)[0]
        self.assertNotIn(first_line, generation_calls(service)[1]['input'])
        self.assertNotIn('value_claims', payload)
        # Sí recibe los textos de los valores del cuerpo anterior, incluido el "5".
        self.assertEqual(payload['answer_values'][0], {'position': 0, 'text': '5', 'kind': 'number'})
        self.assertIn('Genera nuevamente la respuesta completa', text)


class UndeclaredNumberAfterCorrectionTests(unittest.TestCase):
    """La corrección declara los identificadores pero deja un número sin declarar."""

    def test_omitted_number_is_rejected(self):
        for second in (ids_only(), new_number()):
            with self.subTest(answer=second.answer.split('\n', 1)[0]):
                service, log = synth(logged_first(), second), io.StringIO()
                with contextlib.redirect_stdout(log), self.assertRaises(SynthesisEvidenceError):
                    service.synthesize(question=QUESTION_IDS, step_results=listing_steps())
                logged = corrections(log.getvalue())
                self.assertEqual([c['outcome'] for c in logged], ['retry', 'rejected'])
                self.assertEqual([(d['code'], d['refs'][0]) for d in logged[1]['defects']], OBSERVED_SECOND)
                self.assertEqual(len(generation_calls(service)), 2)

    def test_diagnostic_distinguishes_the_hypotheses(self):
        texts = {}
        for name, second in (('A', ids_only()), ('B', new_number())):
            with tempfile.TemporaryDirectory() as directory:
                outcome, records, _ = run_debug(directory, logged_first(), second)
            self.assertIsInstance(outcome, SynthesisEvidenceError)
            last = records[1]
            texts[name] = (last['answer_values'][0]['text'],
                           [c['text'] for c in last['value_claims']])
        self.assertEqual(texts['A'], ('5', [row['invoice_number'] for row in ROWS]))
        self.assertEqual(texts['B'], ('4', ['5'] + [row['invoice_number'] for row in ROWS]))


class ClaimsDiagnosticTests(unittest.TestCase):
    """Diagnóstico optativo: contenido, privacidad y neutralidad."""

    def test_off_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {k: v for k, v in os.environ.items() if k != CLAIMS_DEBUG}
            with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaises(SynthesisEvidenceError):
                synth(logged_first(), ids_only()).synthesize(question=QUESTION_IDS, step_results=listing_steps())
            self.assertEqual(os.listdir(directory), [])

    def test_records_each_attempt(self):
        with tempfile.TemporaryDirectory() as directory:
            _, records, log = run_debug(directory, logged_first(), ids_only())
        self.assertEqual([r['attempt'] for r in records], [1, 2])
        self.assertEqual(records[0]['run'], records[1]['run'])
        self.assertEqual([r['outcome'] for r in records], ['retry', 'rejected'])
        first, second = records
        self.assertEqual(first['body'], ANSWER)
        self.assertEqual(first['answer_values'], first['correction']['answer_values'])
        self.assertEqual([c['source'] for c in first['value_claims']], ['question_parameter'])
        self.assertEqual(first['value_claims'][0]['values_found'], [{'kind': 'number', 'text': '5'}])
        self.assertNotIn('correction', second)
        self.assertEqual(second['value_claims'][0]['reference'],
                         {'evidence_id': 'step_1_sql', 'field': 'invoice_number', 'row': 0})
        # Los defectos coinciden con [SYNTHESIS CORRECTION].
        self.assertEqual([r['defects'] for r in records], [c['defects'] for c in corrections(log)])

    def test_no_prompts_evidence_or_history(self):
        with tempfile.TemporaryDirectory() as directory:
            _, records, _ = run_debug(directory, logged_first(), ids_only())
        dumped = json.dumps(records, ensure_ascii=False)
        self.assertEqual({key for r in records for key in r},
                         {'recorded_at', 'run', 'attempt', 'outcome', 'body', 'answer_values',
                          'value_claims', 'defects', 'correction'})
        for forbidden in ['SELECT', 'generated_sql', 'Genera nuevamente', QUESTION_IDS,
                          SYNTHESIS_SYSTEM_PROMPT.strip()[:60], 'OPENAI']:
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, dumped)

    def test_no_record_without_correction(self):
        with tempfile.TemporaryDirectory() as directory:
            outcome, records, _ = run_debug(directory, compliant())
        self.assertTrue(outcome.evidence_sufficient)
        self.assertEqual(records, [])

    def test_accepted_correction_is_recorded_with_its_outcome(self):
        with tempfile.TemporaryDirectory() as directory:
            outcome, records, _ = run_debug(directory, logged_first(), compliant())
        self.assertTrue(outcome.answer.startswith(ANSWER))
        self.assertEqual([r['outcome'] for r in records], ['retry', 'corrected'])

    def test_write_failure_does_not_change_the_outcome(self):
        with tempfile.TemporaryDirectory() as directory:
            blocked = os.path.join(directory, 'archivo')
            open(blocked, 'w').close()
            outcome, _, log = run_debug(blocked, logged_first(), compliant())
        self.assertTrue(outcome.answer.startswith(ANSWER))
        self.assertIn('[SYNTHESIS CLAIMS DEBUG] No se pudo escribir', log)


if __name__ == '__main__':
    unittest.main(verbosity=2)
