"""RAG a SQL: conteo de filas, cobertura temporal y diagnóstico de compilación."""
from verificar_trazabilidad_fragmentos_rag import *
from verificar_representacion_sql import RepresentationTests, gm, RequestedOutputPlan, RequestedOutputField, sm
from backend.app.models.sql_models import SQLStructuredQuery, SQLGenerationResult
from backend.app.services.structured_sql_service import compile_structured_query, SQLCompilationError
from backend.app.services.analysis_state_service import STATE_SYSTEM_PROMPT, STATE_REVIEW_PROMPT
from verificar_aclaraciones import O

SLA_Q='Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA? Incluye tanto abiertos como cerrados y explica el criterio aplicado.'
FORMULA='Para casos abiertos (OPEN o IN_PROGRESS), desde created_at hasta la fecha y hora actual. Para casos cerrados (CLOSED), desde created_at hasta closed_at. El tiempo se mide en horas corridas y debe ser estrictamente mayor que el objetivo.'
THRESHOLD='Prioridad HIGH: SLA objetivo 8 horas.'
SLA_DEP=json.dumps([{'tool':'rag_search','status':'success','result':[{'text':FORMULA},{'text':THRESHOLD}]}])
SLA_SCOPE={'scope_id':'sla','domain':'cobalto','entity':'support.cases','criteria':{
    'population':{'statement':'Casos de soporte de Cobalto.','origin':'user','evidence_quote':SLA_Q},
    'priority':{'statement':'Prioridad HIGH.','origin':'user','evidence_quote':'prioridad HIGH'},
    'sla_rule':{'statement':'Incumplen el SLA documentado.','origin':'documentation','evidence_quote':'han incumplido su SLA'}}}
SLA_SCHEMA={'domain':'cobalto','tables':[{'qualified_name':'support.cases','columns':[
    {'name':n,'type':t} for n,t in [('case_id','integer'),('priority','text'),('status','text'),('created_at','timestamp'),('closed_at','timestamp')]],
    'categorical_values':{'priority':['HIGH','LOW','MEDIUM','CRITICAL'],'status':['OPEN','IN_PROGRESS','CLOSED']}}]}
def sla_query():
    return SQLStructuredQuery.model_validate({'operation':'count','columns':[],'order_by':[],'limit':None,'criteria':[
        {'key':'population','conditions':[]},
        {'key':'priority','conditions':[{'kind':'column','column':'priority','duration':None,'operator':'eq','values':['HIGH'],'value_quote':'prioridad HIGH'}]},
        {'key':'sla_rule','conditions':[{'kind':'duration','column':None,'operator':'gt','values':['8'],'value_quote':THRESHOLD,'duration':{
            'start_column':'created_at','end_column':'closed_at','status_column':'status',
            'finished_values':['CLOSED'],'running_values':['OPEN','IN_PROGRESS'],'unit':'hours','evidence_quote':FORMULA}}]}]})
def sla_plan(target='rows'):
    return RequestedOutputPlan(operation='count',count_target=target,fields=[
        RequestedOutputField(request_quote='¿cuántos casos de prioridad HIGH han incumplido su SLA?',
        columns=['support.cases.case_id','support.cases.priority','support.cases.status','support.cases.created_at','support.cases.closed_at'],
        resolved=True,derivation='aggregate')],unsupported_features=[],explanation='Conteo de filas con filtro temporal.')
def sla_generation(q=None):
    return SQLGenerationResult(answerable=True,sql='',tables_used=['support.cases'],explanation='Conteo',structured_query=q or sla_query())

