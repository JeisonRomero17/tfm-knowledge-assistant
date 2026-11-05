"""Regresión acumulada: evidencia de SQL vacío frente a COUNT(*) = 0.
Los servicios externos y las respuestas del LLM están simulados.
"""
import contextlib
import io
import json
from verificar_retiro_filtro_explicito import *
from verificar_evidencia_sintesis import service, generation


def sql_facts(result, status='success'):
    return {'step_1': {'step_id': 'step_1', 'tool': 'sql_query',
        'domain': 'cobalto', 'status': status, 'result': result}}


def sql_result(rows):
    # Contrato de tamaño que SQLService.ask emite para un resultado completo.
    return {'rows': rows, 'columns': ['case_id'],
        'generated_sql': 'SELECT case_id FROM support.cases WHERE case_id = -1 LIMIT 3;',
        'tables': ['support.cases'], 'row_count': len(rows),
        'returned_row_count': len(rows), 'total_row_count': len(rows), 'truncated': False}


class EmptySQLResultTests(unittest.TestCase):
    def test_empty_list_reaches_llm_and_internal_index_as_empty(self):
        facts = sql_facts(sql_result([]))
        before = copy.deepcopy(facts)
        payload, index = service()._build_evidence(facts)
        item = json.loads(payload)[0]
        self.assertIs(item['empty_result'], True)
        self.assertIs(index['step_1_sql']['empty_result'], True)
        self.assertEqual(item['data']['rows'], [])
        self.assertEqual(facts, before)

    def test_zero_count_is_a_nonempty_result(self):
        payload, index = service()._build_evidence(sql_facts(sql_result([{'count': 0}])))
        self.assertIs(index['step_1_sql']['empty_result'], False)
        self.assertIs(json.loads(payload)[0]['empty_result'], False)

    def test_nonempty_list_is_not_empty(self):
        _, index = service()._build_evidence(sql_facts(sql_result([{'case_id': 1}])))
        self.assertIs(index['step_1_sql']['empty_result'], False)

    def test_missing_or_invalid_rows_are_not_proof_of_zero_matches(self):
        for result in ({}, {'rows': None}, {'rows': ''}, {'rows': {}}, None):
            with self.subTest(result=result):
                _, index = service()._build_evidence(sql_facts(result))
                self.assertIs(index['step_1_sql']['empty_result'], False)

    def test_failed_execution_is_not_empty_evidence(self):
        payload, index = service()._build_evidence(sql_facts(sql_result([]), 'failed'))
        self.assertEqual(index, {})
        item = json.loads(payload)[0]
        self.assertEqual(item['execution_status'], 'failed')
        self.assertNotIn('empty_result', item)

    def test_not_answerable_is_not_empty_evidence(self):
        payload, index = service()._build_evidence(sql_facts({'status': 'not_answerable', 'rows': []}))
        self.assertEqual(index, {})
        self.assertEqual(json.loads(payload)[0]['execution_status'], 'not_answerable')

    def test_empty_list_keeps_source_sufficiency_and_diagnostic(self):
        obj = service(generation(['step_1_sql'], answer='No se encontraron casos.'))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = obj.synthesize('Muéstrame los identificadores.', sql_facts(sql_result([])))
        self.assertTrue(result.evidence_sufficient)
        self.assertEqual(result.answer, 'No se encontraron casos.')
        self.assertEqual([(s.source, s.reference) for s in result.sources],
                         [('postgresql', 'support.cases')])
        diag = next(json.loads(line.split('[SYNTHESIS DIAG] ', 1)[1])
                    for line in output.getvalue().splitlines()
                    if '[SYNTHESIS DIAG]' in line and '"evidence":' in line)
        self.assertIs(diag['evidence'][0]['empty_result'], True)
        obj.client.responses.parse.assert_called_once()

    def test_zero_count_keeps_source_and_sufficiency(self):
        obj = service(generation(['step_1_sql'], answer='0 casos.', claims=[{
            'text': '0', 'source': 'evidence_value',
            'reference': {'evidence_id': 'step_1_sql', 'field': 'count'}}]))
        result = obj.synthesize('Cuenta casos.', sql_facts(sql_result([{'count': 0}])))
        self.assertTrue(result.evidence_sufficient)
        self.assertEqual(len(result.sources), 1)
        obj.client.responses.parse.assert_called_once()

if __name__ == '__main__':
    unittest.main(verbosity=2)
