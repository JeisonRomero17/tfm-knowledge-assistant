"""Regresión acumulada: campos de salida y límites nunca se convierten en WHERE."""
import copy
import importlib
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from verificar_revision_presentacion import (PreviousTests, SelectionTests, MetadataTests,
    SynthesisEvidenceTests, ClarifiedSQLTests, FragmentCaseTests, SQLLimitTests,
    SelectionPreservationTests, PresentationReviewTests)
from verificar_limites_sql import SCHEMA, query, sql_service
from backend.app.services.analysis_state_service import (
    AnalysisStateService, AnalysisChange, AnalysisStateReview, merge_analysis_change)
from backend.app.services.conversation_clarification_service import ScopeClarificationRequired
from backend.app.services.structured_sql_service import compile_structured_query
from backend.app.models.sql_models import SQLGenerationResult
from backend.app.services.text_to_sql_service import build_sql_request_payload

Q1='Muéstrame 3 casos de soporte de Cobalto con su identificador y el signo zodiacal del agente asignado.'
Q2='Muéstrame únicamente 3 identificadores de casos de soporte de Cobalto. No necesito información del agente.'
CATALOG={'cobalto':{'sql':{'configured':True}}}


def proposal(extra=None):
    ops=[{'action':'set','key':'population','statement':'Casos de soporte de Cobalto.',
          'origin':'user','evidence_quote':Q1}]
    if extra:ops.extend(extra)
    return AnalysisChange(mode='new',message=None,execute_scope_ids=['scope'],scopes=[{
        'scope_id':'scope','domain':'cobalto','entity':'support.cases','changes':ops}])


def prior():
    criteria={
        'population':{'statement':'Casos de soporte de Cobalto.','origin':'user','evidence_quote':Q1},
        'priority':{'statement':'Prioridad HIGH.','origin':'user','evidence_quote':'prioridad HIGH'},
        'requested_fields':{'statement':'Identificador del caso.','origin':'user','evidence_quote':Q2},
        'limit':{'statement':'Mostrar 3 registros.','origin':'user','evidence_quote':'Muéstrame 3 casos'}}
    bindings={key:{'criterion':{'statement':c['statement'],'origin':c['origin']},
        'binding':{'key':key,'conditions':[]}} for key,c in criteria.items()}
    bindings['requested_fields']['binding']['conditions']=[{
        'kind':'column','column':'case_id','duration':None,'operator':'not_null','values':[],'value_quote':''}]
    bindings['priority']['binding']['conditions']=[{
        'kind':'column','column':'priority','duration':None,'operator':'eq','values':['HIGH'],'value_quote':''}]
    return {'request_mode':'follow_up','execute_scope_ids':['scope'],'scopes':[{
        'scope_id':'scope','domain':'cobalto','entity':'support.cases','criteria':criteria,
        'selection_contract':{'version':1,'domain':'cobalto','entity':'support.cases','bindings':bindings}}]}


def resolver(changes):
    iterator=iter(changes);calls=[]
    def parse(**kwargs):
        calls.append(copy.deepcopy(kwargs))
        if kwargs['text_format'] is AnalysisChange:return SimpleNamespace(output_parsed=next(iterator))
        return SimpleNamespace(output_parsed=AnalysisStateReview(valid=True,errors=[]))
    return AnalysisStateService(SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))),'mock'),calls


