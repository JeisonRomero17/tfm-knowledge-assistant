"""Regresión acumulada: diagnóstico de las correcciones de síntesis.

[SYNTHESIS CORRECTION] registra, por intento, el resultado (retry, corrected,
accepted_with_defects o rejected) y cada defecto como {code, refs}. Las
referencias son posiciones, evidence_id, step_id y campos; nunca valores de la
respuesta ni de las filas. Simulado: respuestas del LLM y cursor.
"""
from verificar_identidad_derivacion import *

ROWS_WITH_VALUES = [(30, 'INV-1030', '2026-09-30', 4)]


def detail_steps():
    return {
        'a': step('a', 'sql_query', run_sql(ROWS_WITH_VALUES, max_rows=100,
                                             columns=('invoice_id', 'invoice_number', 'issue_date', 'count'))),
        'b': step('b', 'sql_query', count_result(9)),
    }


QUESTION_D = '¿Cuántas facturas hay en a?'


def defective():
    return gen('Hay 7 facturas; la última es del 2026-09-30.', ['a_sql', 'inventado'], [
        op('pregunta que no existe', ['a_sql'], False),
        op('¿Cuántas facturas hay en a?', ['otro_sql'], False),
    ], claims=[ev('7', 'a_sql', 'count'), derived('7', 'sum', ('a_sql', 'count', None))])


def corrections(log):
    return [json.loads(line.split(' ', 2)[2]) for line in log.splitlines()
            if line.startswith('[SYNTHESIS CORRECTION]')]


def run_logged(question, steps, *generations):
    service = synth(*generations)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        try:
            result = service.synthesize(question=question, step_results=steps)
        except SynthesisEvidenceError as exc:
            result = exc
    return result, output.getvalue()


class CorrectionDiagnosticTests(unittest.TestCase):
    def test_diagnostic_matches_detected_defects(self):
        steps = detail_steps()
        _, index = SynthesisService.__new__(SynthesisService)._build_evidence(steps)
        defects = []
        with contextlib.redirect_stdout(io.StringIO()):
            issues = SynthesisService._generation_issues(QUESTION_D, defective(), index, steps, defects)
        codes = [d['code'] for d in defects]
        # Cada categoría detectada tiene su código, con las mismas referencias.
        self.assertEqual(codes.count('operation_quote_not_literal'), len(issues['invalid_quotes']))
        self.assertEqual({d['refs'][1] for d in defects if d['code'] == 'operation_unknown_evidence'},
                         set(issues['invalid_operation_ids']))
        self.assertEqual([d['refs'][0] for d in defects if d['code'] == 'uncovered_step'],
                         issues['uncovered_steps'])
        claim_codes = [c for c in codes if c not in (
            'operation_quote_not_literal', 'operation_unknown_evidence', 'uncovered_step')]
        self.assertEqual(len(claim_codes), len(issues['value_claim_issues']))
        self.assertEqual(sorted(defects, key=json.dumps), sorted([
            {'code': 'operation_quote_not_literal', 'refs': ['operations[0]']},
            {'code': 'operation_unknown_evidence', 'refs': ['operations[1]', 'otro_sql']},
            {'code': 'uncovered_step', 'refs': ['b']},
            {'code': 'value_mismatch', 'refs': ['value_claims[0]', 'a_sql.count']},
            {'code': 'derivation_mismatch', 'refs': ['value_claims[1]']},
            {'code': 'value_undeclared', 'refs': ['answer_values[1]:date']},
        ], key=json.dumps))

    def test_logged_attempts_match_and_rejection_is_recorded(self):
        result, log = run_logged(QUESTION_D, detail_steps(), defective(), defective())
        self.assertIsInstance(result, SynthesisEvidenceError)
        first, second = corrections(log)
        self.assertEqual((first['attempt'], first['outcome']), (1, 'retry'))
        self.assertEqual((second['attempt'], second['outcome']), (2, 'rejected'))
        self.assertIn({'code': 'invalid_evidence_id', 'refs': ['inventado']}, first['defects'])
        _, index = SynthesisService.__new__(SynthesisService)._build_evidence(detail_steps())
        expected = []
        with contextlib.redirect_stdout(io.StringIO()):
            SynthesisService._generation_issues(QUESTION_D, defective(), index, detail_steps(), expected)
        self.assertEqual(first['defects'][1:], expected)
        self.assertEqual(first['defects'], second['defects'])

    def test_diagnostic_has_no_row_or_answer_values(self):
        _, log = run_logged(QUESTION_D, detail_steps(), defective(), defective())
        for line in log.splitlines():
            if not line.startswith('[SYNTHESIS CORRECTION]'):
                continue
            entry = json.loads(line.split(' ', 2)[2])
            self.assertEqual(set(entry), {'attempt', 'outcome', 'defects'})
            for defect in entry['defects']:
                self.assertEqual(set(defect), {'code', 'refs'})
            for leaked in ('INV-1030', '2026-09-30', 'Hay 7', 'facturas', '"rows"', 'answer"'):
                self.assertNotIn(leaked, line)

    def test_corrected_and_accepted_with_defects_outcomes(self):
        steps = {'count': step('count', 'sql_query', count_result(4))}
        bad = gen('Hay 4.', ['count_sql'], [op('¿Cuántos hay?', ['count_sql'], False)])
        good = gen('Hay 4.', ['count_sql'], [op('¿Cuántos hay?', ['count_sql'], False)],
                   claims=[ev('4', 'count_sql', 'count')])
        result, log = run_logged('¿Cuántos hay?', steps, bad, good)
        self.assertTrue(result.evidence_sufficient)
        self.assertEqual([(c['outcome'], c['defects']) for c in corrections(log)],
                         [('retry', [{'code': 'value_undeclared', 'refs': ['answer_values[0]:number']}]),
                          ('corrected', [])])
        steps['extra'] = step('extra', 'sql_query', count_result(2))
        partial = good
        result, log = run_logged('¿Cuántos hay?', steps, partial, partial)
        self.assertEqual(result.insufficiency_causes, ['unlinked_result'])
        self.assertEqual([(c['outcome'], c['defects']) for c in corrections(log)],
                         [('retry', [{'code': 'uncovered_step', 'refs': ['extra']}]),
                          ('accepted_with_defects', [{'code': 'uncovered_step', 'refs': ['extra']}])])

    def test_valid_generation_logs_no_correction(self):
        steps = {'count': step('count', 'sql_query', count_result(4))}
        good = gen('Hay 4.', ['count_sql'], [op('¿Cuántos hay?', ['count_sql'], False)],
                   claims=[ev('4', 'count_sql', 'count')])
        _, log = run_logged('¿Cuántos hay?', steps, good)
        self.assertEqual(corrections(log), [])

    def test_missing_references_code(self):
        steps = {'count': step('count', 'sql_query', count_result(4))}
        missing = gen('Hay registros.', [], [op('¿Cuántos hay?', ['count_sql'], False)])
        _, log = run_logged('¿Cuántos hay?', steps, missing, missing)
        self.assertIn({'code': 'missing_references', 'refs': []}, corrections(log)[0]['defects'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
