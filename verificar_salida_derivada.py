"""Regresión: derivación SQL y etiquetas de nulos no son datos ausentes."""
from verificar_representacion_sql import *
import backend.app.services.analysis_state_service as am

GROUP_Q='Para todos los casos de soporte de Cobalto, muestra cuántos tiene asignados cada agente, incluyendo los casos sin agente como «Sin asignar», ordenados por cantidad descendente.'
GROUP_SQL="""SELECT CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'
ELSE a.agent_name END AS agent_name, COUNT(*) AS case_count
FROM support.cases AS c LEFT JOIN support.agents AS a ON c.assigned_agent_id = a.agent_id
GROUP BY c.assigned_agent_id, a.agent_name ORDER BY case_count DESC;"""

def group_plan(resolved=True):
    return RequestedOutputPlan(operation='other',unsupported_features=['group_by','aggregation','descending_order'],
        explanation='Agrupación por agente con etiqueta de ausencia de asignación.',fields=[
        RequestedOutputField(request_quote='cada agente, incluyendo los casos sin agente como «Sin asignar»',
            columns=['support.cases.assigned_agent_id','support.agents.agent_name'],resolved=resolved,
            derivation='null_label' if resolved else 'none'),
        RequestedOutputField(request_quote='cuántos tiene asignados cada agente',columns=[],resolved=True,derivation='aggregate')])

