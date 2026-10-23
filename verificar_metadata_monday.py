"""Regresión de metadata técnica diferida. No llama servicios externos.
Ejecutar: python verificar_metadata_monday.py
Incluye los 72 casos anteriores.
"""
import copy
import json
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from verificar_seleccion_aclaraciones import PreviousTests, SelectionTests, mixed_pending
from verificar_aclaraciones import P, plan, resolve_clarification_reply

QUESTION = ('¿Cuántas tareas de prioridad alta tiene el proyecto Cobalto, '
            'cuántos casos de soporte tiene registrados y cuál es el SLA '
            'objetivo para los casos HIGH según su documentación?')
CATALOG = {
    'cobalto':{'name':'Cobalto','monday':{'detected':True,'board_id':'18433805069'}},
    'atlas':{'name':'Atlas','monday':{'detected':True,'board_id':'otro'}},
}
TECHNICAL = plan('clarification_required',
    message='Necesito la columna exacta de prioridad o metadata del tablero.',
    clarification_options=['Indica la columna de prioridad.',
                           'Comparte la metadata del tablero.',
                           'Omitir Monday y consultar SQL y documentación.'])
METADATA = {'cobalto':{'board_id':'18433805069','columns':[
    {'id':'priority','title':'Prioridad','type':'status','labels':[{'id':'1','name':'Alta'}]}]}}


def composite():
    return plan(steps=[
        dict(step_id='m',tool='monday_search',domain='cobalto',
             filters=[dict(column_name='Prioridad',requested_term='alta')]),
        dict(step_id='sql',tool='sql_query',domain='cobalto',
             user_fragment='cuántos casos de soporte tiene registrados',query='Contar casos'),
        dict(step_id='doc',tool='rag_search',domain='cobalto',query='SLA HIGH'),
    ])


def service(initial,decision='fetch_monday_metadata',projects=None,final=None):
    calls=[]
    obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock'
    def parse(**kwargs):
        calls.append(copy.deepcopy(kwargs))
        if len(calls)==1:
            return SimpleNamespace(output_parsed=initial)
        if len(calls)==2:
            result=P['MondayMetadataReview'](
                decision=decision,projects=['cobalto'] if projects is None else projects)
            return SimpleNamespace(output_parsed=result)
        return SimpleNamespace(output_parsed=final or composite())
    obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
    obj.get_monday_metadata_context=Mock(return_value=copy.deepcopy(METADATA))
    return obj,calls


