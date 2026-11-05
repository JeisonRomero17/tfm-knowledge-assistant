"""Revisión acotada de ambigüedad con un único ámbito vigente."""
from verificar_fuente_fragmento_aclarado import *
from verificar_destino_ausente_incompleto import IncompleteAbsentTargetTests
from verificar_retiro_filtro_explicito import scope_context,decision,scope_client,review_scope,CATALOG,Q,ID

class GroundedAmbiguityTests(unittest.TestCase):
    def ctx(self):
        ctx=scope_context(extra=True)
        del ctx['active_analysis']['scopes'][0]['criteria']['priority']
        return ctx
    def ambiguous(self):
        return decision(filter_target_status='ambiguous',filter_target_scope_id=None,
            filter_target_keys=[],filter_absence_confirmed=False,
            message='¿La selección activa u otra selección?',options=[])
    def client(self,second):
        calls=[]
        def parse(**kwargs):
            calls.append(kwargs)
            data=self.ambiguous().model_dump() if len(calls)==1 else {'decision':second.model_dump()}
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))
        return SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))),calls
    def test_absent_removal_preserves_other_filters_and_context(self):
        ctx=self.ctx();before=copy.deepcopy(ctx)
        second=decision(filter_target_status='already_absent',filter_absence_confirmed=True,message=None,options=[])
        client,calls=self.client(second)
        facts,blocked=review_scope(client,'mock',Q,ctx,CATALOG)
        self.assertIsNone(blocked);self.assertEqual(len(calls),2)
        self.assertEqual(facts['validated_filter_target']['already_absent_keys'],['priority'])
        self.assertEqual(ctx,before)
    def test_semantically_uncertain_condition_still_clarifies(self):
        second=self.ambiguous().model_copy(update={'filter_target_scope_id':ID,'message':'No se identifica la condición solicitada.'})
        client,calls=self.client(second)
        facts,blocked=review_scope(client,'mock',Q,self.ctx(),CATALOG)
        self.assertIsNotNone(blocked);self.assertEqual(len(calls),2)
        self.assertNotIn('validated_filter_target',facts)
    def test_multiple_real_scopes_do_not_bind_to_first(self):
        ctx=self.ctx();other=copy.deepcopy(ctx['active_analysis']['scopes'][0]);other['scope_id']='another'
        ctx['active_analysis']['scopes'].append(other)
        client=scope_client(self.ambiguous())
        facts,blocked=review_scope(client,'mock',Q,ctx,CATALOG)
        self.assertIsNotNone(blocked);self.assertEqual(client.responses.parse.call_count,1)
    def test_review_can_identify_a_present_filter(self):
        client,calls=self.client(decision(message=None,options=[]))
        facts,blocked=review_scope(client,'mock',Q,scope_context(extra=True),CATALOG)
        self.assertIsNone(blocked);self.assertEqual(facts['validated_filter_target']['criterion_keys'],['priority'])
    def test_recorded_question_retains_closed_filter(self):
        ctx=self.ctx();scope=ctx['active_analysis']['scopes'][0]
        scope['criteria']={'population':{'origin':'user','statement':'Casos de soporte de Cobalto.','evidence_quote':'casos de soporte de Cobalto'},'status':{'origin':'user','statement':'Casos con estado CLOSED.','evidence_quote':'con estado CLOSED'}}
        q='Quita únicamente el criterio de incumplimiento del SLA y conserva los demás filtros. ¿Cuántos casos hay?'
        first=self.ambiguous().model_copy(update={'evidence_quote':q})
        second=decision(evidence_quote=q,filter_target_status='already_absent',filter_target_keys=['sla_rule'],filter_absence_confirmed=True,message=None,options=[])
        calls=[]
        def parse(**kwargs):
            calls.append(kwargs);data=first.model_dump() if len(calls)==1 else {'decision':second.model_dump()}
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        facts,blocked=review_scope(client,'mock',q,ctx,CATALOG)
        self.assertIsNone(blocked);self.assertIn('status',scope['criteria'])
        payload=json.loads(calls[1]['input'][-1]['content'])
        self.assertEqual(payload['current_scope_criteria']['status']['statement'],'Casos con estado CLOSED.')

if __name__=='__main__':unittest.main(verbosity=2)
