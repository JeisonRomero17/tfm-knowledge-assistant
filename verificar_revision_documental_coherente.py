"""Contratos por modo y transmisión de aplicabilidad hasta revisión y reparación."""
from verificar_contrato_aplicabilidad import *
from verificar_aplicabilidad_documental import vm, op_review, DOC, GOOD, BAD, SCOPE_RULE, SCHEMA_RULE
from soporte_citas_sql import sql_refs, request_refs, request_sql, with_sql_refs, FOREIGN_CANDIDATE
from soporte_citas_sql import validating, with_unit_classification  # revisión 16 (M16)

class CoherentDocumentaryReviewTests(unittest.TestCase):
    def capture(self,scope=None):
        obj=SimpleNamespace(model='mock',client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=None)))))
        with self.assertRaises(ValueError):vm.validate_sql_operation(obj,'Cuenta.',scope or SCOPE_RULE,SCHEMA_RULE,GOOD,[],'test')
        kwargs=obj.client.responses.parse.call_args.kwargs
        return validating(kwargs['text_format'],kwargs)
    @unittest.skip("ARCHIVADA (revisión 18): modo declarado por la revisión de la operación (sin revisión de predicados) retirado; sustituta: ReglasPriorApplicabilityTests")
    def test_row_mode_cannot_contain_population_or_self_keys(self):
        fmt=self.capture();data=op_review().model_dump()
        fmt.model_validate(data)
        for key in ['population','rule']:
            data=op_review().model_dump();data['documentary_applicability_checks'][0]['selection_criterion_keys']=[key]
            with self.subTest(key=key),self.assertRaises(Exception):fmt.model_validate(data)
    @unittest.skip("ARCHIVADA (revisión 18): modo declarado por la revisión de la operación retirado; sustituta: ReglasPriorApplicabilityTests")
    def test_selection_mode_unavailable_without_independent_filter(self):
        data=op_review().model_dump();data['documentary_applicability_checks'][0]['mode']='selection'
        with self.assertRaises(Exception):self.capture().model_validate(data)
    def test_selection_mode_with_real_filter_preserves_valid_contract(self):
        scope=copy.deepcopy(SCOPE_RULE);scope['criteria']['band']={'statement':'Banda concreta.','origin':'user'}
        data=op_review().model_dump();item=data['documentary_applicability_checks'][0]
        item.update(mode='selection',selection_criterion_keys=['band'])
        self.capture(scope).model_validate(data)
    @unittest.skip("ARCHIVADA (revisión 18): modo declarado por la revisión de la operación retirado; sustituta: ReglasPriorApplicabilityTests")
    def test_universal_cannot_contain_attribute_dependencies(self):
        data=op_review().model_dump();data['documentary_applicability_checks'][0]['mode']='universal'
        with self.assertRaises(Exception):self.capture().model_validate(data)
    @unittest.skip("ARCHIVADA (revisión 18): variantes de modo en el esquema de la operación retiradas; sustituta: ReglasCheckFormatTests")
    def test_strict_sdk_schema_supports_mode_variants(self):
        from openai.lib._pydantic import to_strict_json_schema
        schema=to_strict_json_schema(self.capture().fmt)
        self.assertIn('documentary_rule_checks',schema['required'])
    def test_complete_generation_to_final_review_executes_once_with_prior_context(self):
        from verificar_aplicabilidad_previa import PredicatePreflightTests
        generator=PredicatePreflightTests().generator()
        parse_generation=generator.client.responses.parse.side_effect
        def parse(**kwargs):
            fmt=kwargs['text_format']
            if fmt.__name__ == 'SQLOperationReview':  # revisión 18: formato de la operación
                # Citas SQL como referencias a líneas del candidato recibido (soporte_citas_sql).
                return SimpleNamespace(output_parsed=validating(fmt,kwargs).model_validate(op_review(sql=request_sql(kwargs)).model_dump()))
            if fmt is vm.SQLCriteriaReview:
                data=with_sql_refs({'checks':[{'key':key,'covered':True,'sql_fragments':['FROM ops.records'],'reason':'fixture'} for key in SCOPE_RULE['criteria']]},request_sql(kwargs))
                return SimpleNamespace(output_parsed=validating(fmt,kwargs).model_validate(data))
            return parse_generation(**kwargs)
        generator.client.responses.parse.side_effect=parse;generator.repair=Mock()
        obj=sm.SQLService.__new__(sm.SQLService);obj.text_to_sql=generator
        execution={'tables_used':['ops.records'],'columns':['count'],'rows':[{'count':2}],'row_count':1,'truncated':False}
        with patch.object(gm,'build_sql_context',return_value='Texto'),patch.object(gm,'get_domain_schema',return_value=SCHEMA_RULE),patch.object(vm,'build_sql_context',return_value='Texto'),patch.object(vm,'get_domain_schema',return_value=SCHEMA_RULE),patch.object(sm,'validate_sql'),patch.object(sm,'execute_read_only_sql',return_value=execution) as db:
            result=obj.ask('Cuenta.'+MARKER+json.dumps(SCOPE_RULE),'test')
        db.assert_called_once();generator.repair.assert_not_called();self.assertFalse(result['sql_repaired'])
        final=generator.client.responses.parse.call_args.kwargs
        developer=next(x['content'] for x in final['input'] if x['role']=='developer')
        # Revisión 18: la revisión de predicados ya no va a la operación; su aplicabilidad la comprueba el backend.
        self.assertNotIn('prior_predicate_reviews',developer)
    def test_prior_review_does_not_override_failed_documentary_validation(self):
        from verificar_aplicabilidad_documental import generator
        gen=generator(op_review(False))
        with self.assertRaisesRegex(ValueError,'Aplicabilidad documental rechazada'):
            vm.validate_sql_operation(gen,'Cuenta.',SCOPE_RULE,SCHEMA_RULE,BAD,[],'test',documentary_predicate_reviews=[{'key':'rule','mode':'row_dependent'}])
    def test_real_repair_retains_review_in_payload_and_result(self):
        gen=gm.TextToSQLService.__new__(gm.TextToSQLService);gen.model='mock'
        data={'answerable':True,'sql':GOOD,'structured_query':None,'tables_used':['ops.records'],'explanation':'fixture'}
        def parse(**kwargs):
            actual=dict(data)
            if 'conditional_expressions' in kwargs['text_format'].model_fields:
                actual.update(sql='',sql_template='SELECT COUNT(*) AS count FROM ops.records WHERE elapsed > __formula_0__',
                    conditional_expressions=[{'expression_id':0,'branches':[
                        {'condition_sql':"band='A'",'result_sql':'5'},
                        {'condition_sql':"band='B'",'result_sql':'20'}]}])
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(actual))
        gen.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        reviews=[{'key':'rule','mode':'row_dependent'}]
        with patch.object(gm,'build_sql_context',return_value='Texto'):
            result=gen.repair('Cuenta.'+MARKER+json.dumps(SCOPE_RULE),'test',BAD,'Rechazado',requires_full_sql=True,documentary_predicate_reviews=reviews)
        self.assertEqual(result._documentary_predicate_reviews,reviews)
        payload=json.loads(gen.client.responses.parse.call_args.kwargs['input'][-1]['content'])
        self.assertEqual(payload['documentary_predicate_reviews'],reviews)

if __name__=='__main__':unittest.main(verbosity=2)
