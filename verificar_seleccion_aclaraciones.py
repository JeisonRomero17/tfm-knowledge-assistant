"""Regresión de elecciones explícitas. Servicios externos simulados.
Ejecutar desde prototype: python verificar_seleccion_aclaraciones.py
Incluye las pruebas anteriores de verificar_aclaraciones.py.
"""
import copy
import json
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from verificar_aclaraciones import (
    Tests as PreviousTests, P, O, plan, context, pending, prepare, orch,
    resolve_clarification_reply, latest_pending, clarification_result,
    InvalidClarificationReply,
)


def mixed_pending():
    ctx = context()
    ctx['turns'][0]['question'] = 'Tareas HIGH, casos totales y SLA HIGH de Cobalto'
    ctx['turns'][0]['executions'].extend([
        {'step_id':'sql','tool':'sql_query','domain':'cobalto','status':'success'},
        {'step_id':'doc','tool':'rag_search','domain':'cobalto','status':'success'},
    ])
    result = clarification_result('¿Cuántos de ellos están en curso?',
        plan('clarification_required',message='¿Casos o tareas?',
             clarification_options=['Casos de soporte registrados en curso',
                                    'Tareas de prioridad alta en curso']),
        ctx, prepare(ctx))
    ctx['turns'].append(result)
    return ctx


