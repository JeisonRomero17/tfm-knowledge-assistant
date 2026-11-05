"""Pruebas locales sin llamadas a OpenAI, Monday ni PostgreSQL.
Ejecutar desde prototype: python verificar_aclaraciones.py
Se extraen funciones/clases reales con AST para sustituir solamente dependencias externas.
"""
import ast
import copy
import json
import logging
import sys
import time
import unittest
from pydantic import BaseModel, Field
from typing import Literal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from backend.app.models.planner_models import QueryPlan, PendingClarificationPlan
from backend.app.models.api_models import QueryResponse
from backend.app.models.synthesis_models import SynthesisResult, SynthesisGeneration, SynthesisSource
from backend.app.services.conversation_clarification_service import (
    clarification_result, latest_pending, last_analysis, CONVERSATION_POLICY, ScopeClarificationRequired, resolve_clarification_reply, InvalidClarificationReply,
)
from backend.app.services.execution_scope_service import append_scope, scope_descriptions
from backend.app.services.conversation_scope_review_service import ScopeReview, review_scope, needs_scope_review
from backend.app.services.ordering_request_service import (
    ordering_context_scope, remember_step_context, step_context_from_state, step_ordering_context,
)


def load_code(filename, names, extra=None):
    path = ROOT / 'backend/app/services' / filename
    source = ast.parse(path.read_text(encoding='utf-8'))
    nodes = []
    for node in source.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names:
            nodes.append(node)
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name) and node.target.id in names:
            nodes.append(node)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in node.targets):
            nodes.append(node)
    future = ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)
    module = ast.fix_missing_locations(ast.Module(body=[future] + nodes, type_ignores=[]))
    env = dict(BaseModel=BaseModel, Field=Field, Literal=Literal, CONVERSATION_POLICY=CONVERSATION_POLICY, json=json, time=time, deepcopy=copy.deepcopy, QueryPlan=QueryPlan, PendingClarificationPlan=PendingClarificationPlan,
               ThreadPoolExecutor=ThreadPoolExecutor, latest_pending=latest_pending,
               clarification_result=clarification_result, last_analysis=last_analysis, ScopeClarificationRequired=ScopeClarificationRequired, resolve_clarification_reply=resolve_clarification_reply,
               review_scope=review_scope, logger=logging.getLogger('test'), measure_stage=lambda name: lambda f: f,
               schema_snapshot_scope=lambda f:f, append_scope=append_scope,
               # Contexto de orden (Q3): funciones reales, sin efectos externos.
               ordering_context_scope=ordering_context_scope, remember_step_context=remember_step_context,
               step_context_from_state=step_context_from_state, step_ordering_context=step_ordering_context,
               SynthesisResult=SynthesisResult, SynthesisGeneration=SynthesisGeneration, SynthesisSource=SynthesisSource)
    env.update(extra or {})
    exec(compile(module, str(path), 'exec'), env)
    return env


P = load_code('planner_service.py', {
    'build_recent_successful_focus', 'prepare_planner_context',
    'select_planned_monday_catalog', 'get_missing_monday_metadata_projects',
    'PlannerService', 'LAZY_MONDAY_METADATA', 'PLANNER_SYSTEM_PROMPT',
    'MondayMetadataReview', 'deferred_monday_metadata_catalog',
}, {'build_project_catalog_prompt': lambda c:'catalog', 'build_monday_metadata_prompt': load_code('planner_service.py', {'build_monday_metadata_prompt'})['build_monday_metadata_prompt']})
if 'MondayMetadataReview' in P:
    P['MondayMetadataReview'].model_rebuild(_types_namespace=P)
prepare = P['prepare_planner_context']
E = load_code('synthesis_service.py', {'SynthesisEvidenceError'})['SynthesisEvidenceError']
O = load_code('orchestrator_service.py', {'OrchestratorService'}, {'prepare_planner_context':prepare, 'SynthesisEvidenceError':E})
M = load_code('monday_service.py', {'MondayService'}, {
    'normalize_text':lambda s:(s or '').lower(),
    'extract_monday_project_domain': lambda description:description,
    'has_meaningful_query':lambda q:bool(q),
    'calculate_score':lambda q,item:1,
})
S = load_code('synthesis_service.py', {'SynthesisService'}, {
    'SYNTHESIS_MODEL':'mock', 'SYNTHESIS_SYSTEM_PROMPT':'mock',
    'SynthesisEvidenceError':E,
})
C = load_code('conversation_context_service.py', {'save_conversation_turn', 'load_conversation_context'}, {'Jsonb':lambda value:value})


def plan(status='ready', **kwargs):
    args=dict(reasoning='prueba', status=status, steps=[], message=None)
    args.update(kwargs)
    return QueryPlan(**args)


def context():
    return {'status':'available', 'turns':[{
        'question':'Tareas HIGH de Cobalto', 'status':'success', 'evidence_sufficient':True,
        'analysis_state':{'scopes':[{'scope_id':'cobalto.support.cases', 'domain':'cobalto',
            'entity':'support.cases', 'criteria':{'priority':{'statement':'Prioridad HIGH','origin':'user'}}}]},
        'plan':{'steps':[{'step_id':'s1','tool':'monday_search','domain':'cobalto',
            'filters':[{'column_name':'Prioridad','requested_term':'alta'}]}]},
        'executions':[{'step_id':'s1','tool':'monday_search','domain':'cobalto', 'status':'success',
            'filters':[{'column_id':'p','label_ids':['1']}],
            'applied_criteria':[{'column':'Prioridad','operator':'in','values':['Alta']}]}],
    }]}


def pending(ctx=None):
    ctx=ctx or context()
    result=clarification_result('¿Y cuántas están en curso?', plan('clarification_required',
        message='¿Qué selección quieres contar?', clarification_options=[
            'Contar tareas HIGH en curso en Monday, Cobalto.',
            'Contar todas las tareas en curso en Monday, Cobalto, sin filtro de prioridad.',
        ]), ctx, prepare(ctx))
    return {'status':'available','turns':ctx['turns']+[result]}


def orch(ctx, proposed):
    O['load_conversation_context']=lambda cid:copy.deepcopy(ctx)
    obj=O['OrchestratorService'].__new__(O['OrchestratorService'])
    obj.project_catalog_service=SimpleNamespace(get_catalog=lambda:{'cobalto':{'monday':{'detected':True,'board_id':'b'}}})
    obj.planner=SimpleNamespace(plan_with_metadata=lambda *a,**k:(proposed,{'cobalto':{'board_id':'b'}}))
    obj._remember_turn=Mock()
    obj._prepare_sql_steps=Mock(return_value=last_analysis(ctx))
    obj.plan_validator=SimpleNamespace(validate=lambda *a,**kw:{'valid':True})
    obj._execute_validated_plan=Mock(return_value={'status':'success','answer':'resultado','steps':{},'sources':[],'error':None})
    return obj


