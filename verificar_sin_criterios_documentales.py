"""Regresión: retirar último criterio documental sin reactivarlo por historial."""
from verificar_reparacion_explicita import *

class EmptyDocumentaryContractTests(unittest.TestCase):
    def scope(self):
        scope=copy.deepcopy(SCOPE_RULE);del scope['criteria']['rule']
        return scope
    def capture(self,scope=None,output=None):
        parse=Mock(return_value=SimpleNamespace(output_parsed=output))
        gen=SimpleNamespace(model='mock',client=SimpleNamespace(responses=SimpleNamespace(parse=parse)))
        with self.assertRaises(ValueError):
            vm.validate_sql_operation(gen,'Cuenta sin el criterio documental.',scope or self.scope(),SCHEMA_RULE,
                'SELECT COUNT(*) FROM ops.records',[],'test',documentary_predicate_reviews=[{'key':'rule','mode':'row_dependent'}])
        return parse.call_args.kwargs
    @unittest.skip("ARCHIVADA (revisión 18): campo documentary_rule_checks retirado de la operación; sustituta: ReglasOperationContractTests")
    def test_empty_list_is_required_by_strict_sdk_schema(self):
        from openai.lib._pydantic import to_strict_json_schema
        fmt=self.capture()['text_format'];schema=to_strict_json_schema(fmt)
        self.assertIn('documentary_rule_checks',schema['required'])
        self.assertEqual(schema['properties']['documentary_rule_checks']['maxItems'],0)
        fmt.model_validate({'valid':True,'errors':[],'documentary_rule_checks':[]})
        with self.assertRaises(Exception):fmt.model_validate({'valid':True,'errors':[]})
    def test_recorded_population_check_cannot_be_emitted_by_contract(self):
        fmt=self.capture()['text_format'];data=op_review().model_dump()
        data['documentary_applicability_checks'][0]['key']='population'
        # Revisión 18: la operación ya no tiene parte documental: no puede emitirla.
        self.assertNotIn('documentary_rule_checks', fmt.model_validate(data).model_dump())
    def test_stale_evidence_and_prior_reviews_do_not_become_active(self):
        scope=self.scope();before=copy.deepcopy(scope);args=self.capture(scope)
        user=json.loads(args['input'][-1]['content'])
        self.assertNotIn('documentation_evidence', user)  # revisión 18: la operación no la recibe
        developer=next(x['content'] for x in args['input'] if x['role']=='developer')
        self.assertNotIn('documentary_criterion_keys',developer)  # revisión 18: la operación no tiene parte documental
        self.assertNotIn('prior_predicate_reviews',developer)
        self.assertEqual(scope,before)
    @unittest.skip("ARCHIVADA (revisión 18): una comprobación por criterio retirada; la comprobación por regla es obligatoria; sustituta: ReglasValidatorIntegrationTests")
    def test_current_documentary_criteria_still_require_their_checks(self):
        args=self.capture(SCOPE_RULE)
        data={'valid':True,'errors':[],'documentary_rule_checks':[]}
        gen=SimpleNamespace(model='mock',client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=vm.SQLOperationReview.model_validate(data))))))
        with self.assertRaisesRegex(ValueError,'revisión exacta'):
            vm.validate_sql_operation(gen,'Cuenta.',SCOPE_RULE,SCHEMA_RULE,GOOD,[],'test')
        user=json.loads(args['input'][-1]['content'])
        self.assertEqual(user['documentation_evidence'],SCOPE_RULE['documentation_evidence'])
    def test_empty_documentary_checks_do_not_skip_operation_rejection(self):
        rejected=vm.SQLOperationReview(valid=False,errors=['Orden o filtros incorrectos'],documentary_rule_checks=[])
        self.capture(output=rejected)
    @unittest.skip("ARCHIVADA (revisión 18): DocumentaryRuleCheck retirado; sustituta: ReglasOperationContractTests")
    def test_forged_check_still_rejected_if_provider_contract_is_bypassed(self):
        # Revisión 17: se salta el contrato del proveedor construyendo el objeto sin
        # validar; el backend rechaza igualmente una comprobación documental forjada.
        forged=vm.SQLOperationReview.model_construct(valid=True,errors=[],issues=[],grouping_kind='none',
            entity_grouping_checks=[],documentary_rule_checks=[vm.DocumentaryRuleCheck.model_construct(
                key='population',evidence=[],summary='forjada')])
        gen=generator(forged)
        with self.assertRaisesRegex(ValueError,'revisión exacta'):
            vm.validate_sql_operation(gen,'Cuenta.',self.scope(),SCHEMA_RULE,GOOD,[],'test')
    def test_real_count_compilation_operation_review_and_sqlite_without_repair(self):
        scope=self.scope();before=copy.deepcopy(scope)
        query=gm.SQLStructuredQuery(operation='count',columns=[],order_by=[],criteria=[{'key':'population','conditions':[]}],limit=None)
        generation=gm.SQLGenerationResult(answerable=True,sql='',structured_query=query,tables_used=[],explanation='Conteo total')
        formats=[]
        def parse(**kwargs):
            fmt=kwargs['text_format'];formats.append(fmt)
            data={'valid':True,'errors':[],'grouping_kind':'none','entity_grouping_checks':[], 'documentary_rule_checks':[]}
            return SimpleNamespace(output_parsed=fmt.model_validate(data))
        gen=SimpleNamespace(generate=Mock(return_value=generation),repair=Mock(),model='mock',client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))))
        obj=sm.SQLService.__new__(sm.SQLService);obj.text_to_sql=gen
        db=sqlite3.connect(':memory:');db.execute("ATTACH DATABASE ':memory:' AS ops")
        db.execute('CREATE TABLE ops.records(band TEXT,elapsed INTEGER)')
        db.executemany('INSERT INTO ops.records VALUES(?,?)',[('A',1),('A',9),('B',10),('B',30)])
        statements=[]
        def execute(sql,domain):
            statements.append(sql);cursor=db.execute(sql);cols=[x[0] for x in cursor.description]
            rows=[dict(zip(cols,row)) for row in cursor.fetchall()]
            return {'tables_used':['ops.records'],'columns':cols,'rows':rows,'row_count':len(rows),'truncated':False}
        with patch.object(sm,'get_domain_schema',return_value=SCHEMA_RULE),patch.object(sm,'validate_sql'),patch.object(sm,'execute_read_only_sql',side_effect=execute):
            result=obj.ask('Quita el criterio documental y cuenta.'+MARKER+json.dumps(scope),'test')
        db.close();self.assertEqual(result['rows'],[{'count':4}]);self.assertFalse(result['sql_repaired'])
        self.assertEqual(len(statements),1);self.assertNotIn('WHERE',statements[0]);gen.repair.assert_not_called()
        self.assertEqual(scope,before);self.assertEqual(len(formats),1)
    @unittest.skip("ARCHIVADA (revisión 18): formato documental por petición de la operación retirado; sustituta: ReglasOperationContractTests")
    def test_format_is_per_request_and_does_not_mutate_global_model(self):
        empty=self.capture()['text_format']
        self.capture(SCOPE_RULE)
        with self.assertRaises(Exception):empty.model_validate(op_review().model_dump())
        vm.SQLOperationReview.model_validate(op_review().model_dump())

if __name__=='__main__':unittest.main(verbosity=2)