class DocumentedSLACountTests(unittest.TestCase):
    def test_explicit_rows_metric_selects_structured_even_with_filter_columns(self):
        fmt=gm.initial_generation_format({'analysis_scope':SLA_SCOPE},SLA_SCHEMA,sla_plan())
        self.assertIsNotNone(fmt.model_validate(sla_generation().model_dump()).structured_query)
    def test_non_null_distinct_and_unknown_metrics_remain_sql(self):
        for target in ['non_null_values','distinct_values','other','none']:
            fmt=gm.initial_generation_format({'analysis_scope':SLA_SCOPE},SLA_SCHEMA,sla_plan(target))
            with self.subTest(target=target),self.assertRaises(ValidationError):fmt.model_validate(sla_generation().model_dump())
    def test_rows_does_not_override_grouping_or_foreign_columns(self):
        for variant in ['group','foreign']:
            p=sla_plan()
            if variant=='group':p.unsupported_features=['group_by']
            else:p.fields[0].columns.append('support.agents.agent_name')
            fmt=gm.initial_generation_format({'analysis_scope':SLA_SCOPE},SLA_SCHEMA,p)
            with self.subTest(variant=variant),self.assertRaises(ValidationError):fmt.model_validate(sla_generation().model_dump())
    def test_compile_keeps_documented_threshold_and_both_branches(self):
        sql=compile_structured_query(sla_query(),SLA_SCOPE,SLA_SCHEMA,SLA_DEP)['sql']
        for fragment in ['COUNT(*)',"""("priority" = 'HIGH')""",'CURRENT_TIMESTAMP',""""closed_at" - "created_at" """.strip(),'> 8',"'OPEN'","'IN_PROGRESS'","'CLOSED'"]:
            self.assertIn(fragment,sql)
        self.assertNotIn('updated_at',sql);self.assertNotIn('>= 8',sql)
    def test_empty_status_scope_reproduces_recorded_compile_error(self):
        scope=copy.deepcopy(SLA_SCOPE);scope['criteria']['status_scope']={'statement':'Incluir abiertos y cerrados.','origin':'user'}
        q=sla_query();q.criteria.append(type(q.criteria[0]).model_validate({'key':'status_scope','conditions':[]}))
        with self.assertRaisesRegex(ValueError,'status_scope:.*sin condiciones'):
            compile_structured_query(q,scope,SLA_SCHEMA,SLA_DEP)
    def test_documentation_is_mandatory_and_missing_running_branch_is_rejected(self):
        with self.assertRaises(ValueError):compile_structured_query(sla_query(),SLA_SCOPE,SLA_SCHEMA,None)
        q=sla_query();q.criteria[-1].conditions[0].duration.running_values=[]
        with self.assertRaises(ValueError):compile_structured_query(q,SLA_SCOPE,SLA_SCHEMA,SLA_DEP)
    def test_state_prompts_distinguish_full_coverage_from_real_state_filters(self):
        for prompt in [STATE_SYSTEM_PROMPT,STATE_REVIEW_PROMPT]:
            self.assertIn("'Incluye tanto abiertos como cerrados'",prompt)
            self.assertIn("'solo cerrados'",prompt)
            self.assertIn('No retires un filtro',prompt)
    def test_generated_sla_executes_once_without_repair(self):
        obj=sm.SQLService.__new__(sm.SQLService)
        obj.text_to_sql=SimpleNamespace(generate=Mock(return_value=sla_generation()),repair=Mock())
        execute=Mock(return_value={'tables_used':['support.cases'],'columns':['count'],'rows':[{'count':10}],'row_count':1,'truncated':False})
        with patch.object(sm,'get_domain_schema',return_value=SLA_SCHEMA),patch.object(sm,'execute_read_only_sql',execute),patch.object(sm,'validate_sql'),patch.object(sm,'validate_sql_operation'):
            result=obj.ask(SLA_Q+MARKER+json.dumps(SLA_SCOPE),'cobalto',SLA_DEP)
        self.assertFalse(result['sql_repaired']);execute.assert_called_once();obj.text_to_sql.repair.assert_not_called()
    def test_compile_error_is_logged_and_sanitized_in_public_classifier(self):
        obj=sm.SQLService.__new__(sm.SQLService)
        obj.text_to_sql=SimpleNamespace()
        q=sla_query();q.criteria.pop()
        with patch.object(sm,'get_domain_schema',return_value=SLA_SCHEMA):
            with self.assertRaises(SQLCompilationError) as caught:
                obj._execute_checked(sla_generation(q),SLA_Q+MARKER+json.dumps(SLA_SCOPE),'cobalto',SLA_DEP)
        self.assertIn('sla_rule',str(caught.exception))
        orchestrator=O['OrchestratorService'].__new__(O['OrchestratorService'])
        public=orchestrator._classify_step_error(caught.exception)
        self.assertEqual(public['type'],'sql_compilation_error')
        self.assertNotIn('sla_rule',public['message'])
        self.assertFalse(public['retryable'])
    def test_full_generation_and_execution_use_structured_sla_without_repair(self):
        generator=gm.TextToSQLService.__new__(gm.TextToSQLService);generator.model='mock'
        def parse(**kwargs):
            data=sla_plan().model_dump() if issubclass(kwargs['text_format'],RequestedOutputPlan) else sla_generation().model_dump()
            if 'reviews' in kwargs['text_format'].model_fields:
                data={'reviews':[{'key':'sla_rule','mode':'selection','document_quotes':[THRESHOLD],
                    'applicability_columns':['support.cases.priority'],'selection_criterion_keys':['priority'],'reason':'La selección conserva prioridad.'}]}
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))
        generator.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        generator.repair=Mock()
        obj=sm.SQLService.__new__(sm.SQLService);obj.text_to_sql=generator
        execute=Mock(return_value={'tables_used':['support.cases'],'columns':['count'],'rows':[{'count':10}],'row_count':1,'truncated':False})
        with patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=SLA_SCHEMA),patch.object(sm,'get_domain_schema',return_value=SLA_SCHEMA),patch.object(sm,'execute_read_only_sql',execute),patch.object(sm,'validate_sql'),patch.object(sm,'validate_sql_operation'):
            result=obj.ask(SLA_Q+MARKER+json.dumps(SLA_SCOPE),'cobalto',SLA_DEP)
        self.assertFalse(result['sql_repaired'])
        execute.assert_called_once();generator.repair.assert_not_called()
        self.assertEqual(generator.client.responses.parse.call_count,3)
    def test_historical_coverage_can_be_removed_without_losing_real_filters(self):
        from backend.app.services.analysis_state_service import AnalysisChange, AnalysisStateReview, AnalysisStateService
        scope=copy.deepcopy(SLA_SCOPE)
        scope['criteria']['status_scope']={'statement':'Incluir abiertos y cerrados.','origin':'user','evidence_quote':'Incluye tanto abiertos como cerrados'}
        decision=AnalysisChange(mode='follow_up',message=None,scopes=[{'scope_id':'sla','domain':'cobalto','entity':'support.cases','changes':[
            {'action':'remove','key':'status_scope','statement':None,'origin':'user','evidence_quote':'Incluye tanto abiertos como cerrados'}]}],execute_scope_ids=['sla'])
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[
            SimpleNamespace(output_parsed=decision),
            SimpleNamespace(output_parsed=AnalysisStateReview(valid=True,errors=[]))])))
        service=AnalysisStateService(client,'mock')
        result=service.resolve(SLA_Q,{'turns':[{'analysis_state':{'scopes':[scope],'execute_scope_ids':['sla']}}]},
            {'cobalto':{'sql':{'configured':True}}})
        self.assertEqual(set(result['scopes'][0]['criteria']),{'population','priority','sla_rule'})
        self.assertEqual(scope['criteria']['status_scope']['statement'],'Incluir abiertos y cerrados.')
    def test_partial_response_reports_compilation_category_without_internal_text(self):
        from verificar_evidencia_sintesis import service, generation, monday
        obj=O['OrchestratorService'].__new__(O['OrchestratorService'])
        obj._build_dependency_context=Mock(return_value=None)
        public_error=obj._classify_step_error(SQLCompilationError('secret internal criteria JSON'))
        obj._execute_step_safely=Mock(side_effect=[
            {'status':'success','result':monday(1)['step_1']['result'],'error':None},
            {'status':'failed','result':None,'error':public_error}])
        from verificar_evidencia_sintesis import claim
        obj.synthesis_service=service(generation(['doc_monday_1'],answer='1 tarea.',
            claims=[claim('1','doc_monday_1','result_summary.total_count')]))
        proposed=plan(steps=[{'step_id':'doc','tool':'monday_search','domain':'cobalto'},
            {'step_id':'sql','tool':'sql_query','domain':'cobalto','query':'Cuenta'}])
        from verificar_aclaraciones import load_code
        public_query=load_code('orchestrator_service.py',{'public_failed_query'})['public_failed_query']
        with patch.dict(O,{'public_failed_query':public_query,'re':__import__('re')}):
            result=obj._execute_validated_plan('Consulta',proposed,{}, {'valid':True},{},time.perf_counter())
        detail=result['error']['details'][0]
        self.assertEqual(detail['type'],'sql_compilation_error')
        self.assertIn('compilar',detail['message'])
        self.assertNotIn('secret',str(result))
        self.assertFalse(result['evidence_sufficient'])
    def test_count_target_is_in_strict_output_contract(self):
        from openai.lib._pydantic import to_strict_json_schema
        schema=to_strict_json_schema(RequestedOutputPlan)
        self.assertIn('count_target',schema['required'])

if __name__=='__main__':unittest.main(verbosity=2)
