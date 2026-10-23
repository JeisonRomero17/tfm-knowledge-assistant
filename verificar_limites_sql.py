"""Regresión acumulada: límites de presentación para listados estructurados."""
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from pydantic import ValidationError
from verificar_fragmentos_mayusculas import (PreviousTests, SelectionTests, MetadataTests,
    SynthesisEvidenceTests, ClarifiedSQLTests, FragmentCaseTests)
from verificar_aclaraciones import load_code
from backend.app.models.sql_models import SQLStructuredQuery, SQLGenerationResult
from backend.app.services.structured_sql_service import compile_structured_query, cached_count_query


SCOPE={'domain':'cobalto','entity':'support.cases','criteria':{
    'population':{'statement':'Casos de soporte registrados.','origin':'user'}}}
SCHEMA={'domain':'cobalto','tables':[{'qualified_name':'support.cases','columns':[
    {'name':n,'type':t} for n,t in [('case_id','integer'),('priority','text'),('status','text')]],
    'categorical_values':{'priority':['HIGH','MEDIUM'],'status':['OPEN','IN_PROGRESS','CLOSED']}}]}


def query(**kwargs):
    return SQLStructuredQuery(operation='list',columns=['case_id','priority','status'],order_by=[],
        criteria=[{'key':'population','conditions':[]}],**kwargs)


def sql_service(generation, operation_error=None):
    execute=Mock(return_value={'tables_used':['support.cases'],'columns':['case_id','priority','status'],
        'rows':[{'case_id':1,'priority':'HIGH','status':'OPEN'}], 'row_count':1,'truncated':False})
    review=Mock(side_effect=operation_error)
    env=load_code('sql_service.py',{'SQLService','StructuredCountRequired'},{
        'build_sql_request_payload':lambda question,*args,**kwargs:{'current_question':question,'analysis_scope':copy.deepcopy(SCOPE)},
        'get_domain_schema':lambda domain:copy.deepcopy(SCHEMA),
        'compile_structured_query':compile_structured_query,'cached_count_query':cached_count_query,
        'is_simple_count_query':lambda *args:False,'validate_sql':Mock(),
        'validate_sql_operation':review,'execute_read_only_sql':execute})
    obj=env['SQLService'].__new__(env['SQLService'])
    obj.text_to_sql=SimpleNamespace(generate=Mock(return_value=generation),repair=Mock())
    return obj,execute,review


