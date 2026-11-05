"""Retiro explícito de un filtro sobre un ámbito SQL inequívoco."""
from verificar_revision_candidato_actual import *
from backend.app.services.conversation_scope_review_service import ScopeReview,review_scope
from backend.app.services.analysis_state_service import AnalysisStateService,AnalysisChange,AnalysisStateReview
from backend.app.models.sql_models import SQLStructuredQuery
from verificar_conteo_sla_documentado import SLA_SCHEMA
from verificar_aclaraciones import P

Q='Quita únicamente el filtro de prioridad. ¿Cuántos casos hay en total?'
ID='cobalto.support.cases'
CATALOG={'cobalto':{'name':'Cobalto','sql':{'configured':True}},'atlas':{'name':'Atlas'}}
def scope_context(extra=False):
    criteria={'priority':{'statement':'Prioridad HIGH.','origin':'user','evidence_quote':'prioridad HIGH'}}
    if extra:criteria['status']={'statement':'Estado CLOSED.','origin':'user','evidence_quote':'estado CLOSED'}
    scope={'scope_id':ID,'domain':'cobalto','entity':'support.cases','criteria':criteria}
    state={'scopes':[scope],'execute_scope_ids':[ID],'request_mode':'follow_up'}
    return {'active_analysis':copy.deepcopy(state),'recent_successful_focus':{
        'executions':[{'tool':'sql_query','applied_criteria':['priority HIGH']}],
        'result_populations':[{'domain':'cobalto','entity':'support.cases','criteria':copy.deepcopy(criteria)}]},
        'turns':[{'analysis_state':state}]}
def decision(**updates):
    data=dict(intent='change_selection',basis='explicit_filter_instruction',evidence_quote=Q,
        entity_quote='casos',filter_instruction='remove',filter_target_status='unique',filter_target_scope_id=ID,filter_target_keys=['priority'],
        message='¿Conservar la selección o todos los casos?',options=['Conservar sin prioridad','Todos los casos'])
    data.update(updates)
    return ScopeReview(**data)
def scope_client(*outputs):
    return SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[
        item if isinstance(item,Exception) else SimpleNamespace(output_parsed=item) for item in outputs])))
def check(client,ctx=None):
    return review_scope(client,'mock',Q,ctx or scope_context(),CATALOG)