class DerivedOutputTests(unittest.TestCase):
    def generate(self,plans):
        g=gm.TextToSQLService.__new__(gm.TextToSQLService);g.model='mock';queue=iter(plans);calls=[]
        def parse(**kwargs):
            calls.append(copy.deepcopy(kwargs))
            data=next(queue).model_dump() if issubclass(kwargs['text_format'],RequestedOutputPlan) else SQLGenerationResult(
                answerable=True,structured_query=None,sql=GROUP_SQL,tables_used=['support.cases','support.agents'],explanation='Conteo por agente.').model_dump()
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))
        g.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        with patch.object(gm,'build_sql_context',return_value='fixture'),patch.object(gm,'get_domain_schema',return_value=RS):
            out=g.generate(GROUP_Q+MARKER+json.dumps(SCOPE),'cobalto')
        return out,calls
    def test_null_label_and_count_generate_join_without_repair(self):
        result,calls=self.generate([group_plan()]);self.assertTrue(result.answerable);self.assertEqual(len(calls),2)
        payload=json.loads(calls[-1]['input'][-1]['content']);self.assertEqual(payload['generation_mode'],'sql')
        helper=RelatedSQLTests();self.addCleanup(helper.doCleanups);obj,execute,review=helper.fixture(result)
        out=obj.ask(GROUP_Q+MARKER+json.dumps(SCOPE),'cobalto')
        self.assertFalse(out['sql_repaired']);self.assertEqual(sum(r['case_count'] for r in out['rows']),4)
        self.assertIn({'agent_name':'Sin asignar','case_count':1},out['rows'])
        obj.text_to_sql.repair.assert_not_called();execute.assert_called_once();review.assert_called_once()
    def test_recorded_false_unavailability_with_columns_has_one_internal_correction(self):
        result,calls=self.generate([group_plan(False),group_plan()])
        self.assertTrue(result.answerable);self.assertEqual(len(calls),3)
        feedback=json.loads(calls[1]['input'][-1]['content'])
        self.assertIn('transformación SQL no significa ausencia',feedback['validation_error'])
        self.assertEqual(feedback['current_question'],GROUP_Q)
    def test_repeated_contradiction_is_blocked_without_generation(self):
        with self.assertRaisesRegex(ValueError,'contradiciendo'):self.generate([group_plan(False),group_plan(False)])
    def test_correction_can_confirm_genuinely_missing_data(self):
        missing=group_plan(False)
        for f in missing.fields:f.columns=[];f.resolved=False;f.derivation='none'
        missing.explanation='Falta una definición imprescindible.'
        result,calls=self.generate([group_plan(False),missing])
        self.assertFalse(result.answerable);self.assertEqual(result.sql,'');self.assertEqual(len(calls),2)
    def test_real_missing_field_does_not_trigger_correction(self):
        missing=group_plan(False)
        missing.fields=missing.fields[:1];missing.fields[0].columns=[]
        result,calls=self.generate([missing]);self.assertFalse(result.answerable);self.assertEqual(len(calls),1)
    def test_null_label_forces_sql_even_without_grouping_or_other_features(self):
        plan=group_plan();plan.operation='list';plan.unsupported_features=[];plan.fields=plan.fields[:1]
        fmt=gm.initial_generation_format({'analysis_scope':SCOPE},RS,plan)
        with self.assertRaises(ValidationError):fmt.model_validate(bad().model_dump())
    def test_grouping_preserves_agents_with_equal_names_and_unassigned_label_collision(self):
        db=sqlite3.connect(':memory:');self.addCleanup(db.close);db.execute("ATTACH DATABASE ':memory:' AS support")
        db.executescript('''CREATE TABLE support.agents(agent_id INTEGER PRIMARY KEY,agent_name TEXT);
        CREATE TABLE support.cases(case_id INTEGER PRIMARY KEY,assigned_agent_id INTEGER);
        INSERT INTO support.agents VALUES(1,'Ana'),(2,'Ana'),(3,'Sin asignar'),(4,'Sin casos');
        INSERT INTO support.cases VALUES(1,1),(2,1),(3,2),(4,NULL),(5,3);''')
        rows=db.execute(GROUP_SQL).fetchall()
        self.assertEqual(len(rows),4);self.assertEqual(sum(r[1] for r in rows),5)
        self.assertIn(('Ana',2),rows);self.assertIn(('Ana',1),rows)
        self.assertEqual(rows.count(('Sin asignar',1)),2)
        self.assertNotIn(('Sin casos',0),rows)
    def test_state_reviewer_can_reject_output_only_criterion_and_preserve_population(self):
        bad_state=clean_proposal([{'action':'set','key':'agent_assignment',
            'statement':'Casos agrupados por agente, incluyendo sin agente como Sin asignar.',
            'origin':'user','evidence_quote':'muestra cuántos tiene asignados cada agente'}])
        outputs=[bad_state,AnalysisStateReview(valid=False,errors=['agent_assignment describe agrupación y etiqueta, no pertenencia; omitir esa key.']),clean_proposal(),AnalysisStateReview(valid=True,errors=[])]
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[SimpleNamespace(output_parsed=o) for o in outputs])))
        state=AnalysisStateService(client,'mock').resolve(GROUP_Q,{'turns':[]},CATALOG)
        self.assertEqual(set(state['scopes'][0]['criteria']),{'population'})
        self.assertEqual(client.responses.parse.call_count,4)
        self.assertIn('con independencia del nombre de la key',am.STATE_REVIEW_PROMPT)
    def test_legitimate_assignment_filter_is_not_blacklisted(self):
        change=clean_proposal([{'action':'set','key':'agent_assignment','statement':'Solo casos con agente asignado.',
            'origin':'user','evidence_quote':'solo casos con agente asignado'}])
        state=merge_analysis_change(None,change,GROUP_Q+' solo casos con agente asignado',CATALOG)
        self.assertIn('agent_assignment',state['scopes'][0]['criteria'])
    def test_unknown_derivation_and_null_label_without_source_are_rejected(self):
        with self.assertRaises(ValidationError):RequestedOutputField(request_quote='campo',columns=[],resolved=True,derivation='invented')
        invalid=group_plan();invalid.fields[0].columns=[]
        with self.assertRaisesRegex(ValueError,'columnas físicas'):self.generate([invalid])

if __name__=='__main__':unittest.main(verbosity=2)