class SelectionTests(unittest.TestCase):
    def test_selected_option_is_explicit_context_and_not_only_label(self):
        for text, option_id in [('rótulo recibido','2'),('2',None),
                                ('opción 2',None),('Tareas de prioridad alta en curso',None)]:
            with self.subTest(text=text):
                ctx=mixed_pending(); before=copy.deepcopy(ctx['turns'])
                ident=latest_pending(ctx)['id'] if option_id else None
                label,immediate=resolve_clarification_reply(text,ctx,ident,option_id)
                self.assertIsNone(immediate)
                self.assertEqual(label,'Tareas de prioridad alta en curso')
                selection=ctx['clarification_selection']
                self.assertEqual(selection['option_id'],'2')
                self.assertEqual(selection['original_question'],'¿Cuántos de ellos están en curso?')
                self.assertEqual(selection['selected_label'],label)
                self.assertEqual(ctx['turns'],before)

    def test_selection_survives_initial_planning_and_metadata_replanning(self):
        ctx=mixed_pending()
        question,_=resolve_clarification_reply('2',ctx)
        full='Cuenta las tareas HIGH de Cobalto en curso en Monday.'
        calls=[]
        obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock'
        def parse(**kwargs):
            snapshot=copy.deepcopy(kwargs);calls.append(snapshot)
            payload=json.loads(kwargs['input'][-1]['content'])
            choice=payload['conversation_context'].get('clarification_selection')
            # Replay the observed failure when the explicit choice is missing.
            if not choice:
                return SimpleNamespace(output_parsed=plan('clarification_required',
                    resolved_question=question,message='¿Tareas o casos?',
                    clarification_options=['Tareas','Casos']))
            self.assertEqual(choice['selected_label'],'Tareas de prioridad alta en curso')
            self.assertIn('ELECCIÓN EXPLÍCITA VALIDADA',kwargs['input'][0]['content'])
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(plan(
                resolved_question=full,steps=[dict(step_id='m',tool='monday_search',domain='cobalto',
                filters=[dict(column_name='Prioridad',requested_term='alta'),
                         dict(column_name='Estado',requested_term='en curso')])]).model_dump()))
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        obj.get_monday_metadata_context=Mock(return_value={'cobalto':{'board_id':'b'}})
        proposed,_=obj.plan_with_metadata(question,{'cobalto':{'monday':{'detected':True,'board_id':'b'}}},ctx)
        self.assertEqual(proposed.status,'ready')
        self.assertEqual(len(calls),2)
        self.assertTrue(all('clarification_selection' in json.loads(c['input'][-1]['content'])['conversation_context'] for c in calls))
        self.assertEqual(proposed.resolved_question,full)
        self.assertEqual([s.tool for s in proposed.steps],['monday_search'])
        self.assertEqual(len(proposed.steps[0].filters),2)

    def test_sql_option_reaches_planner_without_inventing_monday_filters(self):
        ctx=mixed_pending();question,_=resolve_clarification_reply('1',ctx)
        obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock'
        full='Cuenta los casos de soporte de Cobalto en curso.'
        proposed=plan(resolved_question=full,steps=[dict(step_id='sql',tool='sql_query',
            domain='cobalto',user_fragment=full,query=full)])
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=proposed))))
        obj.get_monday_metadata_context=Mock()
        actual,_=obj.plan_with_metadata(question,{},ctx)
        payload=json.loads(obj.client.responses.parse.call_args.kwargs['input'][-1]['content'])
        self.assertEqual(payload['conversation_context']['clarification_selection']['option_id'],'1')
        self.assertEqual(actual.steps[0].tool,'sql_query')
        self.assertEqual(actual.steps[0].filters,[])
        obj.get_monday_metadata_context.assert_not_called()

    def test_choice_reaches_orchestrator_planner_and_execution_uses_resolved_question(self):
        ctx=mixed_pending();full='Cuenta las tareas HIGH de Cobalto en curso en Monday.'
        proposed=plan(resolved_question=full)
        obj=orch(ctx,proposed)
        def planner(question,**kwargs):
            selected=kwargs['conversation_context']['clarification_selection']
            self.assertEqual(selected['option_id'],'2')
            return proposed,{}
        obj.planner.plan_with_metadata=Mock(side_effect=planner)
        result=obj.ask('Tareas de prioridad alta en curso','conversation',latest_pending(ctx)['id'],'2')
        self.assertEqual(result['status'],'success')
        self.assertIsNone(result['pending_clarification'])
        self.assertEqual(obj._execute_validated_plan.call_args.kwargs['question'],full)
        self.assertNotIn('clarification_selection',result)

    def test_no_selection_leaks_to_next_request_or_free_text(self):
        ctx=mixed_pending();resolve_clarification_reply('2',ctx)
        resolve_clarification_reply('Ahora cambia la prioridad a media',ctx)
        self.assertNotIn('clarification_selection',ctx)
        ctx['clarification_selection']={'option_id':'2'}
        ctx['turns'].append({'question':'resultado','status':'success','pending_clarification':None})
        resolve_clarification_reply('Una nueva consulta',ctx)
        self.assertNotIn('clarification_selection',ctx)

    def test_none_discards_selection_and_specific_filters_remain_free_text(self):
        ctx=mixed_pending();resolve_clarification_reply('2',ctx)
        _,result=resolve_clarification_reply('ninguna',ctx)
        self.assertNotIn('clarification_selection',ctx)
        self.assertEqual(result['clarification']['stage'],'specify_filters')
        ctx['turns'].append(result)
        text='Cuenta tareas de Cobalto con prioridad media y estado En curso.'
        question,immediate=resolve_clarification_reply(text,ctx,result['clarification']['id'])
        self.assertEqual(question,text);self.assertIsNone(immediate)
        self.assertNotIn('clarification_selection',ctx)

    def test_stale_selection_and_noncanonical_ids_still_rejected(self):
        for ident,option_id in [('stale','2'),(None,'2'),('current','0'),('current','02'),('current','3')]:
            ctx=mixed_pending()
            if ident=='current':ident=latest_pending(ctx)['id']
            with self.subTest(option=option_id),self.assertRaises(InvalidClarificationReply):
                resolve_clarification_reply('Tareas',ctx,ident,option_id)
            self.assertNotIn('clarification_selection',ctx)

    def test_ambiguous_free_text_does_not_become_explicit_option(self):
        ctx=mixed_pending()
        for text in ['ambas','sí','las de antes','tareas de prioridad alta en curso pero sin prioridad']:
            question,immediate=resolve_clarification_reply(text,ctx)
            self.assertEqual(question,text);self.assertIsNone(immediate)
            self.assertNotIn('clarification_selection',ctx)

    def test_different_missing_information_is_not_forced_ready(self):
        ctx=mixed_pending();question,_=resolve_clarification_reply('2',ctx)
        obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock'
        missing=plan('clarification_required',resolved_question=question,
            message='¿Qué fecha límite quieres aplicar?',clarification_options=[])
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=missing))))
        obj.get_monday_metadata_context=Mock()
        actual,_=obj.plan_with_metadata(question,{},ctx)
        self.assertEqual(actual.status,'clarification_required');self.assertEqual(actual.steps,[])
        obj.get_monday_metadata_context.assert_not_called()

    def test_sql_removal_cleans_contract_without_mutating_previous_state(self):
        from backend.app.services.analysis_state_service import AnalysisChange,merge_analysis_change
        population={'statement':'Casos de soporte de Cobalto.','origin':'user'}
        priority={'statement':'Prioridad HIGH','origin':'user'}
        previous={'scopes':[dict(scope_id='scope',domain='cobalto',entity='support.cases',
            criteria={'population':population,'priority':priority},
            selection_contract=dict(domain='cobalto',entity='support.cases',version=1,bindings={
                k:{'criterion':v,'binding':{'key':k,'conditions':[]}} for k,v in
                [('population',population),('priority',priority)]}))]}
        before=copy.deepcopy(previous);question='Quita el filtro de prioridad.'
        change=AnalysisChange(mode='follow_up',message=None,execute_scope_ids=['scope'],
            scopes=[dict(scope_id='scope',domain='cobalto',entity='support.cases',
                         changes=[dict(action='remove',key='priority',statement=None,origin='user',evidence_quote=question)])])
        current=merge_analysis_change(previous,change,question,{'cobalto':{'sql':{'configured':True}}})
        self.assertEqual(set(current['scopes'][0]['selection_contract']['bindings']),{'population'})
        self.assertEqual(set(current['scopes'][0]['criteria']),{'population'})
        self.assertEqual(previous,before)


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    unittest.main(verbosity=2)
