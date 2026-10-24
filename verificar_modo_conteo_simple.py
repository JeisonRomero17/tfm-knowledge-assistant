"""Conteo total descrito como métrica: estructurado sin debilitar conteos complejos."""
from verificar_evidencia_criterios_sql import *
from verificar_representacion_sql import RepresentationTests, RequestedOutputPlan, RequestedOutputField, gm, bad, RS, SCOPE, MARKER, compile_structured_query, RelatedSQLTests, sm

COUNT_Q='¿Cuántos casos hay en total en esa misma población, sin agrupar por agente?'
def metric_plan(**changes):
    data=dict(operation='count',fields=[RequestedOutputField(request_quote=COUNT_Q,
        columns=[],resolved=True,derivation='aggregate')],unsupported_features=[],explanation='COUNT(*) simple.')
    data.update(changes)
    return RequestedOutputPlan(**data)
def structured_count():
    g=bad();g.structured_query.operation='count';g.structured_query.columns=[]
    g.structured_query.order_by=[];g.structured_query.limit=None
    return g

class SimpleCountModeTests(unittest.TestCase):
    def test_recorded_count_metric_selects_structured_mode(self):
        helper=RepresentationTests()
        result,calls=helper.generate(COUNT_Q,metric_plan(),structured_count())
        self.assertEqual(json.loads(calls[-1]['input'][-1]['content'])['generation_mode'],'structured')
        self.assertEqual(result.structured_query.operation,'count')
        self.assertEqual(compile_structured_query(result.structured_query,SCOPE,RS)['sql'],
                         'SELECT COUNT(*) AS count\nFROM support.cases;')
    def test_recorded_count_executes_once_without_repair(self):
        result,_=RepresentationTests().generate(COUNT_Q,metric_plan(),structured_count())
        helper=RelatedSQLTests();self.addCleanup(helper.doCleanups)
        obj,execute,_=helper.fixture(result)
        with patch.object(sm,'validate_sql_operation'):
            response=obj.ask(COUNT_Q+MARKER+json.dumps(SCOPE),'cobalto')
        self.assertFalse(response['sql_repaired']);execute.assert_called_once()
        obj.text_to_sql.repair.assert_not_called()
    def test_complex_features_never_use_simple_count_exception(self):
        for feature in ['group_by','aggregation','distinct','subquery','computed_projection','offset','descending_order','explicit_null_order']:
            with self.subTest(feature=feature):
                fmt=gm.initial_generation_format({'analysis_scope':SCOPE},RS,metric_plan(unsupported_features=[feature]))
                with self.assertRaises(ValidationError):fmt.model_validate(structured_count().model_dump())
    def test_count_with_physical_metric_column_remains_sql(self):
        p=metric_plan();p.fields[0].columns=['support.cases.case_id']
        fmt=gm.initial_generation_format({'analysis_scope':SCOPE},RS,p)
        with self.assertRaises(ValidationError):fmt.model_validate(structured_count().model_dump())
    def test_count_by_category_with_metric_remains_sql(self):
        p=metric_plan();p.fields.append(RequestedOutputField(request_quote='estado',
            columns=['support.cases.status'],resolved=True))
        fmt=gm.initial_generation_format({'analysis_scope':SCOPE},RS,p)
        with self.assertRaises(ValidationError):fmt.model_validate(structured_count().model_dump())
    def test_multiple_metrics_and_unresolved_metric_are_not_simple(self):
        for variation in ['multiple','unresolved']:
            p=metric_plan()
            if variation=='multiple':p.fields.append(p.fields[0].model_copy())
            else:p.fields[0].resolved=False
            fmt=gm.initial_generation_format({'analysis_scope':SCOPE},RS,p)
            with self.subTest(variation=variation),self.assertRaises(ValidationError):
                fmt.model_validate(structured_count().model_dump())
    def test_other_and_list_aggregates_remain_sql(self):
        for operation in ['other','list']:
            fmt=gm.initial_generation_format({'analysis_scope':SCOPE},RS,metric_plan(operation=operation))
            with self.subTest(operation=operation),self.assertRaises(ValidationError):
                fmt.model_validate(structured_count().model_dump())
    def test_structured_metric_keeps_priority_selection(self):
        scope=copy.deepcopy(SCOPE)
        scope['criteria']['priority']={'statement':'Prioridad HIGH','origin':'user'}
        g=structured_count()
        binding=type(g.structured_query.criteria[0]).model_validate({
            'key':'priority','conditions':[{'kind':'column','column':'priority',
            'operator':'eq','values':['HIGH'],'duration':None,'value_quote':'HIGH'}]})
        g.structured_query.criteria.append(binding)
        fmt=gm.initial_generation_format({'analysis_scope':scope},RS,metric_plan())
        q=fmt.model_validate(g.model_dump()).structured_query
        sql=compile_structured_query(q,scope,RS)['sql']
        self.assertIn('COUNT(*)',sql);self.assertIn("""WHERE ("priority" = 'HIGH')""",sql)
    def test_plain_count_without_metric_keeps_existing_mode(self):
        p=metric_plan(fields=[])
        fmt=gm.initial_generation_format({'analysis_scope':SCOPE},RS,p)
        self.assertEqual(fmt.model_validate(structured_count().model_dump()).structured_query.operation,'count')

if __name__=='__main__':unittest.main(verbosity=2)
