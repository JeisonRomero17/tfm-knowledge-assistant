"""Recorrido planner -> orquestador -> estado para retirada ya ausente."""
from verificar_retiro_ausente_y_prueba_documental import *
from verificar_conservacion_seleccion import build_documentary_context,bind_analysis_criteria
from verificar_aclaraciones import P,O,plan,load_code,orch

Q_NOOP='Quita únicamente el filtro de prioridad y conserva el incumplimiento documentado. Cuenta los casos.'
CAT_NOOP={'cobalto':{'name':'Cobalto','sql':{'configured':True}}}

def noop_state(audited=True):
    state={'request_mode':'follow_up','execute_scope_ids':['scope'],'scopes':[{
        'scope_id':'scope','domain':'cobalto','entity':'support.cases','criteria':{
            'population':{'statement':'Casos de soporte de Cobalto.','origin':'user'},
            'sla_rule':{'statement':'Incumplen la regla documentada.','origin':'documentation'}}}]}
    if audited:state['population_composition_audit']={'version':1,'scope_ids':['scope']}
    return state

def noop_context():
    return {'turns':[{'status':'success','evidence_sufficient':True,'question':'Conteo previo',
        'analysis_state':noop_state(),'executions':[{'step_id':'sql','tool':'sql_query','domain':'cobalto','status':'success'}]}]}

def noop_facts():
    return {'intent':'change_selection','basis':'explicit_filter_instruction',
        'filter_instruction':'remove','filter_target_status':'already_absent','filter_absence_confirmed':True,
        'validated_filter_target':{'scope_id':'scope','domain':'cobalto','entity':'support.cases',
            'criterion_keys':[],'already_absent_keys':['priority']}}

def noop_policy():
    return {'intent':'same_selection','question':Q_NOOP,'scope_id':'scope','domain':'cobalto',
        'entity':'support.cases','reason':'already_absent','already_absent_keys':['priority']}

def proposed_noop():
    return plan(steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto','user_fragment':Q_NOOP}])

class AbsentPolicyTransmissionTests(unittest.TestCase):
    def test_actual_planner_orchestrator_and_state_preserve_selection_without_reinterpreting(self):
        ctx=noop_context();before=copy.deepcopy(ctx['turns'])
        obj=orch(ctx,proposed_noop());obj.project_catalog_service.get_catalog=lambda:CAT_NOOP
        planner=P['PlannerService'].__new__(P['PlannerService']);planner.model='mock'
        planner.client=scope_client(proposed_noop());obj.planner=planner
        obj._prepare_sql_steps=O['OrchestratorService']._prepare_sql_steps.__get__(obj)
        state_client=scope_client(AnalysisChange(mode='clarify',message='¿Qué filtro?',scopes=[],execute_scope_ids=[]))
        obj.analysis_state_service=AnalysisStateService(state_client,'mock')
        normalize=load_code('orchestrator_service.py',{'normalize_user_fragment'})['normalize_user_fragment']
        with patch.dict(P,{'review_scope':lambda *a:(noop_facts(),None)}),patch.dict(O,{
            'normalize_user_fragment':normalize,'build_documentary_context':build_documentary_context,
            'bind_analysis_criteria':bind_analysis_criteria}):
            result=obj.ask(Q_NOOP,'conv')
        self.assertEqual(result['analysis_state']['scopes'][0]['criteria'],noop_state()['scopes'][0]['criteria'])
        state_client.responses.parse.assert_not_called()
        self.assertEqual(ctx['turns'],before)
        self.assertNotIn('sql_selection_policy',str(result))

    def test_planner_does_not_lock_present_criterion_as_absent(self):
        ctx=noop_context();ctx['turns'][0]['analysis_state']['scopes'][0]['criteria']['priority']={'statement':'Prioridad alta.','origin':'user'}
        obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock';obj.client=scope_client(proposed_noop())
        with patch.dict(P,{'review_scope':lambda *a:(noop_facts(),None)}):
            obj.plan_with_metadata(Q_NOOP,CAT_NOOP,ctx)
        self.assertNotIn('sql_selection_policy',ctx)

    def test_direct_valid_noop_does_not_call_state_interpreter(self):
        client=scope_client();context={'turns':[{'analysis_state':noop_state()}],'selection_policy':noop_policy()}
        result=AnalysisStateService(client,'mock').resolve(Q_NOOP,context,CAT_NOOP)
        self.assertEqual(result['scopes'][0]['criteria'],noop_state()['scopes'][0]['criteria'])
        client.responses.parse.assert_not_called()

    def test_unmarked_historical_state_still_receives_semantic_audit(self):
        from backend.app.services.analysis_state_service import PopulationCompositionReview
        review=PopulationCompositionReview(population_composition='base_only',normalization_preserves_selection=True,population_issues=[])
        client=scope_client(review)
        result=AnalysisStateService(client,'mock').resolve(Q_NOOP,
            {'turns':[{'analysis_state':noop_state(False)}],'selection_policy':noop_policy()},CAT_NOOP)
        self.assertEqual(result['scopes'][0]['criteria'],noop_state()['scopes'][0]['criteria'])
        self.assertIs(client.responses.parse.call_args.kwargs['text_format'],PopulationCompositionReview)
        client.responses.parse.assert_called_once()

    def test_stale_or_wrong_policy_does_not_skip_interpretation(self):
        for key,value in [('question','Otra pregunta'),('domain','other'),('entity','other.table'),('scope_id','other')]:
            with self.subTest(key=key):
                policy=noop_policy();policy[key]=value
                client=scope_client(AnalysisChange(mode='clarify',message='Ambigüedad real.',scopes=[],execute_scope_ids=[]))
                with self.assertRaises(ValueError):
                    AnalysisStateService(client,'mock').resolve(Q_NOOP,
                        {'turns':[{'analysis_state':noop_state()}],'selection_policy':policy},CAT_NOOP)
                self.assertIs(client.responses.parse.call_args.kwargs['text_format'],AnalysisChange)

    def test_no_policy_preserves_normal_interpretation_and_clarification(self):
        client=scope_client(AnalysisChange(mode='clarify',message='Referente ambiguo.',scopes=[],execute_scope_ids=[]))
        with self.assertRaises(ValueError):AnalysisStateService(client,'mock').resolve(
            Q_NOOP,{'turns':[{'analysis_state':noop_state()}]},CAT_NOOP)
        client.responses.parse.assert_called_once()

if __name__=='__main__':unittest.main(verbosity=2)
