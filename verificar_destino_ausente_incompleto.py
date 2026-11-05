"""Corrección acotada de destino ausente con identidad incompleta."""
from verificar_retiro_idempotente_revision import *
from verificar_retiro_filtro_explicito import scope_context,decision,scope_client,ScopeReview,review_scope,CATALOG,Q,ID
from backend.app.services.analysis_state_service import PopulationCompositionReview

class IncompleteAbsentTargetTests(unittest.TestCase):
    def context(self):
        ctx=scope_context(extra=True)
        del ctx['active_analysis']['scopes'][0]['criteria']['priority']
        return ctx
    def incomplete(self):return decision(filter_target_status='already_absent',filter_absence_confirmed=True,filter_target_keys=[],message=None,options=[])
    def corrected(self):return decision(filter_target_status='already_absent',filter_absence_confirmed=True,message=None,options=[])
    def client(self,second):
        calls=[]
        def parse(**kwargs):
            calls.append(kwargs)
            data=self.incomplete().model_dump() if len(calls)==1 else {'decision':second.model_dump()}
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        return client,calls
    def test_recorded_empty_identity_corrects_within_two_calls(self):
        client,calls=self.client(self.corrected());ctx=self.context();before=copy.deepcopy(ctx)
        facts,blocked=review_scope(client,'mock',Q,ctx,CATALOG)
        self.assertIsNone(blocked);self.assertEqual(len(calls),2)
        self.assertEqual(facts['validated_filter_target']['already_absent_keys'],['priority'])
        self.assertEqual(ctx,before)
        fmt=calls[-1]['text_format']
        with self.assertRaises(Exception):fmt.model_validate({'decision':self.incomplete().model_dump()})
    def test_actual_recorded_question_and_fields_are_correctable(self):
        q='Quita únicamente el criterio de incumplimiento del SLA. ¿Cuántos casos hay en total?'
        first=self.incomplete().model_copy(update={'evidence_quote':'Quita únicamente el criterio de incumplimiento del SLA.'})
        second=self.corrected().model_copy(update={'evidence_quote':first.evidence_quote,'filter_target_keys':['sla_rule']})
        count=0
        def parse(**kwargs):
            nonlocal count;count+=1
            data=first.model_dump() if count==1 else {'decision':second.model_dump()}
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        facts,blocked=review_scope(client,'mock',q,self.context(),CATALOG)
        self.assertIsNone(blocked);self.assertEqual(facts['validated_filter_target']['already_absent_keys'],['sla_rule'])
    def test_ambiguity_can_abstain_without_fabricating_a_key(self):
        second=decision(filter_target_status='ambiguous',filter_target_keys=[],filter_absence_confirmed=False,message='No se identifica qué condición se solicita retirar.',options=[])
        client,calls=self.client(second)
        facts,blocked=review_scope(client,'mock',Q,self.context(),CATALOG)
        self.assertIsNotNone(blocked);self.assertNotIn('validated_filter_target',facts);self.assertEqual(len(calls),2)
    def test_correction_can_acknowledge_a_present_condition(self):
        client,calls=self.client(decision(message=None,options=[]))
        facts,blocked=review_scope(client,'mock',Q,scope_context(),CATALOG)
        self.assertIsNone(blocked);self.assertEqual(facts['validated_filter_target']['criterion_keys'],['priority'])
    def test_absence_confirmation_and_scope_cannot_be_dropped(self):
        client,calls=self.client(self.corrected());review_scope(client,'mock',Q,self.context(),CATALOG)
        fmt=calls[-1]['text_format']
        for change in [{'filter_absence_confirmed':False},{'filter_target_scope_id':'other'},{'filter_target_keys':[]}]:
            data={**self.corrected().model_dump(),**change}
            with self.subTest(change=change),self.assertRaises(Exception):fmt.model_validate({'decision':data})
    def test_provider_bypassing_format_cannot_authorize_empty_identity(self):
        facts,blocked=review_scope(scope_client(self.incomplete(),self.incomplete()),'mock',Q,self.context(),CATALOG)
        self.assertIsNotNone(blocked);self.assertNotIn('validated_filter_target',facts)
    def test_historical_references_are_limited_to_same_scope_and_domain(self):
        ctx=self.context();ctx['turns'].append({'analysis_state':{'scopes':[{'scope_id':ID,'domain':'other','entity':'support.cases','criteria':{'secret_other':{}}}]}})
        client,calls=self.client(self.corrected());review_scope(client,'mock',Q,ctx,CATALOG)
        payload=json.loads(calls[-1]['input'][-1]['content'])
        self.assertNotIn('secret_other',str(payload['historical_criteria_references']))
        self.assertEqual(payload['current_scope_criteria'],ctx['active_analysis']['scopes'][0]['criteria'])
    def test_strict_sdk_schema_supports_coherent_correction_variants(self):
        from openai.lib._pydantic import to_strict_json_schema
        client,calls=self.client(self.corrected());review_scope(client,'mock',Q,self.context(),CATALOG)
        schema=to_strict_json_schema(calls[-1]['text_format'])
        self.assertIn('decision',schema['required'])
    def test_corrected_identity_reaches_state_without_reinterpreting_absent_removal(self):
        ctx=self.context();ctx['active_analysis']['scopes'][0]['criteria']['population']={'origin':'user','statement':'Casos de soporte de Cobalto.'}
        client,calls=self.client(self.corrected());facts,blocked=review_scope(client,'mock',Q,ctx,CATALOG)
        self.assertIsNone(blocked)
        target=facts['validated_filter_target']
        policy={**target,'intent':'same_selection','reason':'already_absent','question':Q}
        previous=copy.deepcopy(ctx['active_analysis'])
        def parse(**kwargs):
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate({'population_composition':'base_only','normalization_preserves_selection':True,'population_issues':[]}))
        state_client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        state=AnalysisStateService(state_client,'mock').resolve(Q,{'turns':[{'analysis_state':previous}],'selection_policy':policy},CATALOG)
        self.assertEqual(state['scopes'],previous['scopes']);state_client.responses.parse.assert_called_once()
        self.assertIs(state_client.responses.parse.call_args.kwargs['text_format'],PopulationCompositionReview)

if __name__=='__main__':unittest.main(verbosity=2)
