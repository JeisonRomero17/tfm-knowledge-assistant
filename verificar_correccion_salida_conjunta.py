"""Regresión: informar todas las preferencias de salida en una corrección."""
from verificar_criterios_salida import *

JOIN_QUESTION = ('Muéstrame hasta 3 casos de soporte de Cobalto con su identificador '
    'y el nombre del agente asignado, ordenados por identificador ascendente.')


def clean_proposal(extra=None):
    result = proposal(extra)
    result.scopes[0].changes[0].evidence_quote = 'casos de soporte de Cobalto'
    return result


def contaminated():
    return clean_proposal([{'action': 'set', 'key': key, 'statement': statement,
        'origin': 'user', 'evidence_quote': JOIN_QUESTION}
        for key, statement in [
            ('requested_fields', 'Identificador y nombre del agente asignado.'),
            ('order_by', 'Identificador ascendente.'), ('limit', 'Hasta 3 casos.')]])


class BatchOutputCorrectionTests(unittest.TestCase):
    def test_reports_all_three_keys_before_any_state_mutation(self):
        state = prior(); before = copy.deepcopy(state)
        with self.assertRaises(ValueError) as caught:
            merge_analysis_change(state, contaminated(), JOIN_QUESTION, CATALOG)
        for key in ('requested_fields', 'order_by', 'limit'):
            self.assertIn(key, str(caught.exception))
        self.assertIn('TODAS', str(caught.exception))
        self.assertEqual(state, before)

    def test_single_retry_receives_complete_feedback_and_keeps_population(self):
        service, calls = resolver([contaminated(), clean_proposal()])
        state = service.resolve(JOIN_QUESTION, {'turns': []}, CATALOG)
        changes = [c for c in calls if c['text_format'] is AnalysisChange]
        self.assertEqual(len(changes), 2)
        feedback = json.dumps(changes[1]['input'], ensure_ascii=False)
        for key in ('requested_fields', 'order_by', 'limit'):
            self.assertIn(key, feedback)
        self.assertEqual(set(state['scopes'][0]['criteria']), {'population'})

    def test_incomplete_retry_still_fails_without_unbounded_calls(self):
        incomplete = proposal([{'action': 'set', 'key': 'order_by',
            'statement': 'Identificador ascendente.', 'origin': 'user',
            'evidence_quote': JOIN_QUESTION}])
        service, calls = resolver([contaminated(), incomplete])
        with self.assertRaises(ValueError):
            service.resolve(JOIN_QUESTION, {'turns': []}, CATALOG)
        self.assertEqual(len(calls), 2)

    def test_real_filters_survive_corrected_proposal(self):
        good = clean_proposal([{'action': 'set', 'key': 'priority', 'statement': 'Prioridad HIGH.',
            'origin': 'user', 'evidence_quote': 'prioridad HIGH'}])
        service, _ = resolver([contaminated(), good])
        state = service.resolve(JOIN_QUESTION + ' Conserva prioridad HIGH.', {'turns': []}, CATALOG)
        self.assertEqual(set(state['scopes'][0]['criteria']), {'population', 'priority'})
        self.assertEqual(state['scopes'][0]['criteria']['priority']['statement'], 'Prioridad HIGH.')


if __name__ == '__main__':
    unittest.main(verbosity=2)