class ExplicitFilterRemovalTests(unittest.TestCase):
    def test_recorded_equivalent_options_are_removed_for_valid_unique_target(self):
        client=scope_client(decision());facts,blocked=check(client)
        self.assertIsNone(blocked);self.assertIsNone(facts['message']);self.assertEqual(facts['options'],[])
        self.assertEqual(facts['validated_filter_target']['criterion_keys'],['priority'])
        client.responses.parse.assert_called_once()
    def test_other_criteria_do_not_become_an_option_to_remove_them(self):
        ctx=scope_context(extra=True);before=copy.deepcopy(ctx)
        facts,blocked=check(scope_client(decision()),ctx)
        self.assertIsNone(blocked);self.assertEqual(ctx,before)
        self.assertEqual(facts['validated_filter_target']['criterion_keys'],['priority'])
    def test_missing_target_assessment_is_corrected_once(self):
        client=scope_client(decision(filter_target_status='not_applicable',filter_target_scope_id=None,filter_target_keys=[]),decision())
        facts,blocked=check(client);self.assertIsNone(blocked)
        self.assertEqual(client.responses.parse.call_count,2)
        self.assertIn('único filtro',json.loads(client.responses.parse.call_args.kwargs['input'][-1]['content'])['validation_error'])
    def test_nonexistent_key_is_not_validated(self):
        bad=decision(filter_target_keys=['invented'])
        _,blocked=check(scope_client(bad,bad))
        self.assertEqual(blocked.status,'clarification_required')
    def test_multiple_active_scopes_do_not_enable_unique_target_override(self):
        ctx=scope_context()
        other=copy.deepcopy(ctx['active_analysis']['scopes'][0]);other['scope_id']='other'
        ctx['active_analysis']['scopes'].append(other)
        bad=decision();facts,blocked=check(scope_client(bad,bad),ctx)
        self.assertEqual(blocked.status,'clarification_required')
    def test_real_ambiguity_is_preserved(self):
        ambiguous=decision(filter_target_status='ambiguous',filter_target_scope_id=None,
            filter_target_keys=[],message='¿Prioridad del caso o del cliente?',
            options=['Prioridad del caso','Prioridad del cliente'])
        client=scope_client(ambiguous, ambiguous);_,blocked=check(client)
        self.assertEqual(blocked.clarification_options,ambiguous.options)
        self.assertEqual(client.responses.parse.call_count,2)
    def test_wrong_project_or_service_cannot_validate_sql_target(self):
        for updates in [dict(project_quote='Atlas'),dict(source_quote='Monday')]:
            bad=decision(**updates)
            with self.subTest(updates=updates):
                _,blocked=check(scope_client(bad,bad))
                self.assertEqual(blocked.status,'clarification_required')
    def test_invalid_current_quote_and_target_share_bounded_retry(self):
        bad=decision(evidence_quote='frase anterior',filter_target_keys=['invented'])
        client=scope_client(bad,decision());facts,blocked=check(client)
        self.assertIsNone(blocked);self.assertEqual(client.responses.parse.call_count,2)
        correction=json.loads(client.responses.parse.call_args.kwargs['input'][-1]['content'])
        self.assertIn('evidence_quote',correction['validation_error'])
        self.assertIn('destino',correction['validation_error'])
    def test_persistent_missing_target_review_stays_blocked(self):
        bad=decision(filter_target_status='not_applicable',filter_target_scope_id=None,filter_target_keys=[])
        _,blocked=check(scope_client(bad,bad))
        self.assertEqual(blocked.status,'clarification_required')
    def test_pending_clarification_is_not_silently_replaced(self):
        ctx=scope_context();ctx['pending_clarification']={'id':'pending'}
        client=scope_client()
        self.assertEqual(check(client,ctx),(None,None));client.responses.parse.assert_not_called()
    def test_state_removal_of_last_priority_compiles_without_where(self):
        ctx=scope_context()
        proposal=AnalysisChange(mode='follow_up',message=None,execute_scope_ids=[ID],scopes=[{
            'scope_id':ID,'domain':'cobalto','entity':'support.cases','changes':[{
                'action':'remove','key':'priority','statement':None,'origin':'user','evidence_quote':'Quita únicamente el filtro de prioridad'}]}])
        client=scope_client(proposal,AnalysisStateReview(valid=True,errors=[]))
        state=AnalysisStateService(client,'mock').resolve(Q,ctx,CATALOG)
        self.assertEqual(state['scopes'][0]['criteria'],{})
        q=SQLStructuredQuery(operation='count',columns=[],order_by=[],criteria=[])
        self.assertEqual(compile_structured_query(q,state['scopes'][0],SLA_SCHEMA)['sql'],
                         'SELECT COUNT(*) AS count\nFROM support.cases;')
    def test_actual_planner_receives_validated_target_without_equivalent_options(self):
        ctx=scope_context();turn=ctx['turns'][0]
        turn.update(status='success',evidence_sufficient=True,question='Cuenta HIGH',
            executions=[{'step_id':'old','tool':'sql_query','domain':'cobalto','status':'success','applied_criteria':['HIGH']}])
        proposed=plan(steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto',
            'query':'Cuenta sin prioridad','user_fragment':Q}])
        obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock'
        obj.client=scope_client(decision(),proposed)
        obj.get_monday_metadata_context=Mock(return_value={})
        result,_=obj.plan_with_metadata(Q,CATALOG,ctx)
        self.assertEqual(result.status,'ready')
        self.assertEqual(obj.client.responses.parse.call_count,2)
        payload=json.loads(obj.client.responses.parse.call_args.kwargs['input'][-1]['content'])
        self.assertEqual(payload['scope_review']['validated_filter_target']['scope_id'],ID)
        self.assertEqual(payload['scope_review']['options'],[])
        self.assertIsNone(payload['scope_review']['message'])
    def test_removing_priority_keeps_existing_status_restriction(self):
        ctx=scope_context(extra=True)
        proposal=AnalysisChange(mode='follow_up',message=None,execute_scope_ids=[ID],scopes=[{
            'scope_id':ID,'domain':'cobalto','entity':'support.cases','changes':[{
                'action':'remove','key':'priority','statement':None,'origin':'user','evidence_quote':'Quita únicamente el filtro de prioridad'}]}])
        state=AnalysisStateService(scope_client(proposal,AnalysisStateReview(valid=True,errors=[])),'mock').resolve(Q,ctx,CATALOG)
        self.assertEqual(set(state['scopes'][0]['criteria']),{'status'})
        q=SQLStructuredQuery.model_validate({'operation':'count','columns':[],'order_by':[],
            'criteria':[{'key':'status','conditions':[{'kind':'column','column':'status','duration':None,
            'operator':'eq','values':['CLOSED'],'value_quote':'estado CLOSED'}]}]})
        sql=compile_structured_query(q,state['scopes'][0],SLA_SCHEMA)['sql']
        self.assertIn("""WHERE ("status" = 'CLOSED')""",sql);self.assertNotIn('priority',sql)
    def test_planner_is_instructed_not_to_reopen_validated_choice(self):
        self.assertIn('scope_review.validated_filter_target',P['PLANNER_SYSTEM_PROMPT'])
    def test_adding_new_filter_is_not_rejected_for_absence_of_previous_key(self):
        ctx=scope_context();ctx['active_analysis']['scopes'][0]['criteria']={}
        output=decision(filter_instruction='set',filter_target_status='not_applicable',
            filter_target_scope_id=None,filter_target_keys=[],message=None,options=[])
        client=scope_client(output);_,blocked=check(client,ctx)
        self.assertIsNone(blocked);client.responses.parse.assert_called_once()
    def test_target_fields_are_required_in_sdk_scope_contract(self):
        from openai.lib._pydantic import to_strict_json_schema
        schema=to_strict_json_schema(ScopeReview)
        for name in ['filter_instruction','filter_target_status','filter_target_scope_id','filter_target_keys']:
            self.assertIn(name,schema['required'])

if __name__=='__main__':unittest.main(verbosity=2)
