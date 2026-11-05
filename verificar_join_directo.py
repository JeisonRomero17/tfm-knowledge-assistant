"""Regresión: formato inicial limitado a las columnas de la entidad base."""
from verificar_sql_relaciones import *
from pydantic import ValidationError
from backend.app.services.text_to_sql_service import initial_generation_format
from backend.app.models.sql_models import SQLStructuredQuery

class DirectJoinTests(unittest.TestCase):
    def fmt(self,schema=None,scope=None):
        return initial_generation_format({'analysis_scope':scope or copy.deepcopy(SCOPE)},schema or copy.deepcopy(RS))

    def test_initial_format_rejects_recorded_related_projection(self):
        fmt=self.fmt()
        with self.assertRaises(ValidationError):fmt.model_validate(bad().model_dump())
        self.assertEqual(fmt.model_validate(good().model_dump()).sql,SQL)

    def test_initial_format_preserves_simple_list_limit_and_order(self):
        fmt=self.fmt();g=bad();g.structured_query.columns=['case_id'];result=fmt.model_validate(g.model_dump())
        self.assertEqual(result.structured_query.limit,3)
        # Contrato de ordenación explícita: un nombre sin dirección es asc.
        self.assertEqual([item.model_dump() for item in result.structured_query.order_by],
                         [{'column':'case_id','direction':'asc'}])
        sql=compile_structured_query(result.structured_query,SCOPE,RS)['sql']
        self.assertTrue(sql.endswith('ORDER BY "case_id"\nLIMIT 3;'))

    def test_count_and_not_answerable_remain_supported(self):
        fmt=self.fmt();g=bad();g.structured_query.operation='count';g.structured_query.columns=[]
        g.structured_query.order_by=[];g.structured_query.limit=None
        result=fmt.model_validate(g.model_dump())
        self.assertEqual(compile_structured_query(result.structured_query,SCOPE,RS)['sql'],'SELECT COUNT(*) AS count\nFROM support.cases;')
        g=good();g.answerable=False;g.sql='';g.tables_used=[]
        self.assertFalse(fmt.model_validate(g.model_dump()).answerable)

    def test_related_order_by_is_not_offered_in_simple_format(self):
        g=bad();g.structured_query.columns=['case_id'];g.structured_query.order_by=['agent_name']
        with self.assertRaises(ValidationError):self.fmt().model_validate(g.model_dump())

    def test_dynamic_columns_do_not_leak_between_entities_or_mutate_global_model(self):
        before=SQLGenerationResult.model_json_schema();schema=copy.deepcopy(RS)
        agent_scope=copy.deepcopy(SCOPE);agent_scope['entity']='support.agents'
        fmt=self.fmt(schema,agent_scope);g=bad();g.structured_query.columns=['agent_name'];g.structured_query.order_by=[]
        self.assertEqual(fmt.model_validate(g.model_dump()).structured_query.columns,['agent_name'])
        with self.assertRaises(ValidationError):self.fmt().model_validate(g.model_dump())
        self.assertEqual(SQLGenerationResult.model_json_schema(),before)
        self.assertEqual(SQLStructuredQuery.model_validate(g.structured_query.model_dump()).columns,['agent_name'])

    def test_unknown_table_or_cross_domain_cannot_build_format(self):
        for scope in ({**SCOPE,'entity':'private.secret'},{**SCOPE,'domain':'other'}):
            with self.subTest(scope=scope),self.assertRaises(ValueError):self.fmt(scope=scope)
        self.assertIs(initial_generation_format({'analysis_scope':None},{}),SQLGenerationResult)

    def test_openai_strict_schema_contains_only_local_columns_and_keeps_raw_branch(self):
        from openai.lib._pydantic import to_strict_json_schema
        schema=to_strict_json_schema(self.fmt())
        columns=schema['$defs']['EntityStructuredQuery']['properties']['columns']['items']['enum']
        self.assertIn('case_id',columns);self.assertNotIn('agent_name',columns)
        self.assertIn({'type':'null'},schema['properties']['structured_query']['anyOf'])
        self.assertIn('sql',schema['required'])

    def test_generate_uses_dynamic_format_in_single_model_call_then_executes_join(self):
        g=gm.TextToSQLService.__new__(gm.TextToSQLService);g.model='mock'
        def parse(**kwargs):
            fmt=kwargs['text_format']
            with self.assertRaises(ValidationError):fmt.model_validate(bad().model_dump())
            return SimpleNamespace(output_parsed=fmt.model_validate(good().model_dump()))
        g.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        with patch.object(gm,'plan_requested_output',return_value=None), patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=RS) as lookup:
            generation=g.generate(QUESTION,'cobalto')
        g.client.responses.parse.assert_called_once();lookup.assert_called_once()
        helper=RelatedSQLTests();self.addCleanup(helper.doCleanups)
        obj,execute,review=helper.fixture(generation)
        result=obj.ask(QUESTION,'cobalto')
        self.assertFalse(result['sql_repaired']);self.assertEqual(result['row_count'],3)
        obj.text_to_sql.repair.assert_not_called();execute.assert_called_once();review.assert_called_once()

if __name__=='__main__':unittest.main(verbosity=2)