class OutputCriteriaTests(unittest.TestCase):
    def test_new_requested_fields_and_limit_are_rejected_before_state_review(self):
        for key,statement in (('requested_fields','Identificador del caso.'),('limit','Mostrar 3 registros.')):
            with self.subTest(key=key):
                bad=proposal([{'action':'set','key':key,'statement':statement,'origin':'user','evidence_quote':Q1}])
                with self.assertRaises(ValueError):merge_analysis_change(None,bad,Q1,CATALOG)

    def test_unknown_field_then_identifiers_keeps_clean_population_without_fake_not_null(self):
        bad=proposal([{'action':'set','key':'requested_fields','statement':'Identificador y signo zodiacal del agente.',
            'origin':'user','evidence_quote':Q1},{'action':'set','key':'limit','statement':'Mostrar 3 registros.',
            'origin':'user','evidence_quote':Q1}])
        service,calls=resolver([bad,proposal()])
        state=service.resolve(Q1,{'turns':[]},CATALOG)
        self.assertEqual(set(state['scopes'][0]['criteria']),{'population'})
        self.assertEqual(sum(c['text_format'] is AnalysisChange for c in calls),2)
        unsupported=SQLGenerationResult(answerable=False,structured_query=None,sql='',tables_used=[],explanation='No hay signo zodiacal.')
        sqlobj,execute,_=sql_service(unsupported)
        unavailable=sqlobj.ask(Q1,'cobalto');execute.assert_not_called()
        self.assertEqual(unavailable['status'],'not_answerable')
        generation=SQLGenerationResult(answerable=True,structured_query=query(limit=3),sql='',tables_used=[],explanation='Identificadores')
        generation.structured_query.columns=['case_id']
        sqlobj,execute,_=sql_service(generation)
        result=sqlobj.ask(Q2,'cobalto')
        self.assertEqual(result['generated_sql'],'SELECT "case_id"\nFROM support.cases\nLIMIT 3;')
        self.assertFalse(result['sql_repaired']);sqlobj.text_to_sql.repair.assert_not_called()

    def test_historical_known_output_criteria_and_fake_binding_are_cleaned_without_mutation(self):
        question='Muestra 3 identificadores de esa misma selección.'
        follow=AnalysisChange(mode='follow_up',message=None,scopes=[],execute_scope_ids=['scope'])
        service,calls=resolver([follow]);ctx={'turns':[{'analysis_state':prior()}]};before=copy.deepcopy(ctx)
        result=service.resolve(question,ctx,CATALOG)
        scope=result['scopes'][0]
        self.assertEqual(set(scope['criteria']),{'population','priority'})
        self.assertEqual(set(scope['selection_contract']['bindings']),{'population','priority'})
        self.assertEqual(ctx,before)
        self.assertNotIn('requested_fields',calls[0]['input'][1]['content'])
        q=query(limit=3);q.columns=['case_id']
        compiled=compile_structured_query(q,scope,SCHEMA)
        self.assertIn('"priority" = \'HIGH\'',compiled['sql'])
        self.assertNotIn('NOT NULL',compiled['sql'])

    def test_compiler_rejects_presentation_keys_even_when_they_contain_a_predicate(self):
        scope=prior()['scopes'][0]
        for key in ('requested_fields','limit'):
            with self.subTest(key=key):
                dirty=copy.deepcopy(scope);dirty['criteria']={k:v for k,v in dirty['criteria'].items() if k in ('population',key)}
                with self.assertRaises(ValueError):compile_structured_query(query(limit=3),dirty,SCHEMA)

    def test_sql_payload_rejects_reserved_criteria_before_generation_or_free_sql_repair(self):
        scope=prior()['scopes'][0]
        wrapped=Q2+'\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\n'+json.dumps(scope)
        with self.assertRaises(ValueError):build_sql_request_payload(wrapped,'cobalto',None,schema_context=None)

    def test_ambiguous_legacy_presentation_key_is_not_silently_dropped(self):
        for key,statement in (('requested_fields','Casos sin agente asignado.'),('limit','Duración mayor que 12 horas.')):
            with self.subTest(key=key):
                state=prior();state['scopes'][0]['criteria'][key]['statement']=statement
                service,calls=resolver([])
                with self.assertRaises(ScopeClarificationRequired):
                    service.resolve(Q2,{'turns':[{'analysis_state':state}]},CATALOG)
                self.assertEqual(calls,[])

    def test_real_explicit_not_null_filter_is_preserved(self):
        state=prior();scope=state['scopes'][0]
        for key in ('requested_fields','limit'):
            scope['criteria'].pop(key);scope['selection_contract']['bindings'].pop(key)
        scope['criteria']['assigned_agent_id']={'statement':'Casos con agente asignado.','origin':'user','evidence_quote':'con agente asignado'}
        scope['selection_contract']['bindings']['assigned_agent_id']={
            'criterion':{'statement':'Casos con agente asignado.','origin':'user'},'binding':{
                'key':'assigned_agent_id','conditions':[{'kind':'column','column':'assigned_agent_id','duration':None,
                    'operator':'not_null','values':[],'value_quote':''}]}}
        follow=AnalysisChange(mode='follow_up',message=None,scopes=[],execute_scope_ids=['scope'])
        service,_=resolver([follow]);result=service.resolve('Muestra identificadores.',{'turns':[{'analysis_state':state}]},CATALOG)
        schema=copy.deepcopy(SCHEMA);schema['tables'][0]['columns'].append({'name':'assigned_agent_id','type':'integer'})
        sql=compile_structured_query(query(limit=3),result['scopes'][0],schema)['sql']
        self.assertIn('"assigned_agent_id" IS NOT NULL',sql)

    def test_clean_selection_state_is_unchanged(self):
        state=prior()
        for key in ('requested_fields','limit'):
            state['scopes'][0]['criteria'].pop(key);state['scopes'][0]['selection_contract']['bindings'].pop(key)
        before=copy.deepcopy(state)
        follow=AnalysisChange(mode='follow_up',message=None,scopes=[],execute_scope_ids=['scope'])
        service,_=resolver([follow]);result=service.resolve('Cuenta esos casos.',{'turns':[{'analysis_state':state}]},CATALOG)
        self.assertEqual(result['scopes'],before['scopes'])


if __name__=='__main__':unittest.main(verbosity=2)