class MetadataTests(unittest.TestCase):
    def test_recorded_technical_clarification_fetches_only_cobalto_and_keeps_three_sources(self):
        obj,calls=service(TECHNICAL)
        result,metadata=obj.plan_with_metadata(QUESTION,copy.deepcopy(CATALOG),{'turns':[]})
        self.assertEqual(result.status,'ready')
        self.assertEqual([s.tool for s in result.steps],['monday_search','sql_query','rag_search'])
        self.assertEqual(len(calls),3)
        self.assertEqual(set(obj.get_monday_metadata_context.call_args.args[0]),{'cobalto'})
        self.assertEqual(metadata,METADATA)
        self.assertEqual(json.loads(calls[0]['input'][-1]['content'])['current_question'],QUESTION)
        self.assertEqual(json.loads(calls[2]['input'][-1]['content'])['current_question'],QUESTION)
        self.assertEqual(result.steps[0].filters[0].requested_term,'alta')
        self.assertEqual(result.steps[1].filters,[])
        self.assertIn('Prioridad',calls[2]['input'][0]['content'])
        self.assertIn('Alta',calls[2]['input'][0]['content'])

    def test_scope_ambiguity_is_not_treated_as_technical_metadata(self):
        ambiguous=plan('clarification_required',message='¿Qué proyecto?',
                       clarification_options=['Cobalto','Atlas'])
        obj,calls=service(ambiguous,'user_clarification',[])
        result,_=obj.plan_with_metadata('¿Cuántas tareas hay?',CATALOG,{'turns':[]})
        self.assertEqual(result,ambiguous)
        obj.get_monday_metadata_context.assert_not_called()
        self.assertEqual(len(calls),2)

    def test_mixed_scope_and_metadata_need_still_requires_user_choice(self):
        ambiguous=plan('clarification_required',message='¿Tareas o casos? También falta metadata.',
                       clarification_options=['Tareas','Casos'])
        obj,_=service(ambiguous,'user_clarification',[])
        result,_=obj.plan_with_metadata('¿Cuántos de ellos?',CATALOG,{'turns':[]})
        self.assertEqual(result.status,'clarification_required')
        obj.get_monday_metadata_context.assert_not_called()

    def test_invalid_project_cannot_trigger_any_board_fetch(self):
        for projects in [['desconocido'],['cobalto','desconocido'],['cobalto','cobalto'],[]]:
            with self.subTest(projects=projects):
                obj,calls=service(TECHNICAL,projects=projects)
                result,_=obj.plan_with_metadata(QUESTION,CATALOG,{'turns':[]})
                self.assertEqual(result,TECHNICAL)
                obj.get_monday_metadata_context.assert_not_called()

    def test_no_monday_board_does_not_run_reviewer_or_metadata_fetch(self):
        for catalog in [{},{'cobalto':{'monday':{'detected':True}}}]:
            obj,calls=service(TECHNICAL)
            result,_=obj.plan_with_metadata(QUESTION,catalog,{'turns':[]})
            self.assertEqual(result,TECHNICAL)
            self.assertEqual(len(calls),1)
            obj.get_monday_metadata_context.assert_not_called()

    def test_review_failure_preserves_clarification_without_execution(self):
        obj,calls=service(TECHNICAL)
        obj.client.responses.parse=Mock(side_effect=[
            SimpleNamespace(output_parsed=TECHNICAL),RuntimeError('fallo simulado')])
        result,_=obj.plan_with_metadata(QUESTION,CATALOG,{'turns':[]})
        self.assertEqual(result,TECHNICAL)
        obj.get_monday_metadata_context.assert_not_called()

    def test_replanning_can_still_require_a_different_real_clarification(self):
        new=plan('clarification_required',message='Hay dos columnas posibles de prioridad.',
                 clarification_options=['Prioridad comercial','Prioridad técnica'])
        obj,calls=service(TECHNICAL,final=new)
        result,_=obj.plan_with_metadata(QUESTION,CATALOG,{'turns':[]})
        self.assertEqual(result,new)
        self.assertEqual(len(calls),3)
        self.assertEqual(obj.get_monday_metadata_context.call_count,1)

    def test_selected_option_survives_technical_metadata_recovery(self):
        ctx=mixed_pending();question,_=resolve_clarification_reply('2',ctx)
        full='Cuenta las tareas de Cobalto de prioridad alta y en curso.'
        final=composite();final.steps=final.steps[:1];final.resolved_question=full
        initial=TECHNICAL.model_copy(update={'resolved_question':question})
        obj,calls=service(initial,final=final)
        result,_=obj.plan_with_metadata(question,CATALOG,ctx)
        self.assertEqual(result.status,'ready')
        for i in [0,2]:
            data=json.loads(calls[i]['input'][-1]['content'])
            self.assertEqual(data['conversation_context']['clarification_selection']['option_id'],'2')
            self.assertIn('ELECCIÓN EXPLÍCITA VALIDADA',calls[i]['input'][0]['content'])
        self.assertEqual(result.resolved_question,full)

    def test_scope_review_prompt_defines_metadata_only_not_user_ambiguity(self):
        obj,calls=service(TECHNICAL)
        obj.plan_with_metadata(QUESTION,CATALOG,{'turns':[]})
        self.assertGreaterEqual(len(calls),2)
        review_input=calls[1]['input']
        self.assertIn('user_clarification',review_input[0]['content'])
        self.assertIn('fetch_monday_metadata',review_input[0]['content'])
        data=json.loads(review_input[-1]['content'])
        self.assertEqual(data['current_question'],QUESTION)
        self.assertEqual(set(data['available_monday_projects']),{'cobalto','atlas'})
        self.assertNotIn('steps_to_execute',data)

    def test_empty_metadata_fails_internally_without_requesting_other_boards(self):
        obj,calls=service(TECHNICAL)
        obj.get_monday_metadata_context.return_value={}
        with self.assertRaisesRegex(ValueError,'metadata Monday'):
            obj.plan_with_metadata(QUESTION,CATALOG,{'turns':[]})
        self.assertEqual(len(calls),2)
        self.assertEqual(obj.get_monday_metadata_context.call_count,1)
        self.assertEqual(set(obj.get_monday_metadata_context.call_args.args[0]),{'cobalto'})

    def test_metadata_service_error_does_not_replan_or_execute(self):
        obj,calls=service(TECHNICAL)
        obj.get_monday_metadata_context.side_effect=RuntimeError('Monday no disponible')
        with self.assertRaisesRegex(RuntimeError,'Monday no disponible'):
            obj.plan_with_metadata(QUESTION,CATALOG,{'turns':[]})
        self.assertEqual(len(calls),2)
        self.assertEqual(obj.get_monday_metadata_context.call_count,1)

    def test_repeated_technical_clarification_does_not_create_retry_loop(self):
        obj,calls=service(TECHNICAL,final=TECHNICAL)
        result,_=obj.plan_with_metadata(QUESTION,CATALOG,{'turns':[]})
        self.assertEqual(result,TECHNICAL)
        self.assertEqual(len(calls),3)
        self.assertEqual(obj.get_monday_metadata_context.call_count,1)

    def test_sql_or_documentary_clarifications_do_not_fetch_monday_metadata(self):
        for question in ['¿Qué casos debo contar?', '¿Cuál documento de SLA quieres usar?']:
            obj,calls=service(plan('clarification_required',message=question),
                              'user_clarification',[])
            result,_=obj.plan_with_metadata(question,CATALOG,{'turns':[]})
            self.assertEqual(result.status,'clarification_required')
            self.assertEqual(result.steps,[])
            obj.get_monday_metadata_context.assert_not_called()

    def test_recovery_preserves_original_context_and_metadata_schema_is_internal(self):
        ctx={'turns':[]};before=copy.deepcopy(ctx)
        obj,calls=service(TECHNICAL)
        result,metadata=obj.plan_with_metadata(QUESTION,CATALOG,ctx)
        self.assertEqual(ctx,before)
        self.assertEqual(calls[1]['text_format'],P['MondayMetadataReview'])
        self.assertEqual(calls[0]['text_format'],calls[2]['text_format'])
        self.assertNotIn('fetch_monday_metadata',result.model_dump_json())


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    unittest.main(verbosity=2)
