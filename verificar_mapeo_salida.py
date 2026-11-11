"""Regresión acumulada: resolver campos físicos antes de generar SQL."""
from verificar_cita_alcance_actual import *
from backend.app.services.text_to_sql_service import RequestedOutputField, RequestedOutputPlan, plan_requested_output
from openai.lib._pydantic import to_strict_json_schema


def mapping():
    return RequestedOutputPlan(operation='list',unsupported_features=[],explanation='Identificador del caso y nombre del agente.',fields=[
        RequestedOutputField(request_quote='su identificador',columns=['support.cases.case_id'],resolved=True),
        RequestedOutputField(request_quote='el nombre del agente asignado',columns=['support.agents.agent_name'],resolved=True)])


class OutputMappingTests(unittest.TestCase):
    def payload(self):return gm.build_sql_request_payload(QUESTION,'cobalto',None,'fixture')
    def model(self,plan=None):
        g=gm.TextToSQLService.__new__(gm.TextToSQLService);g.model='mock';calls=[]
        def parse(**kwargs):
            calls.append(kwargs)
            if issubclass(kwargs['text_format'],RequestedOutputPlan):
                return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate((plan or mapping()).model_dump()))
            fmt=kwargs['text_format']
            # El ID del agente no puede sustituir su nombre en la representación simple.
            substitute=bad();substitute.structured_query.columns=['case_id','assigned_agent_id']
            with self.assertRaises(ValidationError):fmt.model_validate(substitute.model_dump())
            return SimpleNamespace(output_parsed=fmt.model_validate(good().model_dump()))
        g.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        return g,calls
    def test_related_field_forces_raw_format_without_unsupported_features(self):
        fmt=gm.initial_generation_format(self.payload(),RS,mapping())
        substitute=bad();substitute.structured_query.columns=['case_id','assigned_agent_id']
        with self.assertRaises(ValidationError):fmt.model_validate(substitute.model_dump())
        self.assertIsNone(fmt.model_validate(good().model_dump()).structured_query)
    def test_real_generation_flow_maps_then_generates_join_without_repair(self):
        g,calls=self.model()
        with patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=RS):result=g.generate(QUESTION,'cobalto')
        self.assertEqual(len(calls),2)
        payload=json.loads(calls[1]['input'][-1]['content'])
        self.assertEqual(payload['requested_output']['fields'][1]['columns'],['support.agents.agent_name'])
        helper=RelatedSQLTests();self.addCleanup(helper.doCleanups)
        obj,execute,review=helper.fixture(result);out=obj.ask(QUESTION,'cobalto')
        self.assertFalse(out['sql_repaired']);self.assertEqual(out['rows'][0]['agent_name'],'Agente A')
        obj.text_to_sql.repair.assert_not_called();execute.assert_called_once();review.assert_called_once()
    def test_unknown_field_stops_before_sql_generation(self):
        plan=mapping();plan.fields[1].resolved=False;plan.fields[1].columns=[];plan.explanation='No existe el dato.'
        g,calls=self.model(plan)
        with patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=RS):result=g.generate(QUESTION,'cobalto')
        self.assertFalse(result.answerable);self.assertEqual(result.sql,'');self.assertEqual(len(calls),1)
    def test_historical_quote_rejected_before_generation(self):
        plan=mapping();plan.fields[1].request_quote='sin limitar el conteo a los 3 mostrados'
        g,calls=self.model(plan)
        with patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=RS),self.assertRaisesRegex(ValueError,'cita literal'):g.generate(QUESTION,'cobalto')
        self.assertEqual(len(calls),1)
    def test_unauthorized_projection_mapping_rejected(self):
        plan=mapping();plan.fields[1].columns=['private.agents.agent_name'];g,calls=self.model(plan)
        with patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=RS),self.assertRaises(ValidationError):g.generate(QUESTION,'cobalto')
        self.assertEqual(len(calls),1)
    def test_empty_list_or_resolved_field_without_columns_rejected(self):
        for kind in ['empty_list','empty_columns']:
            plan=mapping()
            if kind=='empty_list':plan.fields=[]
            else:plan.fields[0].columns=[]
            g,calls=self.model(plan)
            with self.subTest(kind=kind),patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=RS),self.assertRaises(ValueError):g.generate(QUESTION,'cobalto')
            self.assertEqual(len(calls),1)
    def test_plain_list_count_and_other_operation_choose_expected_format(self):
        plan=mapping();plan.fields=plan.fields[:1]
        g=bad();g.structured_query.columns=['case_id']
        fmt=gm.initial_generation_format(self.payload(),RS,plan)
        self.assertEqual(fmt.model_validate(g.model_dump()).structured_query.limit,3)
        plan.operation='count';plan.fields=[]
        g.structured_query.operation='count';g.structured_query.columns=[];g.structured_query.order_by=[];g.structured_query.limit=None
        self.assertIsNotNone(gm.initial_generation_format(self.payload(),RS,plan).model_validate(g.model_dump()).structured_query)
        for op,requires in [('list',True),('other',False)]:
            plan.operation=op;plan.unsupported_features=['computed_projection'] if requires else []
            with self.assertRaises(ValidationError):gm.initial_generation_format(self.payload(),RS,plan).model_validate(g.model_dump())
    def test_projection_mapping_does_not_modify_selection_or_global_schema(self):
        payload=self.payload();before=copy.deepcopy(payload);schema=copy.deepcopy(RS);base=SQLGenerationResult.model_json_schema()
        gm.initial_generation_format(payload,schema,mapping())
        self.assertEqual(payload,before);self.assertEqual(schema,RS);self.assertEqual(base,SQLGenerationResult.model_json_schema())
    def test_reviewer_instructions_accept_implicit_asc_and_only_errors(self):
        self.assertIn('ORDER BY columna equivale a ORDER BY columna ASC',vm.OPERATION_REVIEW_PROMPT)
        # Batería r18: errors ya no es parte del esquema del modelo; la regla se aplica a issues.
        self.assertIn('issues contiene exclusivamente incumplimientos',vm.OPERATION_REVIEW_PROMPT)
    def test_planning_format_is_strict_and_scope_remains_separate(self):
        plan=mapping();g,calls=self.model(plan)
        with patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=RS):g.generate(QUESTION,'cobalto')
        schema=to_strict_json_schema(calls[0]['text_format']);self.assertFalse(schema['additionalProperties'])
        columns=schema['$defs']['AuthorizedOutputField']['properties']['columns']['items']['enum']
        self.assertIn('support.agents.agent_name',columns);self.assertNotIn('secret.agent_name',columns)
        self.assertEqual(self.payload()['analysis_scope']['criteria'],SCOPE['criteria'])
    def test_planning_failure_never_generates_sql(self):
        g,calls=self.model();g.client.responses.parse.side_effect=RuntimeError('mock unavailable')
        with patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=RS),self.assertRaises(RuntimeError):g.generate(QUESTION,'cobalto')
        self.assertEqual(g.client.responses.parse.call_count,1)

if __name__=='__main__':unittest.main(verbosity=2)
