"""Regresión acumulada con servicios externos simulados. Ejecutar este archivo."""
import copy
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from verificar_metadata_monday import PreviousTests, SelectionTests, MetadataTests
from verificar_aclaraciones import S, O, plan, SynthesisGeneration, QueryResponse


def generation(ids, sufficient=True, answer='Tareas encontradas.', claims=()):
    # Toda cifra de answer declara su procedencia (contrato value_claims).
    return SimpleNamespace(output_parsed=SynthesisGeneration(
        answer=answer, used_evidence_ids=ids, evidence_sufficient=sufficient,
        value_claims=list(claims)))


def claim(text, evidence_id, field):
    return {'text': text, 'source': 'evidence_value',
            'reference': {'evidence_id': evidence_id, 'field': field}}


def monday(n=5):
    return {'step_1': {'step_id':'step_1','tool':'monday_search',
        'status':'success','domain':'cobalto','result':{
            'board_id':'board','count':n,'project':'cobalto',
            'items':[{'id':str(i),'name':f'Tarea {i}','url':f'https://example.com/{i}'}
                     for i in range(n)]}}}


def service(*responses):
    obj=S['SynthesisService'].__new__(S['SynthesisService'])
    obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=responses)))
    return obj


class SynthesisEvidenceTests(unittest.TestCase):
    def test_query_endpoint_returns_structured_failure_instead_of_http_500(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from backend.app.api.query import router
        obj=O['OrchestratorService'].__new__(O['OrchestratorService'])
        obj._build_dependency_context=Mock(return_value=None)
        obj._execute_step_safely=Mock(return_value={
            'status':'success','result':monday()['step_1']['result'],'error':None})
        obj.synthesis_service=service(generation(['step_1']),generation(['step_1']))
        proposed=plan(steps=[{'step_id':'step_1','tool':'monday_search','domain':'cobalto'}])
        app=FastAPI();app.include_router(router)
        app.state.orchestrator=SimpleNamespace(ask=lambda question,**kwargs:
            obj._execute_validated_plan(question,proposed,{},
                {'valid':True},{},time.perf_counter()))
        with TestClient(app) as client:
            response=client.post('/api/query',json={'question':'Cuenta tareas',
                                                  'conversation_id':'conversation-test'})
        self.assertEqual(response.status_code,200)
        result=response.json()
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['conversation_id'],'conversation-test')
        self.assertEqual(result['error']['type'],'synthesis_validation_error')
        self.assertIsNone(result['answer'])
        self.assertEqual(result['sources'],[])
        self.assertNotIn('step_1',str(result))

    def test_mixed_sources_remain_separate_after_retry(self):
        facts=monday(1)
        facts['sql']={'tool':'sql_query','status':'success','domain':'cobalto',
            'result':{'rows':[{'count':40}],'tables':['support.cases'],
                      'returned_row_count':1,'total_row_count':1,'truncated':False}}
        facts['doc']={'tool':'rag_search','status':'success','domain':'cobalto',
            'result':[{'text':'HIGH: 8 horas','page_title':'SLA',
                       'web_url':'https://example.com/sla','chunk_id':'chunk-1'}]}
        answer='1 tarea, 40 casos y SLA HIGH de 8 horas.'
        claims=[claim('1','step_1_monday_1','result_summary.total_count'),
                claim('40','sql_sql','count'), claim('8','doc_rag_1','text')]
        obj=service(generation(['step_1','sql','doc'],answer=answer),
            generation(['step_1_monday_1','sql_sql','doc_rag_1'],answer=answer,claims=claims))
        result=obj.synthesize('Tareas, casos y SLA',facts)
        self.assertEqual({s.source for s in result.sources},{'monday','postgresql','confluence'})
        self.assertEqual(len(result.sources),3)

    def test_failed_tool_id_cannot_become_content_evidence(self):
        facts=monday(1)
        facts['bad']={'tool':'sql_query','status':'failed','error':{'type':'timeout'}}
        obj=service(generation(['bad']),generation(['bad']))
        with self.assertRaises(ValueError):
            obj.synthesize('Cuenta',facts)
        self.assertEqual(obj.client.responses.parse.call_count,2)

    def test_unrelated_first_call_exception_is_not_retried(self):
        obj=service(RuntimeError('Fallo de red'))
        with self.assertRaisesRegex(RuntimeError,'Fallo de red'):
            obj.synthesize('Cuenta',monday())
        self.assertEqual(obj.client.responses.parse.call_count,1)

    def test_repaired_orchestrator_executes_data_query_only_once(self):
        obj=O['OrchestratorService'].__new__(O['OrchestratorService'])
        obj._build_dependency_context=Mock(return_value=None)
        obj._execute_step_safely=Mock(return_value={
            'status':'success','result':monday()['step_1']['result'],'error':None})
        obj.synthesis_service=service(generation(['step_1']),generation(['step_1_monday_1']))
        proposed=plan(steps=[{'step_id':'step_1','tool':'monday_search','domain':'cobalto'}])
        result=obj._execute_validated_plan('Cuenta tareas',proposed,{},
            {'valid':True},{},time.perf_counter())
        self.assertEqual(result['status'],'success')
        self.assertEqual(obj._execute_step_safely.call_count,1)
        self.assertEqual(obj.synthesis_service.client.responses.parse.call_count,2)
        QueryResponse.model_validate(result)

    def test_retry_cannot_evade_validation_with_empty_sufficient_citations(self):
        obj=service(generation(['step_1']),generation([]))
        with self.assertRaises(ValueError):
            obj.synthesize('Cuenta',monday())
        self.assertEqual(obj.client.responses.parse.call_count,2)

    def test_missing_sufficient_citations_are_repaired(self):
        obj=service(generation([]),generation(['step_1_monday_1']))
        self.assertEqual(len(obj.synthesize('Cuenta',monday()).sources),1)
        self.assertEqual(obj.client.responses.parse.call_count,2)

    def test_retry_can_report_insufficiency_without_invented_citations(self):
        obj=service(generation(['inventado']),generation([],False,'No hay evidencia suficiente.'))
        result=obj.synthesize('Otra entidad',monday())
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.sources,[])

    def test_repaired_sources_include_only_actually_cited_monday_item(self):
        obj=service(generation(['step_1']),generation(['step_1_monday_3']))
        result=obj.synthesize('Una tarea',monday())
        self.assertEqual(len(result.sources),1)
        self.assertEqual(result.sources[0].reference,'https://example.com/2')

    def test_recorded_step_id_retries_with_same_facts_and_real_ids(self):
        ids=[f'step_1_monday_{i}' for i in range(1,6)]
        obj=service(generation(['step_1']),generation(ids))
        facts=monday(); before=copy.deepcopy(facts)
        result=obj.synthesize('Cuenta todas las tareas.',facts)
        self.assertEqual(len(result.sources),5)
        self.assertEqual(facts,before)
        calls=obj.client.responses.parse.call_args_list
        self.assertEqual(len(calls),2)
        retry=str(calls[1].kwargs)
        for evidence_id in ids:
            self.assertIn(evidence_id,retry)
        self.assertIn('Cuenta todas las tareas.',retry)
        self.assertIn('Tarea 0',retry)
        self.assertEqual(calls[0].kwargs['text_format'],calls[1].kwargs['text_format'])

    def test_valid_first_generation_is_not_retried(self):
        obj=service(generation(['step_1_monday_1']))
        self.assertEqual(len(obj.synthesize('Cuenta',monday()).sources),1)
        self.assertEqual(obj.client.responses.parse.call_count,1)

    def test_unknown_ids_remain_rejected_after_one_retry(self):
        obj=service(generation(['step_1']),generation(['inventado']))
        with self.assertRaises(ValueError):
            obj.synthesize('Cuenta',monday())
        self.assertEqual(obj.client.responses.parse.call_count,2)

    def test_mixed_valid_invalid_ids_are_not_silently_filtered(self):
        obj=service(generation(['step_1_monday_1','inventado']),generation(['step_1']))
        with self.assertRaises(ValueError):
            obj.synthesize('Cuenta',monday())
        self.assertEqual(obj.client.responses.parse.call_count,2)

    def test_empty_monday_evidence_can_still_support_zero(self):
        obj=service(generation(['step_1_monday_empty'],answer='0 tareas.',
            claims=[claim('0','step_1_monday_empty','result_summary.total_count')]))
        result=obj.synthesize('Cuenta',monday(0))
        self.assertTrue(result.evidence_sufficient)
        self.assertEqual(result.answer.splitlines()[0],'0 tareas.')
        self.assertEqual(obj.client.responses.parse.call_count,1)

    def test_documentary_insufficiency_without_citations_keeps_semantics(self):
        obj=service(generation([],False,'No hay evidencia suficiente.'))
        result=obj.synthesize('ULTRA',{'doc':{'tool':'rag_search','status':'success','result':[]}})
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.sources,[])
        self.assertEqual(obj.client.responses.parse.call_count,1)

    def test_retry_exception_becomes_controlled_synthesis_error(self):
        error_type=S.get('SynthesisEvidenceError',ValueError)
        obj=service(generation(['step_1']),RuntimeError('secreto proveedor'))
        with self.assertRaises(error_type) as caught:
            obj.synthesize('Cuenta',monday())
        self.assertNotIn('secreto proveedor',str(caught.exception))
        self.assertEqual(obj.client.responses.parse.call_count,2)

    def test_orchestrator_returns_failed_not_uncaught_and_queries_once(self):
        obj=O['OrchestratorService'].__new__(O['OrchestratorService'])
        obj._build_dependency_context=Mock(return_value=None)
        obj._execute_step_safely=Mock(return_value={
            'status':'success','result':monday()['step_1']['result'],'error':None})
        obj.synthesis_service=service(generation(['step_1']),generation(['step_1']))
        proposed=plan(steps=[{'step_id':'step_1','tool':'monday_search','domain':'cobalto'}])
        result=obj._execute_validated_plan('Cuenta tareas',proposed,{},
            {'valid':True},{},time.perf_counter())
        self.assertEqual(result['status'],'failed')
        self.assertIsNone(result['answer'])
        self.assertEqual(result['sources'],[])
        self.assertEqual(result['error']['type'],'synthesis_validation_error')
        self.assertNotIn('step_1',result['error']['message'])
        self.assertEqual(result['steps']['step_1']['status'],'success')
        self.assertEqual(obj._execute_step_safely.call_count,1)
        QueryResponse.model_validate(result)


if __name__=='__main__':
    unittest.main(verbosity=2)