class Tests(unittest.TestCase):
    def test_documentary_history_quote_is_repaired_using_current_authorization(self):
        from backend.app.services.analysis_state_service import AnalysisStateService, AnalysisChange, AnalysisStateReview
        question='Aplica esa regla a los casos de soporte de Cobalto con prioridad HIGH. ¿Cuántos incumplen el SLA documentado?'
        previous_question='¿Cuándo se considera incumplido el SLA?'
        changes=[
            dict(action='set',key='population',statement='Casos de soporte de Cobalto',origin='user',evidence_quote='casos de soporte de Cobalto'),
            dict(action='set',key='priority',statement='Prioridad HIGH',origin='user',evidence_quote='con prioridad HIGH'),
            dict(action='set',key='sla_rule',statement='Incumplen el SLA documentado',origin='documentation',evidence_quote=previous_question)]
        invalid=AnalysisChange(mode='new',message=None,execute_scope_ids=['scope'],scopes=[dict(scope_id='scope',domain='cobalto',entity='support.cases',changes=changes)])
        valid=invalid.model_copy(deep=True)
        valid.scopes[0].changes[2].evidence_quote='¿Cuántos incumplen el SLA documentado?'
        calls=[]
        responses=iter([invalid,valid,AnalysisStateReview(valid=True,errors=[])])
        def parse(**kwargs):
            calls.append(copy.deepcopy(kwargs))
            return SimpleNamespace(output_parsed=next(responses))
        client=SimpleNamespace(responses=SimpleNamespace(parse=parse))
        result=AnalysisStateService(client,'mock').resolve(question,{'turns':[{'question':previous_question}],
            'documentary_context':{'recent_reference':{'question':previous_question},'is_retrieved_evidence':False}},
            {'cobalto':{'sql':{'configured':True}}})
        criteria=result['scopes'][0]['criteria']
        self.assertEqual(set(criteria),{'population','priority','sla_rule'})
        self.assertEqual(criteria['sla_rule']['origin'],'documentation')
        self.assertEqual(criteria['sla_rule']['evidence_quote'],'¿Cuántos incumplen el SLA documentado?')
        self.assertEqual(len(calls),3)
        repair=calls[1]['input'][-1]['content']
        self.assertIn(question,repair)
        self.assertIn('no cambies a clarify',repair)

    def test_history_quote_remains_invalid_even_for_documentary_criterion(self):
        from backend.app.services.analysis_state_service import normalize_evidence_quote
        with self.assertRaisesRegex(ValueError,'cita literal'):
            normalize_evidence_quote('¿Cuándo se considera incumplido el SLA?','Aplica esa regla a los casos de Cobalto.')

    def test_clarification_hides_analysis_internal_names(self):
        from backend.app.services.analysis_state_service import AnalysisChange, merge_analysis_change
        change=AnalysisChange(mode='clarify',message='No hay active_analysis para scope_id.',scopes=[],execute_scope_ids=[])
        with self.assertRaises(ScopeClarificationRequired) as caught:
            merge_analysis_change({},change,'¿Cuántos de ellos?',{})
        self.assertNotIn('active_analysis',str(caught.exception))
        self.assertNotIn('scope_id',str(caught.exception))
        self.assertIn('filtros',str(caught.exception))

    def test_pending_schema_rejects_null_missing_or_blank_resolved_question(self):
        from pydantic import ValidationError
        base=plan().model_dump()
        for value in (None, '', '   '):
            with self.assertRaises(ValidationError):
                PendingClarificationPlan.model_validate({**base,'resolved_question':value})
        base.pop('resolved_question')
        with self.assertRaises(ValidationError):
            PendingClarificationPlan.model_validate(base)
        schema=PendingClarificationPlan.model_json_schema()
        self.assertIn('resolved_question',schema['required'])
        self.assertEqual(schema['properties']['resolved_question']['type'],'string')

    def test_documentary_quotes_accept_wrappers_and_escaped_whitespace_only(self):
        from backend.app.services.structured_sql_service import has_documentary_quote
        text='Prioridad: HIGH\nSLA objetivo: 8 horas'
        for quote in [text, '“'+text+'”', json.dumps(text,ensure_ascii=False),
                      'Prioridad: HIGH'+r'\n'+'SLA objetivo: 8 horas']:
            self.assertTrue(has_documentary_quote(quote,[text]))
        for quote in ['HIGH — SLA objetivo: 8 horas','Prioridad: HIGH SLA objetivo: 12 horas',
                      'Prioridad: LOW SLA objetivo: 8 horas','',r'Prioridad: HIGH\u0020SLA objetivo: 8 horas']:
            self.assertFalse(has_documentary_quote(quote,[text]))

    def test_compiler_still_requires_literal_documentary_value(self):
        from backend.app.services.structured_sql_service import compile_structured_query
        from backend.app.models.sql_models import SQLStructuredQuery
        formula='Tiempo en horas desde creación a cierre para CLOSED y desde creación al momento actual para OPEN e IN_PROGRESS.'
        table='Prioridad: HIGH\nSLA objetivo: 8 horas'
        scope={'domain':'cobalto','entity':'support.cases','documentation_evidence':[{'text':formula},{'text':table}],
               'criteria':{'population':{'statement':'Casos','origin':'user'},
                           'priority':{'statement':'Prioridad HIGH','origin':'user'},
                           'sla_rule':{'statement':'Incumplen SLA documentado','origin':'documentation'}}}
        schema={'domain':'cobalto','tables':[{'qualified_name':'support.cases','columns':[
            {'name':'priority','type':'text'},{'name':'status','type':'text'},
            {'name':'created_at','type':'timestamp'},{'name':'closed_at','type':'timestamp'}],
            'categorical_values':{'priority':['HIGH'],'status':['CLOSED','OPEN','IN_PROGRESS']}}]}
        query=SQLStructuredQuery(operation='count',columns=[],order_by=[],criteria=[
            {'key':'population','conditions':[]},
            {'key':'priority','conditions':[{'kind':'column','column':'priority','duration':None,'operator':'eq','values':['HIGH'],'value_quote':''}]},
            {'key':'sla_rule','conditions':[{'kind':'duration','column':None,'duration':{
                'start_column':'created_at','end_column':'closed_at','status_column':'status',
                'finished_values':['CLOSED'],'running_values':['OPEN','IN_PROGRESS'],'unit':'hours','evidence_quote':formula},
                'operator':'gt','values':['8'],'value_quote':json.dumps(table)}]},
        ])
        result=compile_structured_query(query,scope,schema)
        self.assertIn('> 8',result['sql'])
        query.criteria[-1].conditions[0].value_quote='HIGH — SLA objetivo: 8 horas'
        with self.assertRaisesRegex(ValueError,'cita documental literal'):
            compile_structured_query(query,scope,schema)
        query.criteria[-1].conditions[0].value_quote=json.dumps(table)
        query.criteria[-1].conditions[0].values=['12']
        with self.assertRaisesRegex(ValueError,'cita documental literal'):
            compile_structured_query(query,scope,schema)

    def test_partial_failure_exposes_question_not_internal_scope(self):
        import re
        from unittest.mock import patch
        question='Cuenta casos HIGH que incumplen SLA.'
        internal=question+'\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\nNO MOSTRAR\n'+json.dumps({'scope_id':'private_scope'})
        proposed=plan(steps=[{'step_id':'doc','tool':'rag_search','domain':'cobalto','query':'Regla SLA'},
            {'step_id':'sql','tool':'sql_query','domain':'cobalto','query':internal,'user_fragment':question,'depends_on':['doc']}])
        obj=O['OrchestratorService'].__new__(O['OrchestratorService'])
        obj._build_dependency_context=Mock(return_value='documento')
        obj._execute_step_safely=Mock(side_effect=[{'status':'success','result':[{'text':'Regla'}],'error':None},
            {'status':'failed','result':None,'error':{'type':'tool_execution_error','message':'Error','retryable':False}}])
        obj.synthesis_service=SimpleNamespace(synthesize=Mock(return_value=SynthesisResult(answer='Regla disponible.',sources=[],evidence_sufficient=True)))
        helper=load_code('orchestrator_service.py',{'public_failed_query'})['public_failed_query']
        with patch.dict(O,{'re':re,'public_failed_query':helper}):
            result=obj._execute_validated_plan(question,proposed,{}, {'valid':True},{},time.perf_counter())
        self.assertFalse(result['evidence_sufficient'])
        self.assertEqual(result['error']['details'][0]['query'],question)
        self.assertNotIn('NO MOSTRAR',result['answer'])
        self.assertNotIn('private_scope',result['answer'])
        self.assertIn('Información pendiente',result['answer'])

    def test_partial_description_without_fragment_strips_backend_context(self):
        helper=load_code('orchestrator_service.py',{'public_failed_query'})['public_failed_query']
        proposed=plan(steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto'}])
        self.assertEqual(helper({'step_id':'sql','query':'Contar casos\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\nsecreto'},proposed,'Pregunta original'),'Contar casos')

    def test_presentation_criterion_is_rejected_then_repaired_without_sql(self):
        from backend.app.services.analysis_state_service import AnalysisStateService, AnalysisChange, AnalysisStateReview
        question='Cuenta los casos de soporte de Cobalto con prioridad HIGH.'
        changes=[{'action':'set','key':'population','statement':'Casos de soporte de Cobalto',
                  'origin':'user','evidence_quote':question},
                 {'action':'set','key':'priority','statement':'Prioridad HIGH','origin':'user','evidence_quote':question}]
        invalid=AnalysisChange(mode='new',message=None,execute_scope_ids=['scope'],scopes=[{
            'scope_id':'scope','domain':'cobalto','entity':'support.cases','changes':changes+[
                {'action':'set','key':'count_request','statement':'Contar casos','origin':'user','evidence_quote':question}]}])
        valid=AnalysisChange(mode='new',message=None,execute_scope_ids=['scope'],scopes=[{
            'scope_id':'scope','domain':'cobalto','entity':'support.cases','changes':changes}])
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[
            SimpleNamespace(output_parsed=invalid), SimpleNamespace(output_parsed=valid),
            SimpleNamespace(output_parsed=AnalysisStateReview(valid=True,errors=[]))])))
        result=AnalysisStateService(client,'mock').resolve(question,{'turns':[]},{'cobalto':{'sql':{'configured':True}}})
        self.assertEqual(set(result['scopes'][0]['criteria']),{'population','priority'})
        self.assertEqual(client.responses.parse.call_count,3)

    def test_adding_status_keeps_priority_and_sla_in_independent_keys(self):
        from backend.app.services.analysis_state_service import AnalysisChange, merge_analysis_change
        previous={'scopes':[{'scope_id':'scope','domain':'cobalto','entity':'support.cases','criteria':{
            'population':{'statement':'Casos de soporte','origin':'user'},
            'priority':{'statement':'Prioridad HIGH','origin':'user'},
            'sla_rule':{'statement':'Incumplen SLA documentado','origin':'documentation'}}}], 'execute_scope_ids':['scope']}
        question='¿Y cuántos de ellos están cerrados?'
        change=AnalysisChange(mode='follow_up',message=None,execute_scope_ids=['scope'],scopes=[{
            'scope_id':'scope','domain':'cobalto','entity':'support.cases','changes':[
                {'action':'set','key':'status','statement':'Estado CLOSED','origin':'user','evidence_quote':question}]}])
        result=merge_analysis_change(previous,change,question,{'cobalto':{'sql':{'configured':True}}})
        criteria=result['scopes'][0]['criteria']
        self.assertEqual(set(criteria),{'population','priority','sla_rule','status'})
        self.assertEqual(criteria['priority'],previous['scopes'][0]['criteria']['priority'])
        self.assertEqual(criteria['sla_rule'],previous['scopes'][0]['criteria']['sla_rule'])
        removed=change.model_copy(deep=True);removed.scopes[0].changes[0].action='remove'
        removed.scopes[0].changes[0].evidence_quote='Quita solo el estado.'
        after=merge_analysis_change(result,removed,'Quita solo el estado.',{'cobalto':{'sql':{'configured':True}}})
        self.assertEqual(set(after['scopes'][0]['criteria']),{'population','priority','sla_rule'})

    def test_public_sql_scope_uses_atomic_conditions_even_for_legacy_count_key(self):
        duration={'start_column':'created_at','end_column':'closed_at','status_column':'status','unit':'hours',
                  'finished_values':['CLOSED'],'running_values':['OPEN','IN_PROGRESS']}
        bindings={
            'population':{'criterion':{'statement':'Casos HIGH','origin':'user'},'binding':{'conditions':[
                {'kind':'column','column':'priority','operator':'eq','values':['HIGH']}]}},
            'count_request':{'criterion':{'statement':'Contar cuántos HIGH incumplen SLA y cerrados','origin':'user'},'binding':{'conditions':[
                {'kind':'column','column':'status','operator':'eq','values':['CLOSED']}]}},
            'sla_rule':{'criterion':{'statement':'Regla repetida larga','origin':'documentation'},'binding':{'conditions':[
                {'kind':'duration','operator':'gt','values':['8'],'duration':duration}]}},
        }
        text=append_scope('2 casos.',{'s':{'status':'success','tool':'sql_query','domain':'cobalto',
            'result':{'selection_contract':{'bindings':bindings}}}})
        self.assertIn('Prioridad: HIGH',text);self.assertIn('Estado: CLOSED',text)
        self.assertIn('duración mayor que 8 horas (objetivo documental)',text)
        self.assertIn('CLOSED: desde creación hasta cierre',text)
        self.assertNotIn('OPEN/IN_PROGRESS',text)
        self.assertNotIn('Contar cuántos',text);self.assertNotIn('Regla repetida larga',text)
        self.assertIn('\n  - Estado: CLOSED',text)

    def test_unsolicited_resolved_question_cannot_replace_literal_followup(self):
        current='¿Y cuántos de ellos están cerrados?'
        rewritten='¿Cuántos casos HIGH están cerrados?'
        proposed=plan(resolved_question=rewritten,steps=[{'step_id':'sql','tool':'sql_query',
            'domain':'cobalto','user_fragment':current,'query':rewritten}])
        obj=orch(self.sql_documentary_result_context(),proposed)
        result=obj.ask(current,'conversation-A')
        self.assertEqual(obj._prepare_sql_steps.call_args.args[0],current)
        self.assertEqual(obj._execute_validated_plan.call_args.kwargs['question'],current)
        self.assertIsNone(proposed.resolved_question)
        self.assertEqual(result['resolved_question'],current)

    def test_normal_followup_binding_keeps_sla_priority_and_adds_closed(self):
        from backend.app.services.analysis_state_service import build_documentary_context, bind_analysis_criteria
        current='¿Y cuántos de ellos están cerrados?'
        ctx=self.sql_documentary_result_context()
        candidate=copy.deepcopy(ctx['turns'][0]['analysis_state'])
        candidate['request_mode']='follow_up'
        scope=candidate['scopes'][0]
        scope['documentation_evidence']=[{'text':'Evidencia histórica del SLA'}]
        scope['criteria']['status']={'statement':'Estado CLOSED','origin':'user'}
        obj=O['OrchestratorService'].__new__(O['OrchestratorService'])
        obj.analysis_state_service=SimpleNamespace(resolve=Mock(return_value=candidate))
        proposed=plan(steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto',
            'user_fragment':current,'query':'Contar casos HIGH cerrados'}])
        normalize=load_code('orchestrator_service.py',{'normalize_user_fragment'})['normalize_user_fragment']
        from unittest.mock import patch
        with patch.dict(O,{'build_documentary_context':build_documentary_context,
                           'bind_analysis_criteria':bind_analysis_criteria,'normalize_user_fragment':normalize}):
            obj._prepare_sql_steps(current,proposed,ctx,{'cobalto':{'sql':{'configured':True}}})
        self.assertIsNone(proposed.steps[0].preparation_error)
        self.assertIn('HIGH',proposed.steps[0].query)
        self.assertIn('Incumplen SLA',proposed.steps[0].query)
        self.assertIn('CLOSED',proposed.steps[0].query)
        self.assertEqual(obj.analysis_state_service.resolve.call_args.args[0],current)

    def test_literal_fragment_validation_still_rejects_invented_rewrite(self):
        normalize=load_code('orchestrator_service.py',{'normalize_user_fragment'})['normalize_user_fragment']
        with self.assertRaisesRegex(ValueError,'fragmento literal'):
            normalize('Contar casos HIGH cerrados','¿Y cuántos de ellos están cerrados?')

    def sql_documentary_result_context(self):
        criteria={'population':{'statement':'Casos de soporte de Cobalto con prioridad HIGH','origin':'user'},
                  'sla_breach_rule':{'statement':'Incumplen SLA documentado','origin':'documentation'}}
        contract={'domain':'cobalto','entity':'support.cases','bindings':{
            key:{'criterion':copy.deepcopy(value),'binding':{'key':key,'conditions':[]}}
            for key,value in criteria.items()}}
        return {'turns':[{'question':'Cuenta casos HIGH que incumplen SLA', 'status':'success','evidence_sufficient':True,
            'analysis_state':{'scopes':[{'scope_id':'cases','domain':'cobalto','entity':'support.cases','criteria':criteria,
                'selection_contract':contract}], 'execute_scope_ids':['cases']},
            'plan':{'steps':[{'step_id':'doc','tool':'rag_search','domain':'cobalto'},
                {'step_id':'sql','tool':'sql_query','domain':'cobalto','analysis_scope_id':'cases','depends_on':['doc']}]},
            'executions':[{'step_id':'doc','tool':'rag_search','domain':'cobalto','status':'success','query':'Regla SLA'},
                {'step_id':'sql','tool':'sql_query','domain':'cobalto','status':'success','count':10}]}]}

    def test_documentary_sql_result_is_one_population_with_conjunctive_criteria(self):
        ctx=self.sql_documentary_result_context();before=copy.deepcopy(ctx)
        focus=P['build_recent_successful_focus'](ctx['turns'])
        self.assertEqual(len(focus['executions']),2)
        self.assertEqual(len(focus['result_populations']),1)
        population=focus['result_populations'][0]
        self.assertEqual(population['criteria_combination'],'all_of')
        self.assertEqual(set(population['criteria']),{'population','sla_breach_rule'})
        self.assertIn('HIGH',population['criteria']['population']['statement'])
        self.assertEqual(population['entity'],'support.cases')
        self.assertEqual(ctx,before)

    def test_explicit_reference_sends_whole_population_without_alternative_subsets(self):
        ctx=prepare(self.sql_documentary_result_context())
        question='¿Y cuántos de ellos están cerrados?'
        decision=ScopeReview(intent='change_selection',basis='explicit_reference',evidence_quote='de ellos',
            message='¿HIGH o incumplidos?',options=['HIGH cerrados','Incumplidos cerrados'])
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        facts,blocked=review_scope(client,'mock',question,ctx,{'cobalto':{'name':'Cobalto'}})
        self.assertIsNone(blocked)
        self.assertEqual(set(facts['referenced_selection']['criteria']),{'population','sla_breach_rule'})
        self.assertIsNone(facts['message'])
        self.assertEqual(facts['options'],[])

    def test_separate_monday_and_sql_results_remain_two_populations(self):
        ctx=self.sql_documentary_result_context();turn=ctx['turns'][0]
        turn['executions'].append({'step_id':'monday','tool':'monday_search','domain':'cobalto','status':'success',
                                  'applied_criteria':[{'column':'Prioridad','values':['Alta']}]})
        focus=P['build_recent_successful_focus'](ctx['turns'])
        self.assertEqual(len(focus['result_populations']),2)
        question='¿Cuántos de ellos están cerrados?'
        decision=ScopeReview(intent='unclear',basis='explicit_reference',evidence_quote='de ellos',
            message='¿Tareas o casos?',options=['Tareas','Casos'])
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        _,blocked=review_scope(client,'mock',question,prepare(ctx),{'cobalto':{'name':'Cobalto'}})
        self.assertEqual(blocked.status,'clarification_required')

    def test_focus_prefers_executed_contract_over_scope_summary(self):
        ctx=self.sql_documentary_result_context();turn=ctx['turns'][0]
        actual={'population':{'statement':'Prioridad HIGH ejecutada','origin':'user'},
                'sla_breach_rule':{'statement':'Incumplen SLA ejecutado','origin':'documentation'}}
        turn['executions'][1]['selection_contract']={'entity':'support.cases','bindings':{
            key:{'criterion':value} for key,value in actual.items()}}
        turn['analysis_state']['scopes'][0]['criteria']={'population':{'statement':'Resumen incorrecto'}}
        focus=P['build_recent_successful_focus'](ctx['turns'])
        self.assertEqual(focus['result_populations'][0]['criteria'],actual)

    def test_documentary_context_only_contains_actual_same_domain_dependencies(self):
        from backend.app.services.analysis_state_service import build_documentary_context
        proposed=plan(steps=[
            {'step_id':'doc','tool':'rag_search','domain':'cobalto','query':'Regla SLA HIGH'},
            {'step_id':'foreign','tool':'rag_search','domain':'atlas','query':'Facturas'},
            {'step_id':'unrelated','tool':'rag_search','domain':'cobalto','query':'Otra regla'},
            {'step_id':'bridge','tool':'sql_query','domain':'cobalto','depends_on':['doc','foreign']},
            {'step_id':'sql','tool':'sql_query','domain':'cobalto','depends_on':['bridge']},
        ])
        focus={'question':'¿Cuándo incumple el SLA?', 'executions':[
            {'tool':'rag_search','domain':'cobalto','documentary_query':'Comparación estricta del SLA'},
            {'tool':'rag_search','domain':'atlas','documentary_query':'Facturas'},
            {'tool':'monday_search','domain':'cobalto','documentary_query':'No es documental'},
        ]}
        doc=build_documentary_context(proposed.steps[-1],proposed,focus)
        self.assertEqual([d['step_id'] for d in doc['pending_dependencies']],['doc'])
        self.assertEqual(doc['recent_reference']['documentary_queries'],['Comparación estricta del SLA'])
        self.assertFalse(doc['is_retrieved_evidence'])
        self.assertNotIn('documentation_evidence',doc)

    def test_state_interpreter_and_reviewer_receive_pending_documentary_context(self):
        from backend.app.services.analysis_state_service import AnalysisStateService, AnalysisChange, AnalysisStateReview
        question='Aplica esa regla a los casos de soporte de Cobalto con prioridad HIGH. ¿Cuántos incumplen el SLA documentado?'
        change=AnalysisChange(mode='new',message=None,execute_scope_ids=['scope'],scopes=[{
            'scope_id':'scope','domain':'cobalto','entity':'support.cases','changes':[
                {'action':'set','key':key,'statement':statement,'origin':origin,'evidence_quote':question}
                for key,statement,origin in [
                    ('population','Casos de soporte de Cobalto','user'),
                    ('priority','Prioridad HIGH','user'),
                    ('sla_violation_rule','Incumplen el SLA documentado','documentation'),
                ]]}])
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[
            SimpleNamespace(output_parsed=change),SimpleNamespace(output_parsed=AnalysisStateReview(valid=True,errors=[])),
        ])))
        doc={'recent_reference':{'question':'¿Igualar el SLA es incumplir?','documentary_queries':['Regla de incumplimiento del SLA']},
             'pending_dependencies':[{'step_id':'doc','domain':'cobalto','query':'Regla SLA HIGH'}], 'is_retrieved_evidence':False}
        ctx={'turns':[],'documentary_context':doc};before=copy.deepcopy(ctx)
        state=AnalysisStateService(client,'mock').resolve(question,ctx,{'cobalto':{'sql':{'configured':True}}})
        calls=client.responses.parse.call_args_list
        self.assertEqual(json.loads(calls[0].kwargs['input'][1]['content'])['documentary_context'],doc)
        review_payload = next(message['content'] for message in calls[1].kwargs['input']
                              if message['role'] == 'user')
        self.assertEqual(json.loads(review_payload)['documentary_context'],doc)
        scope=state['scopes'][0]
        self.assertEqual(scope['criteria']['sla_violation_rule']['origin'],'documentation')
        self.assertNotIn('documentation_evidence',scope)
        self.assertNotIn('8',scope['criteria']['sla_violation_rule']['statement'])
        self.assertEqual(ctx,before)

    def test_orchestrator_passes_documentary_context_before_tools(self):
        from backend.app.services.analysis_state_service import build_documentary_context, bind_analysis_criteria
        question='Aplica esa regla a los casos de soporte de Cobalto con prioridad HIGH.'
        proposed=plan(steps=[{'step_id':'doc','tool':'rag_search','domain':'cobalto','query':'SLA HIGH'},
            {'step_id':'sql','tool':'sql_query','domain':'cobalto','user_fragment':question,'depends_on':['doc']}])
        candidate={'request_mode':'new','scopes':[{'scope_id':'scope','domain':'cobalto','entity':'support.cases','criteria':{
            'population':{'statement':'Casos de soporte','origin':'user'},
            'sla_violation_rule':{'statement':'Incumplen SLA documentado','origin':'documentation'}}}], 'execute_scope_ids':['scope']}
        ctx={'turns':[{'question':'¿Cuándo incumple el SLA?', 'status':'success','evidence_sufficient':True,
             'executions':[{'step_id':'previous_doc','tool':'rag_search','domain':'cobalto','status':'success','query':'Regla SLA'}]}]}
        obj=O['OrchestratorService'].__new__(O['OrchestratorService'])
        obj.analysis_state_service=SimpleNamespace(resolve=Mock(return_value=candidate))
        extra=load_code('orchestrator_service.py',{'normalize_user_fragment'})
        from unittest.mock import patch
        with patch.dict(O,{'build_documentary_context':build_documentary_context,'bind_analysis_criteria':bind_analysis_criteria,
                           'normalize_user_fragment':extra['normalize_user_fragment']}):
            result=obj._prepare_sql_steps(question,proposed,ctx,{'cobalto':{'sql':{'configured':True}}})
        doc=obj.analysis_state_service.resolve.call_args.args[1]['documentary_context']
        self.assertEqual(doc['pending_dependencies'][0]['step_id'],'doc')
        self.assertEqual(doc['recent_reference']['documentary_queries'],['Regla SLA'])
        self.assertIsNone(proposed.steps[1].preparation_error)
        self.assertEqual(result['execute_scope_ids'],['scope'])

    def test_pending_documentary_query_does_not_replace_retrieved_evidence(self):
        from backend.app.services.analysis_state_service import bind_analysis_criteria
        state={'scopes':[{'scope_id':'scope','domain':'cobalto','entity':'support.cases','criteria':{
            'sla_violation_rule':{'statement':'Incumplen SLA','origin':'documentation'}}}], 'execute_scope_ids':['scope'],
            'documentary_context':{'pending_dependencies':[{'step_id':'doc','query':'SLA HIGH'}]}}
        proposed=plan(steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto','analysis_scope_id':'scope'}])
        with self.assertRaisesRegex(ValueError,'requiere evidencia documental'):
            bind_analysis_criteria(proposed,state)

    def test_current_question_complete_change_is_autonomous_not_implicit(self):
        question='Volviendo a Monday, ¿cuántas tareas de Cobalto están en curso?'
        decision=ScopeReview(intent='change_selection',basis='current_question',evidence_quote=question,
            entity_quote='tareas',project_quote='Cobalto',source_quote='Monday',
            message='¿Conservar algún filtro?',options=['A','B'])
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        facts,blocked=review_scope(client,'mock',question,prepare(context()),{'cobalto':{'name':'Proyecto Cobalto'}})
        self.assertIsNone(blocked)
        self.assertEqual(facts['intent'],'new_request')
        self.assertIsNone(facts['message'])
        self.assertEqual(facts['options'],[])
        self.assertEqual(client.responses.parse.call_count,1)

    def test_incomplete_current_question_change_cannot_bypass_clarification(self):
        question='¿Y cuántas están en curso?'
        decision=ScopeReview(intent='change_selection',basis='current_question',evidence_quote=question)
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        _,blocked=review_scope(client,'mock',question,prepare(context()),{'cobalto':{'name':'Proyecto Cobalto'}})
        self.assertEqual(blocked.status,'clarification_required')

    def test_unsupported_entity_quote_cannot_authorize_autonomous_change(self):
        question='¿Cuántas de Cobalto están en curso?'
        decision=ScopeReview(intent='change_selection',basis='current_question',evidence_quote=question,
            entity_quote='tareas',project_quote='Cobalto')
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        _,blocked=review_scope(client,'mock',question,prepare(context()),{'cobalto':{'name':'Proyecto Cobalto'}})
        self.assertEqual(blocked.status,'clarification_required')

    def test_source_project_catalog_sent_and_autonomous_monday_allowed(self):
        question='Volviendo a Monday, ¿cuántas tareas de Cobalto están en curso?'
        decision=ScopeReview(intent='new_request',basis='current_question',evidence_quote=question,
            entity_quote='tareas',project_quote='Cobalto',source_quote='Monday')
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        ctx={'recent_successful_focus':{'executions':[{'tool':'sql_query'}]},'active_analysis':{'scopes':[]}}
        catalog={'cobalto':{'name':'Proyecto Cobalto'}}
        facts,blocked=review_scope(client,'mock',question,ctx,catalog)
        self.assertIsNone(blocked)
        payload=json.loads(client.responses.parse.call_args.kwargs['input'][1]['content'])
        self.assertEqual(payload['available_projects'],[{'id':'cobalto','name':'Proyecto Cobalto'}])
        self.assertIn('Monday',payload['available_sources'])
        self.assertEqual(facts['source_quote'],'Monday')
        self.assertEqual(client.responses.parse.call_count,1)

    def test_source_misidentified_as_project_gets_one_internal_retry(self):
        question='Volviendo a Monday, ¿cuántas tareas de Cobalto están en curso?'
        wrong=ScopeReview(intent='change_selection',basis='implicit',evidence_quote=question,
            entity_quote='tareas',project_quote='Monday',message='¿Conservar Cobalto?',options=['A','B'])
        right=wrong.model_copy(update={'intent':'new_request','basis':'current_question',
            'project_quote':'Cobalto','source_quote':'Monday','message':None,'options':[]})
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[SimpleNamespace(output_parsed=wrong),SimpleNamespace(output_parsed=right)])))
        facts,blocked=review_scope(client,'mock',question,prepare(context()),{'cobalto':{'name':'Proyecto Cobalto'}})
        self.assertIsNone(blocked)
        self.assertEqual(facts['project_quote'],'Cobalto')
        self.assertEqual(client.responses.parse.call_count,2)

    def test_invalid_project_after_retry_cannot_expose_invalid_choices(self):
        question='Volviendo a Monday, ¿cuántas tareas de Cobalto están en curso?'
        decision=ScopeReview(intent='new_request',basis='current_question',evidence_quote=question,
            entity_quote='tareas',project_quote='Monday',message='¿Conservar Cobalto?',options=['A','B'])
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        _,blocked=review_scope(client,'mock',question,prepare(context()),{'cobalto':{'name':'Proyecto Cobalto'}})
        self.assertEqual(client.responses.parse.call_count,2)
        self.assertEqual(blocked.status,'clarification_required')
        self.assertEqual(blocked.clarification_options,[])
        self.assertNotIn('conservar',blocked.message.lower())

    def test_real_filter_ambiguity_still_requires_choice_with_catalog(self):
        question='¿Y cuántas están en curso?'
        decision=ScopeReview(intent='change_selection',basis='implicit',evidence_quote=question,
            message='¿Conservar prioridad alta?',options=['Prioridad alta y En curso','Todas En curso'])
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        _,blocked=review_scope(client,'mock',question,prepare(context()),{'cobalto':{'name':'Proyecto Cobalto'}})
        self.assertEqual(blocked.status,'clarification_required')
        self.assertEqual(len(blocked.clarification_options),2)
        self.assertEqual(client.responses.parse.call_count,1)

    def test_sql_entity_descriptions_reach_planner_catalog(self):
        from backend.app.core.schema_registry import SCHEMA_REGISTRY
        module=load_code('project_catalog_service.py', {'ProjectCatalogService'}, {'SCHEMA_REGISTRY':SCHEMA_REGISTRY})
        service=module['ProjectCatalogService'].__new__(module['ProjectCatalogService'])
        sql=service._discover_sql_projects()['cobalto']
        self.assertTrue(any(e['table']=='support.cases' and e['description'] for e in sql['entities']))
        render=load_code('planner_service.py', {'build_project_catalog_prompt'})['build_project_catalog_prompt']
        text=render({'cobalto':{'name':'Cobalto','confluence':{'detected':True},'monday':{'detected':True},'sql':{'configured':True,**sql}}})
        self.assertIn('support.cases',text)
        self.assertIn(sql['entities'][0]['description'],text)
        self.assertIn('elementos/tareas del tablero',text)

    def test_autonomous_request_does_not_send_prior_monday_focus(self):
        ctx=context(); original=copy.deepcopy(ctx)
        obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock'
        current='Volviendo a los casos de soporte de Cobalto, ¿cuántos hay en total?'
        proposed=plan(steps=[{'step_id':'s1','tool':'sql_query','domain':'cobalto','query':'Contar casos de soporte'}])
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=proposed))))
        obj.get_monday_metadata_context=Mock()
        from unittest.mock import patch
        decision={'intent':'new_request','basis':'current_question'}
        with patch.dict(P,{'review_scope':lambda *a:(decision,None)}):
            result,metadata=obj.plan_with_metadata(current,catalog={},conversation_context=ctx)
        payload=json.loads(obj.client.responses.parse.call_args.kwargs['input'][1]['content'])
        self.assertEqual(payload['conversation_context']['turns'],[])
        self.assertNotIn('recent_successful_focus',payload['conversation_context'])
        self.assertEqual(payload['current_question'],current)
        self.assertEqual(ctx,original)
        obj.get_monday_metadata_context.assert_not_called()
        self.assertEqual(result.steps[0].tool,'sql_query')

    def test_none_then_specific_filters_survives_metadata_replanning(self):
        ctx=pending(); _,none_result=resolve_clarification_reply('ninguna',ctx,latest_pending(ctx)['id'],'none')
        ctx={'turns':ctx['turns']+[none_result]}
        current='Cuenta las tareas de Cobalto con prioridad media y estado En curso, sin mantener el filtro de prioridad alta.'
        obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock'
        requested_formats=[]
        def parse(**kwargs):
            requested_formats.append(kwargs['text_format'])
            payload=plan(steps=[{'step_id':'s1','tool':'monday_search','domain':'cobalto',
                'filters':[{'column_name':'Prioridad','requested_term':'media'},
                           {'column_name':'Estado','requested_term':'En curso'}]}],resolved_question=current).model_dump()
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(payload))
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        obj.get_monday_metadata_context=Mock(return_value={'cobalto':{'board_id':'b'}})
        catalog={'cobalto':{'monday':{'detected':True,'board_id':'b'}}}
        proposed,metadata=obj.plan_with_metadata(current,catalog=catalog,conversation_context=ctx)
        self.assertEqual(requested_formats,[PendingClarificationPlan,PendingClarificationPlan])
        self.assertEqual(proposed.resolved_question,current)
        self.assertEqual(proposed.steps[0].filters[0].requested_term,'media')
        service=orch(ctx,proposed)
        O['MondaySemanticContextService']=lambda:SimpleNamespace(get_project_context=lambda **kw:{'board_id':'b'})
        O['resolve_monday_plan_filters']=lambda **kw:{'status':'ready','can_execute':True}
        result=service.ask(current,'conversation-A',latest_pending(ctx)['id'])
        self.assertEqual(result['status'],'success')
        self.assertIsNone(result['pending_clarification'])
        self.assertEqual(service._execute_validated_plan.call_args.kwargs['question'],current)
        service._execute_validated_plan.assert_called_once()

    def test_pending_unknown_choice_can_still_request_clarification(self):
        proposed=PendingClarificationPlan(**plan('clarification_required',message='Indica qué selección quieres.',
            clarification_options=['Mantener prioridad alta','Quitar prioridad'],resolved_question='Contar tareas de Cobalto en curso; prioridad pendiente de aclarar.').model_dump())
        obj=orch(pending(),proposed)
        result=obj.ask('sí','conversation-A')
        self.assertEqual(result['status'],'clarification_required')
        obj._execute_validated_plan.assert_not_called()

    def test_http_response_exposes_options_and_accepts_reply_fields(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from backend.app.api.query import router
        app=FastAPI();app.include_router(router)
        result=pending()['turns'][-1]
        ask=Mock(return_value=result)
        app.state.orchestrator=SimpleNamespace(ask=ask)
        with TestClient(app) as client:
            response=client.post('/api/query',json={'question':'Elegir','conversation_id':'conversation-A',
                'clarification_id':'a1','clarification_option_id':'1'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['clarification']['options'][0]['id'],'1')
        self.assertNotIn('pending_clarification',response.json())
        self.assertEqual(ask.call_args.kwargs['clarification_id'],'a1')
        self.assertEqual(ask.call_args.kwargs['clarification_option_id'],'1')

    def test_http_stale_reply_has_friendly_409(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from backend.app.api.query import router
        app=FastAPI();app.include_router(router)
        app.state.orchestrator=SimpleNamespace(ask=Mock(side_effect=InvalidClarificationReply('La aclaración ya no está pendiente.')))
        with TestClient(app) as client:
            response=client.post('/api/query',json={'question':'Elegir','clarification_id':'anterior','clarification_option_id':'1'})
        self.assertEqual(response.status_code,409)
        self.assertEqual(response.json()['detail'],'La aclaración ya no está pendiente.')

    def test_structured_public_options_and_none_transition(self):
        ctx=pending(); current=latest_pending(ctx)
        payload=ctx['turns'][-1]['clarification']
        self.assertEqual(payload['id'],current['id'])
        self.assertEqual([x['id'] for x in payload['options']],['1','2'])
        question,result=resolve_clarification_reply('Ninguna de las anteriores',ctx,current['id'],'none')
        self.assertEqual(result['status'],'clarification_required')
        self.assertEqual(result['clarification']['stage'],'specify_filters')
        self.assertEqual(result['clarification']['options'],[])
        self.assertEqual(result['steps'],{})
        self.assertNotEqual(result['clarification']['id'],current['id'])
        self.assertEqual(result['pending_clarification']['original_question'],current['original_question'])
        self.assertEqual(result['analysis_state'],last_analysis(ctx))
        self.assertEqual(latest_pending(ctx)['options'],current['options'])
        QueryResponse.model_validate(result)

    def test_choice_is_mapped_without_model_interpretation(self):
        ctx=pending(); current=latest_pending(ctx)
        expected=current['options'][0]
        for value in ('1','opción 1','opcion 1','1.'):
            text,result=resolve_clarification_reply(value,ctx)
            self.assertEqual(text,expected)
            self.assertIsNone(result)
        text,result=resolve_clarification_reply('Mostrar opción',ctx,current['id'],'2')
        self.assertEqual(text,current['options'][1]);self.assertIsNone(result)

    def test_stale_or_invalid_options_are_rejected(self):
        ctx=pending(); current=latest_pending(ctx)
        for option_id in ('0','-1','3','99','otra'):
            with self.assertRaises(InvalidClarificationReply):
                resolve_clarification_reply('opción',ctx,current['id'],option_id)
        with self.assertRaises(InvalidClarificationReply):
            resolve_clarification_reply('opción',ctx,'otra-aclaracion','1')
        with self.assertRaises(InvalidClarificationReply):
            resolve_clarification_reply('opción',{'turns':[]},current['id'],'1')
        with self.assertRaises(InvalidClarificationReply):
            resolve_clarification_reply('opción',ctx,None,'1')
        _,next_result=resolve_clarification_reply('ninguna',ctx,current['id'],'none')
        new_ctx={'turns':[next_result]}
        with self.assertRaises(InvalidClarificationReply):
            resolve_clarification_reply('opción',new_ctx,current['id'],'1')
        with self.assertRaises(InvalidClarificationReply):
            resolve_clarification_reply('opción',new_ctx,next_result['clarification']['id'],'1')

    def test_none_does_not_call_planner_or_execute(self):
        ctx=pending(); obj=orch(ctx,plan())
        obj.planner.plan_with_metadata=Mock(side_effect=AssertionError('No planificar'))
        result=obj.ask('Ninguna de las anteriores','conversation-A',latest_pending(ctx)['id'],'none')
        self.assertEqual(result['clarification']['stage'],'specify_filters')
        obj._prepare_sql_steps.assert_not_called();obj._execute_validated_plan.assert_not_called()
        obj._remember_turn.assert_called_once()

    def test_custom_filters_keep_original_subject_and_are_not_numeric_choices(self):
        ctx=pending(); _,next_result=resolve_clarification_reply('ninguna',ctx,latest_pending(ctx)['id'],'none')
        new_ctx={'turns':[next_result]}
        text,result=resolve_clarification_reply('Prioridad media y estado En curso.',new_ctx,next_result['clarification']['id'])
        self.assertEqual(text,'Prioridad media y estado En curso.');self.assertIsNone(result)
        text,result=resolve_clarification_reply('2',new_ctx)
        self.assertEqual(text,'2');self.assertIsNone(result)

    def test_api_accepts_clarification(self):
        result=pending()['turns'][-1]
        self.assertEqual(QueryResponse.model_validate(result).status,'clarification_required')
        self.assertEqual(result['steps'],{})

    def test_pending_survives_history_window_without_mutation(self):
        ctx=context(); original=copy.deepcopy(ctx)
        for _ in range(6):
            ctx=pending(ctx)
            ctx['turns']=ctx['turns'][-4:]
        prepared=prepare(ctx)
        self.assertEqual(prepared['recent_successful_focus']['executions'][0]['applied_criteria'][0]['values'],['Alta'])
        self.assertEqual(latest_pending(ctx)['original_question'],'¿Y cuántas están en curso?')
        self.assertEqual(last_analysis(ctx), last_analysis(original))
        self.assertNotIn('pending_clarification',original['turns'][0])

    def test_no_queries_or_state_preparation_before_clarification(self):
        proposed=plan('clarification_required',message='Elige',clarification_options=['HIGH en curso','Todas en curso'])
        obj=orch(context(),proposed)
        result=obj.ask('¿Y cuántas están en curso?','conversation-A')
        self.assertEqual(result['status'],'clarification_required')
        obj._prepare_sql_steps.assert_not_called()
        obj._execute_validated_plan.assert_not_called()
        obj._remember_turn.assert_called_once()

    def test_ready_without_resolution_remains_pending(self):
        obj=orch(pending(),plan())
        result=obj.ask('sí','conversation-A')
        self.assertEqual(result['status'],'clarification_required')
        obj._execute_validated_plan.assert_not_called()

    def test_resolved_question_used_for_state_and_execution(self):
        full='Contar todas las tareas en curso de Cobalto en Monday, sin filtro de prioridad.'
        obj=orch(pending(),plan(resolved_question=full))
        result=obj.ask('todas','conversation-A')
        self.assertEqual(obj._prepare_sql_steps.call_args.args[0],full)
        self.assertEqual(obj._execute_validated_plan.call_args.kwargs['question'],full)
        self.assertEqual(result['question'],'todas')
        self.assertEqual(result['resolved_question'],full)
        self.assertIsNone(result['pending_clarification'])

    def test_clarification_skips_metadata_replanning(self):
        obj=P['PlannerService'].__new__(P['PlannerService'])
        obj.model='mock'
        response=SimpleNamespace(output_parsed=ScopeReview(intent='change_selection',basis='implicit',evidence_quote='¿Y cuántas?',message='Elige',options=['A','B']))
        parse=Mock(return_value=response)
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=parse))
        obj.get_monday_metadata_context=Mock(side_effect=AssertionError('No debe recuperar metadata'))
        result,metadata=obj.plan_with_metadata('¿Y cuántas?',catalog={},conversation_context=context())
        self.assertEqual(result.status,'clarification_required')
        self.assertEqual(metadata,{})
        self.assertEqual(parse.call_count,1)

    def test_persistence_roundtrip(self):
        saved=[]
        class Cursor:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def execute(self,sql,args):
                if 'INSERT INTO' in sql:saved.append(args)
            def fetchall(self):
                return [(SimpleNamespace(isoformat=lambda:'2026-10-22'),saved[-1][1])]
        class Connection(Cursor):
            def cursor(self):return Cursor()
        C['get_connection']=Connection
        result=pending()['turns'][-1]
        C['save_conversation_turn']('conversation-A',result)
        restored=C['load_conversation_context']('conversation-A')
        self.assertEqual(latest_pending(restored),result['pending_clarification'])
        self.assertEqual(saved[-1][0],'conversation-A')

    def test_confirmations_remain_distinct(self):
        step={'step_id':'s1','tool':'monday_search','domain':'cobalto',
              'filters':[{'column_name':'Estado','requested_term':'terminadas'}]}
        proposed=plan(steps=[step],resolved_question='Tareas terminadas de Cobalto en Monday.')
        obj=orch(pending(),proposed)
        O['MondaySemanticContextService']=lambda:SimpleNamespace(get_project_context=lambda **kw:{'board_id':'b'})
        O['resolve_monday_plan_filters']=lambda **kw:{'status':'clarification_required'}
        O['build_monday_pending_payload']=lambda **kw:{'query_plan':{'resolved_filters':[],'unresolved_filters':[{}]}}
        O['create_pending_query']=Mock(return_value='request-A')
        result=obj.ask('las terminadas','conversation-A')
        self.assertEqual(result['status'],'confirmation_required')
        self.assertEqual(result['request_id'],'request-A')
        self.assertIsNone(result['pending_clarification'])
        obj._execute_validated_plan.assert_not_called()

    def test_actual_monday_filters_and_empty_result(self):
        board={'description':'cobalto','columns':[
            {'id':'p','title':'Prioridad','type':'status','settings_str':json.dumps({'labels':{'1':'Alta','2':'Media'}})},
            {'id':'s','title':'Estado','type':'status','settings_str':json.dumps({'labels':{'1':'En curso','2':'No iniciado'}})},
        ],'items':[]}
        for i,(priority,status) in enumerate([(1,1),(1,1),(2,1),(1,2)]):
            board['items'].append({'id':str(i),'name':str(i),'column_values':[
                {'id':'p','type':'status','value':json.dumps({'index':priority}),'text':str(priority)},
                {'id':'s','type':'status','value':json.dumps({'index':status}),'text':str(status)},
            ]})
        M['get_board']=lambda board_id:copy.deepcopy(board)
        service=M['MondayService']()
        filters=[{'column_id':'p','label_ids':['1']},{'column_id':'s','label_ids':['1']}]
        result=service.search_by_column_filters('cobalto','b',filters)
        self.assertEqual(result['count'],2)
        step={'status':'success','tool':'monday_search','domain':'cobalto','result':result}
        text=append_scope('Son 2.',{'s1':step})
        self.assertIn('Prioridad: Alta',text);self.assertIn('Estado: En curso',text)
        all_states=service.search_by_column_filters('cobalto','b',filters[1:])
        self.assertEqual(all_states['count'],3)
        self.assertNotIn('Prioridad:',append_scope('Son 3.',{'s1':{**step,'result':all_states}}))
        board['items']=[]
        empty=service.search_by_column_filters('cobalto','b',filters)
        self.assertEqual(empty['count'],0)
        self.assertEqual(empty['applied_criteria'],result['applied_criteria'])

    def test_sql_scope_uses_executed_contract(self):
        binding={'criterion':{'statement':'Prioridad HIGH','origin':'user'},'binding':{'conditions':[{'kind':'column','column':'priority','operator':'eq','values':['HIGH']}]}}
        step={'status':'success','tool':'sql_query','domain':'cobalto','query':'prioridad LOW propuesta',
              'result':{'selection_contract':{'bindings':{'priority':binding}}}}
        text=append_scope('Hay 10.',{'s':step})
        self.assertIn('HIGH',text);self.assertNotIn('LOW',text)
        step['status']='failed'
        self.assertEqual(append_scope('No se completó.',{'s':step}),'No se completó.')

    def test_synthesis_gets_execution_scope(self):
        obj=S['SynthesisService'].__new__(S['SynthesisService'])
        result={'items':[], 'filters':[{'column_id':'p','label_ids':['1']}],
                'applied_criteria':[{'column':'Prioridad','values':['Alta']}], 'count':0}
        encoded,index=obj._build_evidence({'s':{'tool':'monday_search','status':'success','domain':'cobalto','result':result}})
        facts=json.loads(encoded)
        self.assertTrue(all(x['contexto_consultado']['criterios']==[{'Prioridad':['Alta']}] for x in facts))
        self.assertEqual(index['s_monday_empty']['execution_scope']['domain'],'cobalto')
        self.assertNotIn('column_id',encoded)
        self.assertNotIn('label_ids',encoded)

    def test_scope_review_blocks_implicit_change_even_if_it_has_no_message(self):
        decision=ScopeReview(intent='change_selection',basis='implicit',evidence_quote='cuántas están en curso')
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        facts,blocked=review_scope(client,'mock','¿Y cuántas están en curso?',prepare(context()))
        self.assertEqual(blocked.status,'clarification_required')
        self.assertEqual(blocked.steps,[])

    def test_scope_review_rejects_invented_de_esas(self):
        decision=ScopeReview(intent='change_selection',basis='explicit_reference',evidence_quote='de esas')
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        _,blocked=review_scope(client,'mock','¿Y cuántas están en curso?',prepare(context()))
        self.assertEqual(blocked.status,'clarification_required')

    def test_scope_review_allows_literal_explicit_reference(self):
        decision=ScopeReview(intent='change_selection',basis='explicit_reference',evidence_quote='de esas')
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        _,blocked=review_scope(client,'mock','¿Y cuántas de esas están en curso?',prepare(context()))
        self.assertIsNone(blocked)

    def test_new_request_requires_literal_entity_and_project(self):
        decision=ScopeReview(intent='new_request',basis='current_question',evidence_quote='cuántas están en curso')
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        _,blocked=review_scope(client,'mock','¿Y cuántas están en curso?',prepare(context()))
        self.assertEqual(blocked.status,'clarification_required')
        decision.entity_quote='tareas';decision.project_quote='Cobalto'
        decision.evidence_quote='tareas de Cobalto'
        _,blocked=review_scope(client,'mock','¿Cuántas tareas de Cobalto están en curso?',prepare(context()))
        self.assertIsNone(blocked)

    def test_scope_review_skips_first_question_and_pending_choice(self):
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=AssertionError('No llamar'))))
        self.assertEqual(review_scope(client,'mock','Primera pregunta',prepare({'turns':[]})),(None,None))
        self.assertEqual(review_scope(client,'mock','todas',prepare(pending())),(None,None))

    def test_monday_public_evidence_omits_technical_item_ids(self):
        obj=S['SynthesisService'].__new__(S['SynthesisService'])
        result={'board_id':'private-board','items':[{'id':'private-item','name':'Integración','status':'En curso',
            'column_values':[{'id':'private-column','value':'{label_id:110}'}]}],
            'filters':[{'column_id':'private-column','label_ids':['110']}],
            'applied_criteria':[{'column':'Prioridad','operator':'in','values':['Alta']}]}
        encoded,index=obj._build_evidence({'s':{'tool':'monday_search','status':'success','domain':'cobalto','result':result}})
        for word in ('private-board','private-item','private-column','label_id','column_values'):
            self.assertNotIn(word,encoded)
        self.assertEqual(index['s_monday_1']['data']['id'],'private-item')
        self.assertEqual(index['s_monday_1']['board_id'],'private-board')
        self.assertIn('Integración',encoded)

    def test_scope_format_has_one_separate_markdown_block(self):
        result={'applied_criteria':[{'column':'Prioridad','values':['Alta']}]}
        answer=append_scope('Hay **3 tareas**.',{'s':{'tool':'monday_search','status':'success','domain':'cobalto','result':result}})
        self.assertTrue(answer.startswith('Hay **3 tareas**.\n\n**Criterios aplicados**\n\n- '))
        self.assertEqual(answer.count('Criterios aplicados'),1)
        self.assertNotIn('Monday ·',answer)
        self.assertNotIn('Fuente/proyecto',answer)

    def test_sql_ambiguity_blocks_whole_plan_and_keeps_state(self):
        obj=orch(context(),plan())
        obj._prepare_sql_steps.side_effect=ScopeClarificationRequired('¿Qué población deseas consultar?')
        result=obj.ask('Aplica esa regla.','conversation-A')
        self.assertEqual(result['status'],'clarification_required')
        self.assertEqual(result['answer'],'¿Qué población deseas consultar?')
        self.assertEqual(result['analysis_state'],last_analysis(context()))
        obj._execute_validated_plan.assert_not_called()

    def test_new_question_replaces_pending_subject(self):
        proposed=plan('clarification_required',message='Indica el proyecto.',
            resolved_question='¿Cuál es el SLA de MEDIUM en la documentación de otro proyecto?')
        result=clarification_result('Ahora otra consulta.',proposed,pending(),prepare(pending()))
        self.assertEqual(result['pending_clarification']['original_question'],proposed.resolved_question)

    def test_scope_summary_retains_user_threshold_and_temporal_branches(self):
        duration={'start_column':'created_at','end_column':'closed_at','unit':'hours',
                  'finished_values':['CLOSED'],'running_values':['OPEN','IN_PROGRESS']}
        binding={'criterion':{'statement':'Incumplen SLA de 12 horas','origin':'user'},
                 'binding':{'conditions':[{'kind':'duration','duration':duration,'operator':'gt','values':['12']}]}}
        result={'selection_contract':{'bindings':{'sla':binding}}}
        text=append_scope('Hay 8.',{'s':{'status':'success','tool':'sql_query','domain':'cobalto','result':result}})
        for phrase in ('mayor que 12 horas','objetivo elegido por el usuario','CLOSED: desde creación hasta cierre','OPEN/IN_PROGRESS: desde creación hasta el momento de la consulta'):
            self.assertIn(phrase,text)

    def test_unrelated_pending_not_reused(self):
        ctx=context();ctx['turns'].append({'question':'Nueva consulta','status':'success','pending_clarification':None})
        self.assertIsNone(latest_pending(ctx))
        self.assertIsNone(latest_pending({'turns':[]}))


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    unittest.main(verbosity=2)
