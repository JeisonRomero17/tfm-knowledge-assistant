"""Regresión acumulada: elegir representación por capacidades concretas."""
from verificar_mapeo_salida import *

SIMPLE_QUESTION='Muéstrame hasta 3 identificadores de esos casos, ordenados por identificador ascendente. No necesito información del agente.'

def simple_plan():
    return RequestedOutputPlan(operation='list',fields=[RequestedOutputField(
        request_quote='identificadores de esos casos',columns=['support.cases.case_id'],resolved=True)],
        unsupported_features=[],explanation='Listado limitado ascendente de la tabla base.')

class RepresentationTests(unittest.TestCase):
    def generate(self,question,plan,generation):
        g=gm.TextToSQLService.__new__(gm.TextToSQLService);g.model='mock';calls=[]
        def parse(**kwargs):
            calls.append(kwargs)
            data=plan.model_dump() if issubclass(kwargs['text_format'],RequestedOutputPlan) else generation.model_dump()
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))
        g.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        with patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=RS):
            result=g.generate(question+MARKER+json.dumps(SCOPE),'cobalto')
        return result,calls
    def test_recorded_simple_list_is_generated_and_executed_structured(self):
        g=bad();g.structured_query.columns=['case_id']
        result,calls=self.generate(SIMPLE_QUESTION,simple_plan(),g)
        payload=json.loads(calls[-1]['input'][-1]['content']);self.assertEqual(payload['generation_mode'],'structured')
        helper=RelatedSQLTests();self.addCleanup(helper.doCleanups);obj,execute,_=helper.fixture(result)
        with patch.object(sm,'validate_sql_operation') as review:
            out=obj.ask(SIMPLE_QUESTION+MARKER+json.dumps(SCOPE),'cobalto')
        self.assertFalse(out['sql_repaired']);self.assertEqual(out['columns'],['case_id']);review.assert_called_once()
        sql=execute.call_args.kwargs['sql'];self.assertIn('ORDER BY "case_id"',sql);self.assertIn('LIMIT 3',sql);self.assertNotIn('JOIN',sql)
    def test_limit_asc_and_requires_sql_boolean_are_not_available_feature_values(self):
        for feature in ['limit','asc','ascending_order','requires_sql','join']:
            with self.subTest(feature=feature),self.assertRaises(ValidationError):
                RequestedOutputPlan(operation='list',fields=[],unsupported_features=[feature],explanation='')
        schema=to_strict_json_schema(RequestedOutputPlan)
        self.assertNotIn('requires_sql',schema['properties'])
    def test_explanation_does_not_choose_representation(self):
        plan=simple_plan();plan.explanation='El límite de 3 requiere SQL completo.'
        fmt=gm.initial_generation_format({'analysis_scope':SCOPE},RS,plan)
        g=bad();g.structured_query.columns=['case_id']
        self.assertIsNotNone(fmt.model_validate(g.model_dump()).structured_query)
    def test_related_name_still_forces_sql_without_complex_features(self):
        result,calls=self.generate(JOIN_QUESTION,mapping(),good())
        payload=json.loads(calls[-1]['input'][-1]['content'])
        self.assertEqual(payload['generation_mode'],'sql');self.assertIsNone(result.structured_query)
        self.assertIn('LEFT JOIN',result.sql)
    def test_descending_and_other_complex_features_still_force_sql(self):
        for feature in ['computed_projection','group_by','aggregation','distinct','subquery','offset','descending_order','explicit_null_order']:
            plan=simple_plan();plan.unsupported_features=[feature]
            fmt=gm.initial_generation_format({'analysis_scope':SCOPE},RS,plan)
            g=bad();g.structured_query.columns=['case_id']
            with self.subTest(feature=feature),self.assertRaises(ValidationError):fmt.model_validate(g.model_dump())
    def test_plain_count_remains_structured(self):
        plan=RequestedOutputPlan(operation='count',fields=[],unsupported_features=[],explanation='Conteo total.')
        g=bad();g.structured_query.operation='count';g.structured_query.columns=[];g.structured_query.order_by=[];g.structured_query.limit=None
        result,calls=self.generate('Cuenta todos los casos de Cobalto.',plan,g)
        self.assertEqual(json.loads(calls[-1]['input'][-1]['content'])['generation_mode'],'structured')
        self.assertEqual(compile_structured_query(result.structured_query,SCOPE,RS)['sql'],'SELECT COUNT(*) AS count\nFROM support.cases;')
    def test_feature_schema_is_strict_and_has_explicit_supported_case(self):
        self.assertIn("unsupported_features=[]",gm.OUTPUT_PLAN_PROMPT)
        self.assertIn('LIMIT',gm.OUTPUT_PLAN_PROMPT);self.assertIn('ASC SÍ están soportados',gm.OUTPUT_PLAN_PROMPT)
        self.assertIn('COUNT(*) simple también []',gm.OUTPUT_PLAN_PROMPT)
    def test_selection_is_unchanged_by_representation(self):
        before=copy.deepcopy(SCOPE)
        for plan in [simple_plan(),mapping()]:gm.initial_generation_format({'analysis_scope':SCOPE},RS,plan)
        self.assertEqual(SCOPE,before)

if __name__=='__main__':unittest.main(verbosity=2)