class SQLLimitTests(unittest.TestCase):
    def test_recorded_list_compiles_requested_limit(self):
        result=compile_structured_query(query(limit=5),copy.deepcopy(SCOPE),SCHEMA)
        self.assertEqual(result['sql'],'SELECT "case_id", "priority", "status"\nFROM support.cases\nLIMIT 5;')
        self.assertNotIn('WHERE',result['sql'])

    def test_filtered_ordered_list_places_limit_last(self):
        scope=copy.deepcopy(SCOPE);scope['criteria']['priority']={'statement':'Prioridad HIGH','origin':'user'}
        q=query(limit=5);q.order_by=['case_id']
        q.criteria.append(type(q.criteria[0]).model_validate({'key':'priority','conditions':[{
            'kind':'column','column':'priority','duration':None,'operator':'eq','values':['HIGH'],'value_quote':''}]}))
        sql=compile_structured_query(q,scope,SCHEMA)['sql']
        self.assertIn('WHERE ("priority" = \'HIGH\')',sql)
        self.assertTrue(sql.endswith('ORDER BY "case_id"\nLIMIT 5;'))

    def test_limit_null_or_omitted_preserves_existing_list(self):
        for q in (query(),query(limit=None)):
            with self.subTest(q=q):
                self.assertNotIn('LIMIT',compile_structured_query(q,SCOPE,SCHEMA)['sql'])

    def test_limit_rejects_invalid_types_and_values(self):
        for value in (0,-1,True,False,2.5,5.0,'5','5; DROP TABLE support.cases'):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):query(limit=value)

    def test_compiler_rejects_unvalidated_limit_even_if_model_validation_is_bypassed(self):
        for value in (0,-1,True,'5; SELECT 1'):
            with self.subTest(value=value):
                q=query().model_copy(update={'limit':value})
                with self.assertRaises(ValueError):compile_structured_query(q,SCOPE,SCHEMA)

    def test_count_never_accepts_presentation_limit(self):
        q=query(limit=5);q.operation='count';q.columns=[]
        with self.assertRaisesRegex(ValueError,'conteo|conteos|count'):
            compile_structured_query(q,SCOPE,SCHEMA)

    def test_count_without_limit_is_unchanged(self):
        q=SQLStructuredQuery(operation='count',columns=[],order_by=[],criteria=[{'key':'population','conditions':[]}])
        self.assertEqual(compile_structured_query(q,SCOPE,SCHEMA)['sql'],
                         'SELECT COUNT(*) AS count\nFROM support.cases;')

    def test_listing_limit_is_not_saved_in_selection_contract(self):
        before=copy.deepcopy(SCOPE)
        limited=compile_structured_query(query(limit=5),SCOPE,SCHEMA)
        complete=compile_structured_query(query(),SCOPE,SCHEMA)
        self.assertEqual(limited['selection_contract'],complete['selection_contract'])
        self.assertEqual(SCOPE,before)
        self.assertNotIn('limit',str(limited['selection_contract']))

    def test_next_count_reuses_population_without_listing_limit(self):
        limited=compile_structured_query(query(limit=5),SCOPE,SCHEMA)
        scope={**copy.deepcopy(SCOPE),'selection_contract':limited['selection_contract']}
        q=cached_count_query('SELECT COUNT(*) FROM support.cases;',scope)
        self.assertIsNotNone(q)
        self.assertEqual(compile_structured_query(q,scope,SCHEMA)['sql'],
                         'SELECT COUNT(*) AS count\nFROM support.cases;')

    def test_generation_schema_exposes_nullable_positive_integer_limit(self):
        schema=SQLGenerationResult.model_json_schema()
        field=schema['$defs']['SQLStructuredQuery']['properties']['limit']
        choices=field.get('anyOf',[])
        self.assertTrue(any(v.get('type')=='integer' and v.get('exclusiveMinimum')==0 for v in choices))
        self.assertTrue(any(v.get('type')=='null' for v in choices))

    def test_service_executes_limited_query_once_without_repair(self):
        generation=SQLGenerationResult(answerable=True,structured_query=query(limit=5),
            sql='',tables_used=[],explanation='Listado de cinco casos')
        obj,execute,review=sql_service(generation)
        result=obj.ask('Muéstrame 5 de esos casos, con su identificador, prioridad y estado.','cobalto')
        self.assertFalse(result['sql_repaired'])
        self.assertTrue(result['generated_sql'].endswith('LIMIT 5;'))
        self.assertEqual(execute.call_count,1)
        obj.text_to_sql.repair.assert_not_called()
        self.assertTrue(review.call_args.kwargs['sql'].endswith('LIMIT 5;'))
        self.assertIn('Muéstrame 5',review.call_args.kwargs['current_question'])

    def test_operation_rejection_prevents_execution_for_wrong_or_missing_limit(self):
        for limit in (None,6):
            with self.subTest(limit=limit):
                generation=SQLGenerationResult(answerable=True,structured_query=query(limit=limit),
                    sql='',tables_used=[],explanation='Listado')
                obj,execute,review=sql_service(generation,ValueError('El límite solicitado no se respeta.'))
                with self.assertRaisesRegex(ValueError,'límite solicitado'):
                    obj._execute_checked(generation,'Muéstrame 5 casos','cobalto',None)
                execute.assert_not_called();review.assert_called_once()


if __name__=='__main__':
    unittest.main(verbosity=2)
