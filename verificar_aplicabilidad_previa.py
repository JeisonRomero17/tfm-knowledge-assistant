"""Aplicabilidad previa independiente de proyección y regresión acumulada."""
from verificar_reparacion_reglas_condicionales import *
from verificar_aplicabilidad_documental import DOC, GOOD, SCOPE_RULE, SCHEMA_RULE
from backend.app.services import text_to_sql_service as gm
from backend.app.services import sql_service as sm

class PredicatePreflightTests(unittest.TestCase):
    def item(self, **changes):
        data={'key':'rule','mode':'row_dependent','document_quotes':[DOC],
              'applicability_columns':['ops.records.band'],'selection_criterion_keys':[],
              'reason':'El objetivo depende del atributo.'}
        data.update(changes);return data
    def client(self, reviews):
        def parse(**kwargs):
            from openai.lib._pydantic import to_strict_json_schema
            schema=to_strict_json_schema(kwargs['text_format'])
            self.assertIn('reviews',schema['required'])
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate({'reviews':reviews}))
        return SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
    def review(self, items, scope=None):
        return gm.review_documentary_predicates(self.client(items),'mock',
            {'analysis_scope':scope or SCOPE_RULE,'dependency_context':None},SCHEMA_RULE)
    def test_row_dependency_with_literal_evidence_is_retained(self):
        self.assertEqual(self.review([self.item()])[0]['mode'],'row_dependent')
    def test_missing_and_duplicate_checks_are_rejected(self):
        for items in [[],[self.item(),self.item()]]:
            with self.subTest(items=items),self.assertRaisesRegex(ValueError,'exactamente'):self.review(items)
    def test_nonliteral_documentary_evidence_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'literales'):self.review([self.item(document_quotes=['Paráfrasis'])])
    def test_selection_requires_an_active_non_population_criterion(self):
        for keys in [[],['population'],['removed']]:
            with self.subTest(keys=keys),self.assertRaises(ValueError):self.review([self.item(mode='selection',selection_criterion_keys=keys)])
    def test_universal_cannot_declare_dependencies(self):
        with self.assertRaises(ValueError):self.review([self.item(mode='universal')])
    def test_no_documentary_criteria_adds_no_model_call(self):
        scope=copy.deepcopy(SCOPE_RULE);del scope['criteria']['rule']
        client=self.client([])
        self.assertEqual(gm.review_documentary_predicates(client,'mock',{'analysis_scope':scope},SCHEMA_RULE),[])
        client.responses.parse.assert_not_called()
    def generator(self, unavailable=False):
        obj=gm.TextToSQLService.__new__(gm.TextToSQLService);obj.model='mock'
        def parse(**kwargs):
            fmt=kwargs['text_format']
            if 'reviews' in fmt.model_fields:
                # Ajuste (formato por modo, E6 revisión 9): unavailable no declara
                # columnas de aplicabilidad, como ya exigía la revisión de operación.
                data={'reviews':[self.item(mode='unavailable',applicability_columns=[]) if unavailable else self.item()]}
            elif issubclass(fmt,gm.RequestedOutputPlan):
                data={'operation':'count','count_target':'rows','fields':[], 'unsupported_features':[], 'explanation':'Solo contar filas.'}
            else:
                data={'answerable':True,'structured_query':None,'sql':GOOD,'tables_used':['ops.records'],'explanation':'Conteo'}
            return SimpleNamespace(output_parsed=fmt.model_validate(data))
        obj.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        return obj
    def test_dependency_overrides_output_plan_that_omits_conditional_feature(self):
        obj=self.generator()
        with patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=SCHEMA_RULE):
            result=obj.generate('Cuenta.'+MARKER+json.dumps(SCOPE_RULE),'test')
        self.assertTrue(result._requires_full_sql)
        args=obj.client.responses.parse.call_args.kwargs
        payload=json.loads(args['input'][-1]['content'])
        self.assertEqual(payload['generation_mode'],'sql')
        self.assertIn('conditional_rule',payload['requested_output']['unsupported_features'])
        self.assertEqual(payload['documentary_predicate_reviews'][0]['mode'],'row_dependent')
    def test_unavailable_rule_stops_before_sql_generation(self):
        obj=self.generator(True)
        with patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=SCHEMA_RULE):
            result=obj.generate('Cuenta.'+MARKER+json.dumps(SCOPE_RULE),'test')
        self.assertFalse(result.answerable);self.assertEqual(obj.client.responses.parse.call_count,1)
    def test_scalar_sql_failure_retains_full_sql_requirement_for_repair(self):
        generated=gm.SQLGenerationResult(answerable=True,structured_query=None,
            sql='SELECT COUNT(*) FROM ops.records WHERE elapsed > 5;',tables_used=['ops.records'],explanation='fixture')
        object.__setattr__(generated,'_requires_full_sql',True)
        obj=sm.SQLService.__new__(sm.SQLService)
        obj.text_to_sql=SimpleNamespace(generate=Mock(return_value=generated),repair=Mock(return_value=generated))
        with patch.object(sm,'validate_sql'),patch.object(sm,'validate_sql_semantics',side_effect=ValueError('Dependencia perdida')),patch.object(sm,'execute_read_only_sql') as execute:
            with self.assertRaises(ValueError):obj.ask('Cuenta.'+MARKER+json.dumps(SCOPE_RULE),'test')
        self.assertTrue(obj.text_to_sql.repair.call_args.kwargs['requires_full_sql'])
        execute.assert_not_called()
    def test_repair_cannot_return_a_structure_after_preflight(self):
        from verificar_conteo_sla_documentado import sla_generation
        generated=gm.SQLGenerationResult(answerable=True,structured_query=None,sql=GOOD,tables_used=['ops.records'],explanation='fixture')
        object.__setattr__(generated,'_requires_full_sql',True)
        obj=sm.SQLService.__new__(sm.SQLService)
        obj.text_to_sql=SimpleNamespace(generate=Mock(return_value=generated),repair=Mock(return_value=sla_generation()))
        with patch.object(obj,'_execute_checked',side_effect=ValueError('Rechazado')) as checked:
            with self.assertRaises(ConditionalRuleRequired):obj.ask('Cuenta.','test')
        self.assertEqual(checked.call_count,1)

if __name__=='__main__':unittest.main(verbosity=2)
