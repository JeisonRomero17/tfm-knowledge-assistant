"""Regresión acumulada: la revisión de selección no exige guardar la salida."""
from verificar_salida_derivada import *

REJECTION="La población omite agrupación/presentación por agente e inclusión de sin agente."

class SelectionReviewBoundaryTests(unittest.TestCase):
    def resolver(self,outputs,question=GROUP_Q):
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[SimpleNamespace(output_parsed=o) for o in outputs])))
        return AnalysisStateService(client,'mock'),client
    def reviews(self,client):
        return [c.kwargs for c in client.responses.parse.call_args_list if c.kwargs['text_format'] is AnalysisStateReview]
    def test_recorded_unchanged_candidate_gets_reconsideration_context(self):
        outputs=[clean_proposal(),AnalysisStateReview(valid=False,errors=[REJECTION]),clean_proposal(),AnalysisStateReview(valid=True,errors=[])]
        service,client=self.resolver(outputs);state=service.resolve(GROUP_Q,{'turns':[]},CATALOG)
        self.assertEqual(set(state['scopes'][0]['criteria']),{'population'});self.assertEqual(client.responses.parse.call_count,4)
        reviews=self.reviews(client);first=json.loads(reviews[0]['input'][-1]['content']);second=json.loads(reviews[1]['input'][-1]['content'])
        self.assertIsNone(first['review_retry_context']);self.assertTrue(second['review_retry_context']['candidate_unchanged'])
        self.assertIn(REJECTION,second['review_retry_context']['previous_rejection'])
        self.assertEqual(first['candidate_analysis'],second['candidate_analysis'])
        boundary=' '.join(m['content'] for m in reviews[1]['input'] if m['role']=='developer')
        self.assertIn('únicamente si la selección',boundary);self.assertIn('no lo trates como evidencia',boundary)
    def test_repeated_rejection_is_still_blocked_without_extra_attempts(self):
        service,client=self.resolver([clean_proposal(),AnalysisStateReview(valid=False,errors=[REJECTION]),clean_proposal(),AnalysisStateReview(valid=False,errors=[REJECTION])])
        with self.assertRaisesRegex(ValueError,'Revisión del alcance SQL'):service.resolve(GROUP_Q,{'turns':[]},CATALOG)
        self.assertEqual(client.responses.parse.call_count,4)
    def test_real_missing_filter_is_not_overridden_by_unchanged_candidate(self):
        service,client=self.resolver([clean_proposal(),AnalysisStateReview(valid=False,errors=['Falta priority=HIGH.']),clean_proposal(),AnalysisStateReview(valid=False,errors=['Falta priority=HIGH.'])])
        with self.assertRaisesRegex(ValueError,'Falta priority=HIGH'):service.resolve(GROUP_Q+' Solo prioridad HIGH.',{'turns':[]},CATALOG)
        self.assertEqual(client.responses.parse.call_count,4)
    def test_changed_candidate_is_reviewed_without_unchanged_marker(self):
        filtered=clean_proposal([{'action':'set','key':'priority','statement':'Prioridad HIGH.', 'origin':'user','evidence_quote':'prioridad HIGH'}])
        service,client=self.resolver([clean_proposal(),AnalysisStateReview(valid=False,errors=['Falta priority=HIGH.']),filtered,AnalysisStateReview(valid=True,errors=[])])
        state=service.resolve(GROUP_Q+' Solo prioridad HIGH.',{'turns':[]},CATALOG)
        self.assertIn('priority',state['scopes'][0]['criteria'])
        self.assertIsNone(json.loads(self.reviews(client)[1]['input'][-1]['content'])['review_retry_context'])
    def test_first_valid_state_still_uses_two_calls_only(self):
        service,client=self.resolver([clean_proposal(),AnalysisStateReview(valid=True,errors=[])])
        service.resolve(GROUP_Q,{'turns':[]},CATALOG)
        self.assertEqual(client.responses.parse.call_count,2)
        boundary=' '.join(m['content'] for m in self.reviews(client)[0]['input'] if m['role']=='developer')
        self.assertIn('solo casos HIGH por agente exige priority=HIGH',boundary)
        self.assertIn('Eso no aprueba aún el JOIN ni la agrupación',boundary)
    def test_state_approval_does_not_bypass_later_sql_rejection(self):
        helper=RelatedSQLTests();self.addCleanup(helper.doCleanups)
        g=good();g.sql='SELECT c.case_id FROM support.cases c;'
        obj,execute,review=helper.fixture(g,g,ValueError('Faltan GROUP BY y tratamiento de nulos.'))
        with self.assertRaisesRegex(ValueError,'Faltan GROUP BY'):obj.ask(GROUP_Q+MARKER+json.dumps(SCOPE),'cobalto')
        execute.assert_not_called();self.assertEqual(review.call_count,2)
    def test_technical_review_failure_does_not_trigger_acceptance(self):
        service,client=self.resolver([])
        client.responses.parse.side_effect=[SimpleNamespace(output_parsed=clean_proposal()),RuntimeError('mock unavailable')]
        with self.assertRaises(RuntimeError):service.resolve(GROUP_Q,{'turns':[]},CATALOG)
        self.assertEqual(client.responses.parse.call_count,2)

if __name__=='__main__':unittest.main(verbosity=2)
