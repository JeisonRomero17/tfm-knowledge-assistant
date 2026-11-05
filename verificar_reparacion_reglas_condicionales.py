"""Reparación condicional: contratos y ejecución simulada, regresión acumulada."""
from verificar_respuesta_libre_aclaracion import *
from verificar_aplicabilidad_documental import DOC, GOOD, SCOPE_RULE, SCHEMA_RULE, op_review, validate
from verificar_conteo_sla_documentado import sla_query, sla_generation, SLA_SCOPE, SLA_SCHEMA, SLA_DEP, SLA_Q
from backend.app.services.structured_sql_service import ConditionalRuleRequired, compile_structured_query
from verificar_representacion_sql import gm, sm
from soporte_citas_sql import validating, with_unit_classification  # revisión 16 (M16)

class ConditionalRepairTests(unittest.TestCase):
    def multivalue(self):
        query=sla_query()
        query.criteria[-1].conditions[0].values=['2','8','24','48']
        return query

    def test_multiple_documentary_targets_require_full_representation(self):
        with self.assertRaises(ConditionalRuleRequired):
            compile_structured_query(self.multivalue(),SLA_SCOPE,SLA_SCHEMA,SLA_DEP)

    def test_user_multivalue_is_not_misclassified_as_documentary(self):
        scope=copy.deepcopy(SLA_SCOPE);scope['criteria']['sla_rule']['origin']='user'
        with self.assertRaises(ValueError) as caught:
            compile_structured_query(self.multivalue(),scope,SLA_SCHEMA,SLA_DEP)
        self.assertNotIsInstance(caught.exception,ConditionalRuleRequired)

    def test_scalar_documentary_target_still_compiles(self):
        self.assertIn('> 8',compile_structured_query(sla_query(),SLA_SCOPE,SLA_SCHEMA,SLA_DEP)['sql'])

    def test_repair_contract_prohibits_return_to_scalar(self):
        obj=gm.TextToSQLService.__new__(gm.TextToSQLService);obj.model='mock'
        parse=Mock(return_value=SimpleNamespace(output_parsed=None))
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=parse))
        question='Cuenta los registros.'+MARKER+json.dumps(SCOPE_RULE)
        with patch.object(gm,'build_sql_context',return_value='fixture'):
            obj.repair(question,'test','', 'multiple objectives',dependency_context=DOC,
                       requires_full_sql=True)
        args=parse.call_args.kwargs;fmt=args['text_format']
        data={'answerable':True,'sql':GOOD,'tables_used':['ops.records'],
              'explanation':'Conteo','structured_query':None}
        self.assertIsNone(fmt.model_validate(data).structured_query)
        data['structured_query']=sla_query().model_dump()
        with self.assertRaises(Exception):fmt.model_validate(data)
        payload=json.loads(args['input'][-1]['content'])
        self.assertEqual(payload['generation_mode'],'sql')
        self.assertEqual(payload['dependency_context'],DOC)
        developer=next(item['content'] for item in args['input'] if item['role']=='developer')
        self.assertIn(json.dumps(SCOPE_RULE['criteria']),developer)

    def service(self, repaired):
        obj=sm.SQLService.__new__(sm.SQLService)
        obj.text_to_sql=SimpleNamespace(generate=Mock(return_value=sla_generation(self.multivalue())),
                                       repair=Mock(return_value=repaired))
        return obj

    def test_scalar_repair_never_reaches_database(self):
        obj=self.service(sla_generation())
        with patch.object(sm,'get_domain_schema',return_value=SLA_SCHEMA),patch.object(sm,'execute_read_only_sql') as execute:
            with self.assertRaises(ConditionalRuleRequired):obj.ask(SLA_Q+MARKER+json.dumps(SLA_SCOPE),'cobalto',SLA_DEP)
        execute.assert_not_called()
        self.assertTrue(obj.text_to_sql.repair.call_args.kwargs['requires_full_sql'])

    def test_full_repair_is_revalidated_and_executes_once(self):
        sql="SELECT COUNT(*) AS count FROM support.cases WHERE priority = CASE WHEN priority = 'HIGH' THEN 'HIGH' ELSE NULL END;"
        repaired=gm.SQLGenerationResult(answerable=True,sql=sql,structured_query=None,
                                      tables_used=['support.cases'],explanation='fixture')
        obj=self.service(repaired)
        execute=Mock(return_value={'tables_used':['support.cases'],'columns':['count'],'rows':[{'count':2}],'row_count':1,'truncated':False})
        with patch.object(sm,'get_domain_schema',return_value=SLA_SCHEMA),patch.object(sm,'execute_read_only_sql',execute),patch.object(sm,'validate_sql'),patch.object(sm,'validate_sql_semantics') as semantic,patch.object(sm,'validate_sql_operation') as operation:
            result=obj.ask(SLA_Q+MARKER+json.dumps(SLA_SCOPE),'cobalto',SLA_DEP)
        self.assertTrue(result['sql_repaired']);execute.assert_called_once()
        semantic.assert_called_once()

    @unittest.skip("ARCHIVADA (revisión 18): contrato documental de la operación retirado; sustituta: ReglasOperationContractTests")
    def test_documentary_review_contract_only_accepts_documentary_keys_and_qualified_columns(self):
        gen=validate(op_review())
        kwargs=gen.client.responses.parse.call_args.kwargs;fmt=validating(kwargs['text_format'],kwargs)
        data=op_review().model_dump()
        fmt.model_validate(data)
        data['documentary_applicability_checks'][0]['key']='population'
        with self.assertRaises(Exception):fmt.model_validate(data)
        data=op_review().model_dump()
        data['documentary_applicability_checks'][0]['applicability_columns']=['band']
        with self.assertRaises(Exception):fmt.model_validate(data)

if __name__=='__main__':unittest.main(verbosity=2)
