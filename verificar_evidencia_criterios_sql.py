"""Validación semántica completa: citas de criterios con formato diferente."""
from verificar_revision_grupos_empates import *
from verificar_identidad_agrupacion import vm, SCOPE, RS, GROUP_Q, MARKER, identity_review, good, RelatedSQLTests, sm
from soporte_citas_sql import sql_refs

MULTILINE_SQL="""SELECT COALESCE(a.agent_name, 'Sin asignar') AS agent_name,
COUNT(*) AS case_count
FROM support.cases c
LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id
GROUP BY
 c.assigned_agent_id,
 a.agent_name
ORDER BY case_count DESC;"""

def criterion(fragment,covered=True,key='population',sql=MULTILINE_SQL):
    # El revisor cita líneas del candidato (soporte_citas_sql); un fragmento
    # ausente del candidato se representa como una referencia a otro candidato.
    from soporte_citas_sql import sql_refs
    return vm.CriterionSQLCheck(key=key,covered=covered,sql_lines=sql_refs(sql,fragment),reason='Evidencia del criterio.')

class CriteriaEvidenceFormatTests(unittest.TestCase):
    def validate(self,checks,sql=MULTILINE_SQL,scope=None):
        review=vm.SQLCriteriaReview(checks=checks)
        op=identity_review(True,['GROUP BY c.assigned_agent_id, a.agent_name'],sql)
        g=SimpleNamespace(model='mock',client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[
            SimpleNamespace(output_parsed=review),SimpleNamespace(output_parsed=op)]))))
        with patch.object(vm,'build_sql_context',return_value=RS):
            vm.validate_sql_semantics(g,GROUP_Q+MARKER+json.dumps(scope or SCOPE),'cobalto',sql,None)
        return g
    def test_multiline_population_evidence_reaches_operation_review(self):
        g=self.validate([criterion('GROUP BY c.assigned_agent_id, a.agent_name')])
        self.assertEqual(g.client.responses.parse.call_count,2)
    def test_tabs_and_punctuation_spacing_are_accepted_for_criteria(self):
        # La expresión citada (code) se coteja por lexemas: el espaciado no cuenta.
        self.validate([criterion('GROUP\tBY c . assigned_agent_id , a . agent_name')])
    def test_all_fragments_are_checked(self):
        check=criterion('FROM support.cases c')
        check.sql_lines.append(vm.SQLLineRef(**sql_refs(MULTILINE_SQL,'FROM invented.table')[0]))
        with self.assertRaisesRegex(ValueError,'evidencia SQL no verificable'):self.validate([check])
    def test_code_inside_comment_or_string_is_not_criterion_evidence(self):
        # Mismo rechazo que antes del contrato por referencias, incluido el
        # caso del literal en una línea que también tiene código.
        fragment='WHERE c.priority = 1'
        for suffix in [" -- WHERE c.priority = 1"," /* WHERE c.priority = 1 */"," SELECT 'WHERE c.priority = 1';"]:
            sql=MULTILINE_SQL+suffix
            with self.subTest(suffix=suffix),self.assertRaisesRegex(ValueError,'no aparece como código'):
                self.validate([criterion(fragment,sql=sql)],sql)
    def test_quoted_values_and_identifiers_remain_exact(self):
        for fragment in ["'Sin  asignar'",'"agent_name"',"COUNT(*) AS other_count"]:
            with self.subTest(fragment=fragment),self.assertRaisesRegex(ValueError,'evidencia SQL no verificable'):
                self.validate([criterion(fragment)])
    def test_uncovered_or_missing_criterion_stays_blocked(self):
        for checks in [[],[criterion('FROM support.cases c',covered=False)]]:
            with self.subTest(checks=checks),self.assertRaises(ValueError):self.validate(checks)
    def test_missing_priority_not_excused_by_valid_population(self):
        scope=copy.deepcopy(SCOPE)
        scope['criteria']['priority']={'statement':'Prioridad HIGH','origin':'user'}
        with self.assertRaisesRegex(ValueError,'sin revisar'):
            self.validate([criterion('FROM support.cases c')],scope=scope)
    def test_actual_full_validation_executes_without_sql_repair(self):
        candidate=good();candidate.sql=MULTILINE_SQL
        helper=RelatedSQLTests();self.addCleanup(helper.doCleanups)
        obj,execute,_=helper.fixture(candidate,candidate)
        obj.text_to_sql.model='mock'
        obj.text_to_sql.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[
            SimpleNamespace(output_parsed=vm.SQLCriteriaReview(checks=[
                criterion('GROUP BY c.assigned_agent_id, a.agent_name')])),
            SimpleNamespace(output_parsed=identity_review(True,['GROUP BY c.assigned_agent_id, a.agent_name'],MULTILINE_SQL))
        ])))
        with patch.object(sm,'validate_sql_semantics',side_effect=vm.validate_sql_semantics),patch.object(vm,'build_sql_context',return_value=RS):
            result=obj.ask(GROUP_Q+MARKER+json.dumps(SCOPE),'cobalto')
        self.assertFalse(result['sql_repaired']);execute.assert_called_once()
        obj.text_to_sql.repair.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
