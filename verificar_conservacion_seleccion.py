"""Regresión acumulada: un cambio de presentación conserva la selección SQL."""
import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from verificar_limites_sql import (PreviousTests, SelectionTests, MetadataTests,
    SynthesisEvidenceTests, ClarifiedSQLTests, FragmentCaseTests, SQLLimitTests, SCHEMA)
from verificar_aclaraciones import P, O, plan, load_code, orch
from backend.app.services.analysis_state_service import (
    AnalysisStateService, AnalysisChange, AnalysisStateReview,
    build_documentary_context, bind_analysis_criteria)
from backend.app.services.structured_sql_service import compile_structured_query
from backend.app.models.sql_models import SQLStructuredQuery

QUESTION='¿Cuántos casos hay en total con esa misma prioridad, sin limitar el conteo a los 3 mostrados?'
CATALOG={'cobalto':{'sql':{'configured':True}}}


def previous():
    return {'population_composition_audit':{'version':1,'scope_ids':['scope']},'request_mode':'follow_up','execute_scope_ids':['scope'],'scopes':[{
        'scope_id':'scope','domain':'cobalto','entity':'support.cases','criteria':{
            'population':{'statement':'Casos con estado OPEN o IN_PROGRESS.','origin':'user','evidence_quote':'casos abiertos'},
            'priority':{'statement':'Prioridad HIGH.','origin':'user','evidence_quote':'prioridad HIGH'}}}]}


def policy(question=QUESTION):
    return {'intent':'same_selection','question':question,'scope_id':'scope',
            'domain':'cobalto','entity':'support.cases'}


def change(action=None,key='population',mode='follow_up'):
    operations=[] if action is None else [{'action':action,'key':key,
        'statement':None if action=='remove' else 'Prioridad MEDIUM.',
        'origin':'user','evidence_quote':QUESTION}]
    return AnalysisChange(mode=mode,message=None,execute_scope_ids=['scope'],scopes=[{
        'scope_id':'scope','domain':'cobalto','entity':'support.cases','changes':operations}])


def resolve_with(changes, selected_policy=True, question=QUESTION):
    iterator=iter(changes);calls=[]
    def parse(**kwargs):
        calls.append(copy.deepcopy(kwargs))
        if kwargs['text_format'] is AnalysisChange:
            return SimpleNamespace(output_parsed=next(iterator))
        return SimpleNamespace(output_parsed=AnalysisStateReview(valid=True,errors=[]))
    ctx={'turns':[{'analysis_state':previous()}]}
    if selected_policy:ctx['selection_policy']=policy(question)
    service=AnalysisStateService(SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))),'mock')
    return service,ctx,calls


def context():
    return {'turns':[{'status':'success','evidence_sufficient':True,
        'question':'Lista casos abiertos HIGH','analysis_state':previous(),
        'executions':[{'step_id':'sql','tool':'sql_query','domain':'cobalto','status':'success'}]}]}


