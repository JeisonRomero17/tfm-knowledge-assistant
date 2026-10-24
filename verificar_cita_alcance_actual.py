"""Regresión acumulada: una cita histórica no autoriza heredar filtros."""
from verificar_join_directo import *
from verificar_aclaraciones import review_scope,ScopeReview,prepare,context

class CurrentScopeQuoteTests(unittest.TestCase):
    def stale(self):
        return ScopeReview(intent='same_selection',basis='explicit_reference',evidence_quote='sin limitar el conteo a los 3 mostrados')
    def valid(self):
        return ScopeReview(intent='new_request',basis='current_question',evidence_quote=JOIN_QUESTION,entity_quote='casos de soporte',project_quote='Cobalto')
    def client(self,*decisions):
        return SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[SimpleNamespace(output_parsed=d) for d in decisions])))
    def run_review(self,client,q=JOIN_QUESTION):
        return review_scope(client,'mock',q,prepare(context()),{'cobalto':{'name':'Proyecto Cobalto'}})
    def test_recorded_historical_quote_corrected_before_user_clarification(self):
        client=self.client(self.stale(),self.valid());facts,blocked=self.run_review(client)
        self.assertIsNone(blocked);self.assertEqual(facts['intent'],'new_request')
        self.assertEqual(client.responses.parse.call_count,2)
        repair=json.loads(client.responses.parse.call_args.kwargs['input'][-1]['content'])
        self.assertEqual(repair['current_question'],JOIN_QUESTION)
        self.assertIn('no es una cita literal',repair['validation_error'])
    def test_repeated_invalid_quote_is_blocked_after_one_retry(self):
        stale=self.stale();stale.options=['Inventada A','Inventada B'];stale.message='¿Usar filtros viejos?'
        client=self.client(stale,stale);_,blocked=self.run_review(client)
        self.assertEqual(blocked.status,'clarification_required');self.assertEqual(blocked.clarification_options,[])
        self.assertNotEqual(blocked.message,stale.message);self.assertEqual(client.responses.parse.call_count,2)
    def test_invalid_quote_and_project_share_single_retry(self):
        stale=self.stale();stale.project_quote='Monday'
        client=self.client(stale,self.valid());_,blocked=self.run_review(client)
        self.assertIsNone(blocked)
        repair=json.loads(client.responses.parse.call_args.kwargs['input'][-1]['content'])
        self.assertIn('project_quote',repair['validation_error']);self.assertIn('evidence_quote',repair['validation_error'])
        self.assertEqual(client.responses.parse.call_count,2)
    def test_valid_decision_keeps_one_call(self):
        client=self.client(self.valid());_,blocked=self.run_review(client)
        self.assertIsNone(blocked);self.assertEqual(client.responses.parse.call_count,1)
    def test_corrected_implicit_change_still_requires_clarification(self):
        q='¿Y cuántas están en curso?'
        decision=ScopeReview(intent='change_selection',basis='implicit',evidence_quote='están en curso',message='¿Conservar prioridad?',options=['Conservar prioridad y filtrar en curso','Todos los casos en curso'])
        client=self.client(self.stale(),decision);_,blocked=self.run_review(client,q)
        self.assertEqual(blocked.status,'clarification_required');self.assertEqual(len(blocked.clarification_options),2)
    def test_corrected_literal_reference_retains_authorized_follow_up(self):
        q='¿Cuántos de esos casos están en curso?'
        decision=ScopeReview(intent='change_selection',basis='explicit_reference',evidence_quote='de esos casos')
        client=self.client(self.stale(),decision);facts,blocked=self.run_review(client,q)
        self.assertIsNone(blocked);self.assertEqual(facts['basis'],'explicit_reference')
    def test_technical_retry_failure_does_not_authorize_execution(self):
        client=self.client(self.stale());client.responses.parse.side_effect=[SimpleNamespace(output_parsed=self.stale()),RuntimeError('mock unavailable')]
        with self.assertRaises(RuntimeError):self.run_review(client)
        self.assertEqual(client.responses.parse.call_count,2)

if __name__=='__main__':unittest.main(verbosity=2)
