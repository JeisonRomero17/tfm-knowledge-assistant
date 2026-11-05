"""Retirada validada sin cambios: conservación determinista y auditoría aislada."""
from verificar_sin_criterios_documentales import *
from backend.app.services.analysis_state_service import AnalysisStateService,PopulationCompositionReview
from verificar_transmision_retiro_ausente import noop_state,noop_policy,Q_NOOP,CAT_NOOP

class IdempotentReviewTests(unittest.TestCase):
    def resolve(self,review,previous=None,policy=None):
        state=previous or noop_state(False)
        def parse(**kwargs):
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(review))
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        service=AnalysisStateService(client,'mock')
        context={'turns':[{'analysis_state':state}],'selection_policy':policy or noop_policy()}
        return service,client,context
    def approved(self):return {'population_composition':'base_only','normalization_preserves_selection':True,'population_issues':[]}
    def test_unmarked_validated_noop_only_audits_composition_once(self):
        service,client,ctx=self.resolve(self.approved());before=copy.deepcopy(ctx)
        result=service.resolve(Q_NOOP,ctx,CAT_NOOP)
        self.assertEqual(result['scopes'],ctx['turns'][0]['analysis_state']['scopes'])
        client.responses.parse.assert_called_once()
        args=client.responses.parse.call_args.kwargs
        self.assertIs(args['text_format'],PopulationCompositionReview)
        payload=json.loads(args['input'][-1]['content'])
        self.assertNotIn('current_question',payload);self.assertNotIn('selection_changes',payload)
        self.assertEqual(ctx,before)
    def test_recorded_request_with_absent_documentary_key_does_not_recreate_it(self):
        state=noop_state(False);state['scopes'][0]['criteria'].pop('sla_rule')
        policy=noop_policy();policy['already_absent_keys']=['sla_rule']
        q='Quita únicamente el criterio de incumplimiento del SLA. ¿Cuántos casos hay en total?';policy['question']=q
        service,client,ctx=self.resolve(self.approved(),state,policy)
        result=service.resolve(q,ctx,CAT_NOOP)
        self.assertEqual(result['scopes'][0]['criteria'],state['scopes'][0]['criteria'])
        self.assertNotIn('sla_rule',result['scopes'][0]['criteria']);client.responses.parse.assert_called_once()
    def test_uncertain_audit_blocks_without_reinterpreting_removal(self):
        review=self.approved();review['population_composition']='uncertain'
        service,client,ctx=self.resolve(review)
        with self.assertRaisesRegex(ValueError,'composición'):service.resolve(Q_NOOP,ctx,CAT_NOOP)
        client.responses.parse.assert_called_once()
    def test_historical_composition_problem_is_not_silently_approved(self):
        state=noop_state(False);state['scopes'][0]['criteria']['population']['statement']='Casos de soporte con prioridad HIGH.'
        review=self.approved();review.update(population_composition='requires_normalization',population_issues=[
            'scope_id=scope; population=Casos de soporte con prioridad HIGH.; restricción mezclada.'])
        service,client,ctx=self.resolve(review,state)
        with self.assertRaisesRegex(ValueError,'normalization'):service.resolve(Q_NOOP,ctx,CAT_NOOP)
        client.responses.parse.assert_called_once()
    def test_unrelated_selection_verdict_cannot_enter_composition_contract(self):
        bad=self.approved();bad.update(valid=False,errors=['No se ve la eliminación solicitada.'])
        service,client,ctx=self.resolve(bad)
        with self.assertRaises(Exception):service.resolve(Q_NOOP,ctx,CAT_NOOP)
        client.responses.parse.assert_called_once()
    def test_audited_state_still_needs_no_model_call(self):
        service,client,ctx=self.resolve(self.approved(),noop_state(True))
        service.resolve(Q_NOOP,ctx,CAT_NOOP);client.responses.parse.assert_not_called()
    def test_noop_does_not_override_present_key(self):
        state=noop_state(False);state['scopes'][0]['criteria']['priority']={'statement':'Prioridad concreta','origin':'user'}
        service,client,ctx=self.resolve(self.approved(),state)
        with self.assertRaises(Exception):service.resolve(Q_NOOP,ctx,CAT_NOOP)
        self.assertIsNot(client.responses.parse.call_args.kwargs['text_format'],PopulationCompositionReview)
    def test_state_resolution_then_actual_sql_count_with_stale_documentary_evidence(self):
        state={'request_mode':'follow_up','scopes':[copy.deepcopy(SCOPE_RULE)],'execute_scope_ids':['records']}
        del state['scopes'][0]['criteria']['rule']
        question='Retira únicamente la condición documental ausente y cuenta.'
        policy={'intent':'same_selection','reason':'already_absent','question':question,'scope_id':'records','domain':'test','entity':'ops.records','already_absent_keys':['rule']}
        def composition_parse(**kwargs):return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(self.approved()))
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=composition_parse)))
        selected=AnalysisStateService(client,'mock').resolve(question,{'turns':[{'analysis_state':state}],'selection_policy':policy},{'test':{'sql':{'configured':True}}})
        scope=selected['scopes'][0]
        self.assertEqual(scope,state['scopes'][0])
        query=gm.SQLStructuredQuery(operation='count',columns=[],order_by=[],criteria=[{'key':'population','conditions':[]}],limit=None)
        generation=gm.SQLGenerationResult(answerable=True,sql='',structured_query=query,tables_used=[],explanation='Conteo')
        def operation_parse(**kwargs):return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate({'valid':True,'errors':[],'documentary_rule_checks':[]}))
        gen=SimpleNamespace(generate=Mock(return_value=generation),repair=Mock(),model='mock',client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=operation_parse))))
        obj=sm.SQLService.__new__(sm.SQLService);obj.text_to_sql=gen
        db=sqlite3.connect(':memory:');db.execute("ATTACH DATABASE ':memory:' AS ops")
        db.execute('CREATE TABLE ops.records(band TEXT,elapsed INTEGER)');db.executemany('INSERT INTO ops.records VALUES(?,?)',[('A',1),('A',9),('B',30)])
        def execute(sql,domain):
            self.assertNotIn('WHERE',sql)
            return {'tables_used':['ops.records'],'columns':['count'],'rows':[{'count':db.execute(sql).fetchone()[0]}],'row_count':1,'truncated':False}
        with patch.object(sm,'get_domain_schema',return_value=SCHEMA_RULE),patch.object(sm,'validate_sql'),patch.object(sm,'execute_read_only_sql',side_effect=execute) as execution:
            result=obj.ask(question+MARKER+json.dumps(scope),'test')
        db.close();self.assertEqual(result['rows'],[{'count':3}]);execution.assert_called_once();gen.repair.assert_not_called()
        client.responses.parse.assert_called_once()
    def test_composition_contract_is_strict_sdk_compatible(self):
        from openai.lib._pydantic import to_strict_json_schema
        schema=to_strict_json_schema(PopulationCompositionReview)
        self.assertNotIn('valid',schema['properties']);self.assertNotIn('errors',schema['properties'])
        self.assertFalse(schema['additionalProperties'])

if __name__=='__main__':unittest.main(verbosity=2)
