"""Diagnósticos de composición vinculados al candidato, no al estado histórico."""
from verificar_auditoria_poblacion import *
from verificar_auditoria_poblacion import prior_state, change, set_base, base_review, duplicate_review, SLA_Q, CAT
from backend.app.services.analysis_state_service import review_analysis_state
import openai,httpx

def stale():
    return duplicate_review()
def make_client(outputs):
    return SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[
        item if isinstance(item,Exception) else SimpleNamespace(output_parsed=item) for item in outputs])))
def direct_review(outputs,candidate=None):
    previous=prior_state(mixed=True);candidate=candidate or prior_state()
    client=make_client(outputs)
    before=copy.deepcopy(candidate)
    review_analysis_state(client,'mock',SLA_Q,previous,candidate,{},CAT)
    return client,candidate,before

class CurrentCandidateReviewTests(unittest.TestCase):
    def test_recorded_flow_corrects_stale_review_without_changing_candidate_again(self):
        previous=prior_state(mixed=True);before=copy.deepcopy(previous)
        client=make_client([change([]),duplicate_review(),change([set_base()]),stale(),base_review()])
        state=AnalysisStateService(client,'mock').resolve(SLA_Q,{'turns':[{'analysis_state':previous}]},CAT)
        calls=client.responses.parse.call_args_list
        self.assertEqual(sum(c.kwargs['text_format'] is AnalysisChange for c in calls),2)
        self.assertEqual(sum(c.kwargs['text_format'] is AnalysisStateReview for c in calls),3)
        self.assertEqual(state['scopes'][0]['criteria']['population']['statement'],BASE)
        for key in ['priority','sla_rule']:
            self.assertEqual(state['scopes'][0]['criteria'][key],previous['scopes'][0]['criteria'][key])
        self.assertEqual(previous,before)
    def test_stale_review_gets_one_bounded_correction_with_exact_candidate(self):
        client,candidate,before=direct_review([stale(),base_review()])
        self.assertEqual(client.responses.parse.call_count,2)
        corrected=client.responses.parse.call_args.kwargs['input']
        payload=json.loads(corrected[-1]['content'])
        self.assertEqual(payload['candidate_analysis']['scopes'][0]['criteria'],candidate['scopes'][0]['criteria'])
        self.assertEqual(payload['candidate_population_targets'],{'sla':BASE})
        self.assertIn('MISMO candidate_analysis',corrected[-2]['content'])
        self.assertEqual(candidate,before)
    def test_repeated_stale_review_does_not_retry_state_interpreter(self):
        client=make_client([change([set_base()]),stale(),stale()])
        with self.assertRaisesRegex(ValueError,'vinculada al candidato') as caught:
            AnalysisStateService(client,'mock').resolve(SLA_Q,{'turns':[{'analysis_state':prior_state(mixed=True)}]},CAT)
        self.assertTrue(caught.exception.review_binding_failed)
        self.assertEqual(client.responses.parse.call_count,3)
    def test_real_candidate_defect_remains_rejected_after_binding_correction(self):
        missing=AnalysisStateReview(valid=False,errors=['Falta priority HIGH.'])
        with self.assertRaisesRegex(ValueError,'Falta priority'):
            direct_review([stale(),missing])
    def test_correctly_bound_existing_duplicate_is_rejected_without_review_retry(self):
        client=make_client([duplicate_review()])
        candidate=prior_state(mixed=True)
        with self.assertRaisesRegex(ValueError,'requires_normalization'):
            review_analysis_state(client,'mock',SLA_Q,candidate,candidate,{},CAT)
        self.assertEqual(client.responses.parse.call_count,1)
    def test_clean_review_needs_no_extra_call(self):
        client,_,_=direct_review([base_review()])
        self.assertEqual(client.responses.parse.call_count,1)
    def test_wrong_scope_and_invented_population_are_rejected(self):
        for issue in ['scope_id=other; population='+BASE,
                      'scope_id=sla; population=Casos inventados.']:
            decision=duplicate_review();decision.population_issues=[issue]
            client,_,_=direct_review([decision,base_review()])
            self.assertEqual(client.responses.parse.call_count,2)
    def test_partial_scope_identifier_is_not_a_match(self):
        decision=duplicate_review()
        decision.population_issues=['scope_id=sla_extended; population='+BASE]
        client,_,_=direct_review([decision,base_review()])
        self.assertEqual(client.responses.parse.call_count,2)
    def test_mixed_historical_and_current_population_quote_requires_correction(self):
        decision=duplicate_review()
        decision.population_issues=['scope_id=sla; population='+BASE+'; antigua='+prior_state(mixed=True)['scopes'][0]['criteria']['population']['statement']]
        client,_,_=direct_review([decision,base_review()])
        self.assertEqual(client.responses.parse.call_count,2)
    def test_empty_normalization_diagnosis_cannot_pass(self):
        decision=duplicate_review();decision.population_issues=[]
        with self.assertRaisesRegex(ValueError,'vinculada al candidato'):
            direct_review([decision,decision])
    def test_provider_failure_during_review_correction_is_not_hidden(self):
        error=openai.RateLimitError('quota',response=httpx.Response(429,
            request=httpx.Request('POST','https://example.invalid')),body={'code':'insufficient_quota'})
        with self.assertRaises(openai.RateLimitError):direct_review([stale(),error])
    def test_old_text_contained_in_current_literal_does_not_invalidate_it(self):
        previous=prior_state()
        candidate=prior_state()
        candidate['scopes'][0]['criteria']['population']['statement']=BASE+' Filtro HIGH.'
        decision=duplicate_review()
        decision.population_issues=['scope_id=sla; population='+BASE+' Filtro HIGH.']
        client=make_client([decision])
        with self.assertRaisesRegex(ValueError,'requires_normalization'):
            review_analysis_state(client,'mock',SLA_Q,previous,candidate,{},CAT)
        self.assertEqual(client.responses.parse.call_count,1)
    def test_current_targets_are_in_initial_review_payload(self):
        client,_,_=direct_review([base_review()])
        payload=json.loads(client.responses.parse.call_args.kwargs['input'][-1]['content'])
        self.assertEqual(payload['candidate_population_targets'],{'sla':BASE})

if __name__=='__main__':unittest.main(verbosity=2)