class SelectionPreservationTests(unittest.TestCase):
    def test_policy_flows_through_actual_planner_orchestrator_and_state_preparation(self):
        ctx=context();proposed=plan(steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto',
                                         'user_fragment':QUESTION}])
        obj=orch(ctx,proposed);obj.project_catalog_service.get_catalog=lambda:CATALOG
        planner=P['PlannerService'].__new__(P['PlannerService']);planner.model='mock'
        planner.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(
            return_value=SimpleNamespace(output_parsed=proposed))))
        obj.planner=planner
        obj._prepare_sql_steps=O['OrchestratorService']._prepare_sql_steps.__get__(obj)
        state_service,_,calls=resolve_with([change('remove'),change()])
        obj.analysis_state_service=state_service
        normalize=load_code('orchestrator_service.py',{'normalize_user_fragment'})['normalize_user_fragment']
        with patch.dict(P,{'review_scope':lambda *a:({'intent':'same_selection','basis':'explicit_reference'},None)}),patch.dict(O,{
            'normalize_user_fragment':normalize,'build_documentary_context':build_documentary_context,
            'bind_analysis_criteria':bind_analysis_criteria}):
            result=obj.ask(QUESTION,'conv')
        self.assertEqual(result['analysis_state']['scopes'][0]['criteria'],previous()['scopes'][0]['criteria'])
        self.assertEqual(sum(c['text_format'] is AnalysisChange for c in calls),2)
        self.assertNotIn('sql_selection_policy',str(result))

    def test_modifying_existing_criterion_is_rejected(self):
        service,ctx,calls=resolve_with([change('set','priority'),change()])
        result=service.resolve(QUESTION,ctx,CATALOG)
        self.assertEqual(result['scopes'][0]['criteria']['priority']['statement'],'Prioridad HIGH.')
        self.assertEqual(len(calls),2)

    def test_stale_or_wrong_bound_policy_cannot_authorize_changes(self):
        for key,value in (('question','Pregunta distinta'),('domain','otro'),('entity','support.other'),('scope_id','otro')):
            with self.subTest(key=key):
                service,ctx,calls=resolve_with([change(),change()])
                ctx['selection_policy'][key]=value
                with self.assertRaises(ValueError):service.resolve(QUESTION,ctx,CATALOG)
                self.assertFalse(any(c['text_format'] is AnalysisStateReview for c in calls))

    def test_recorded_population_removal_is_rejected_even_if_reviewer_would_accept(self):
        service,ctx,calls=resolve_with([change('remove'),change()]);before=copy.deepcopy(ctx)
        state=service.resolve(QUESTION,ctx,CATALOG)
        self.assertEqual(state['scopes'][0]['criteria'],previous()['scopes'][0]['criteria'])
        self.assertEqual(ctx,before)
        self.assertEqual(sum(c['text_format'] is AnalysisChange for c in calls),2)
        self.assertEqual(sum(c['text_format'] is AnalysisStateReview for c in calls),0)

    def test_valid_same_selection_needs_no_repair(self):
        service,ctx,calls=resolve_with([change()])
        state=service.resolve(QUESTION,ctx,CATALOG)
        self.assertEqual(state['scopes'][0]['criteria'],previous()['scopes'][0]['criteria'])
        self.assertEqual(len(calls),1)

    def test_failed_repair_does_not_return_broader_selection(self):
        service,ctx,calls=resolve_with([change('remove'),change('remove')])
        with self.assertRaises(ValueError):service.resolve(QUESTION,ctx,CATALOG)
        self.assertEqual(sum(c['text_format'] is AnalysisChange for c in calls),2)
        self.assertEqual(sum(c['text_format'] is AnalysisStateReview for c in calls),0)

    def test_priority_removal_is_also_blocked_for_same_selection(self):
        service,ctx,calls=resolve_with([change('remove','priority'),change()])
        result=service.resolve(QUESTION,ctx,CATALOG)
        self.assertIn('priority',result['scopes'][0]['criteria'])
        self.assertEqual(len(calls),2)

    def test_unrequested_criterion_addition_is_blocked(self):
        service,ctx,calls=resolve_with([change('set','another_filter'),change()])
        result=service.resolve(QUESTION,ctx,CATALOG)
        self.assertNotIn('another_filter',result['scopes'][0]['criteria'])
        self.assertEqual(len(calls),2)

    def test_new_mode_can_be_corrected_to_follow_up_under_preservation_policy(self):
        service,ctx,calls=resolve_with([change(mode='new'),change()])
        result=service.resolve(QUESTION,ctx,CATALOG)
        self.assertEqual(result['scopes'][0]['criteria'],previous()['scopes'][0]['criteria'])
        self.assertEqual(result['request_mode'],'follow_up')

    def test_explicit_filter_removal_without_preservation_policy_is_allowed(self):
        for key in ('population','priority'):
            with self.subTest(key=key):
                question=f'Quita el criterio {key}.'
                proposal=change('remove',key);proposal.scopes[0].changes[0].evidence_quote=question
                service,ctx,calls=resolve_with([proposal],False,question)
                result=service.resolve(question,ctx,CATALOG)
                self.assertNotIn(key,result['scopes'][0]['criteria'])
                self.assertEqual(len(calls),2)

    def test_preserved_population_has_real_predicate_in_compiled_count(self):
        service,ctx,_=resolve_with([change('remove'),change()])
        scope=service.resolve(QUESTION,ctx,CATALOG)['scopes'][0]
        q=SQLStructuredQuery(operation='count',columns=[],order_by=[],limit=None,criteria=[
            # D13: una condición dentro de population cita el texto del usuario
            # (evidence_quote 'casos abiertos'); el valor ya estaba acreditado.
            {'key':'population','conditions':[{'kind':'column','column':'status','duration':None,
                'operator':'in','values':['OPEN','IN_PROGRESS'],'value_quote':'abiertos'}]},
            {'key':'priority','conditions':[{'kind':'column','column':'priority','duration':None,
                'operator':'eq','values':['HIGH'],'value_quote':''}]}])
        sql=compile_structured_query(q,scope,SCHEMA)['sql']
        self.assertIn('"status" IN (\'OPEN\', \'IN_PROGRESS\')',sql)
        self.assertIn('"priority" = \'HIGH\'',sql)
        self.assertNotIn('LIMIT',sql);self.assertNotIn('ORDER BY',sql)

    def test_policy_reaches_interpreter_and_exact_review_replaces_semantic_review(self):
        service,ctx,calls=resolve_with([change()]);service.resolve(QUESTION,ctx,CATALOG)
        self.assertIn('selection_policy',calls[0]['input'][1]['content'])
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0]['text_format'],AnalysisChange)

    def test_planner_propagates_validated_same_selection_to_request_context(self):
        ctx=context();before=copy.deepcopy(ctx['turns'])
        obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock'
        proposed=plan(steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto','user_fragment':QUESTION}])
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=proposed))))
        with patch.dict(P,{'review_scope':lambda *a:({'intent':'same_selection','basis':'explicit_reference'},None)}):
            obj.plan_with_metadata(QUESTION,CATALOG,ctx)
        self.assertEqual(ctx.get('sql_selection_policy'),policy())
        self.assertEqual(ctx['turns'],before)

    def test_planner_clears_stale_policy_for_different_request(self):
        ctx=context();ctx['sql_selection_policy']=policy()
        obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock'
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=plan()))))
        with patch.dict(P,{'review_scope':lambda *a:({'intent':'change_selection'},None)}):
            obj.plan_with_metadata('Quita prioridad.',CATALOG,ctx)
        self.assertNotIn('sql_selection_policy',ctx)

    def test_explicit_filter_instruction_is_not_locked_by_contradictory_same_selection(self):
        ctx=context();obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock'
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=plan()))))
        with patch.dict(P,{'review_scope':lambda *a:({'intent':'same_selection','basis':'explicit_filter_instruction'},None)}):
            obj.plan_with_metadata('Quita prioridad.',CATALOG,ctx)
        self.assertNotIn('sql_selection_policy',ctx)

    def test_no_active_sql_selection_means_no_preservation_policy(self):
        ctx={'turns':[]};obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock'
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=plan()))))
        with patch.dict(P,{'review_scope':lambda *a:({'intent':'same_selection','basis':'explicit_reference'},None)}):
            obj.plan_with_metadata(QUESTION,CATALOG,ctx)
        self.assertNotIn('sql_selection_policy',ctx)

    def test_orchestrator_passes_policy_only_to_bound_single_sql_step(self):
        normalize=load_code('orchestrator_service.py',{'normalize_user_fragment'})['normalize_user_fragment']
        for marker,extra_step in ((policy(),False),(policy('Otra pregunta'),False),(policy(),True)):
            with self.subTest(marker=marker,extra=extra_step):
                ctx=context();ctx['sql_selection_policy']=marker
                steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto','user_fragment':QUESTION}]
                if extra_step:steps.append({'step_id':'doc','tool':'rag_search','domain':'cobalto','query':'Regla'})
                proposed=plan(steps=steps)
                obj=O['OrchestratorService'].__new__(O['OrchestratorService'])
                obj.analysis_state_service=SimpleNamespace(resolve=Mock(return_value=previous()))
                with patch.dict(O,{'build_documentary_context':build_documentary_context,
                    'bind_analysis_criteria':bind_analysis_criteria,'normalize_user_fragment':normalize}):
                    obj._prepare_sql_steps(QUESTION,proposed,ctx,CATALOG)
                local=obj.analysis_state_service.resolve.call_args.args[1]
                should_pass=(marker['question']==QUESTION and not extra_step)
                self.assertEqual('selection_policy' in local,should_pass)


if __name__=='__main__':unittest.main(verbosity=2)
