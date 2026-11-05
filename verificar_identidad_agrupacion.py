"""Regresión acumulada: no fusionar entidades por nombres/etiquetas iguales."""
from verificar_limite_revision_seleccion import *

BAD_GROUP_SQL="""SELECT CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'
ELSE a.agent_name END AS agent_name, COUNT(*) AS case_count
FROM support.cases c LEFT JOIN support.agents a ON c.assigned_agent_id=a.agent_id
GROUP BY CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar' ELSE a.agent_name END
ORDER BY case_count DESC;"""
GOOD_GROUP_SQL=BAD_GROUP_SQL.replace('GROUP BY CASE','GROUP BY c.assigned_agent_id, CASE')


def identity_review(preserved=True,fragments=None,sql=GOOD_GROUP_SQL):
    # Las citas se dan como referencias a líneas del candidato `sql` (soporte_citas_sql);
    # un fragmento ausente de ese candidato se cita como otro candidato.
    from soporte_citas_sql import sql_refs
    return vm.SQLOperationReview(valid=True,errors=[],grouping_kind='entity',entity_grouping_checks=[vm.EntityGroupingCheck(
        entity='support.agents',identity_columns=['support.cases.assigned_agent_id'],preserved=preserved,
        identity_sql_lines=sql_refs(sql,*(fragments if fragments is not None else ['GROUP BY c.assigned_agent_id,'])),
        reason='La partición debe distinguir claves de agentes aunque coincidan nombres y etiquetas.')])

class GroupIdentityTests(unittest.TestCase):
    def validate(self,decision,sql=GOOD_GROUP_SQL):
        g=SimpleNamespace(model='mock',client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision)))))
        vm.validate_sql_operation(g,GROUP_Q,SCOPE,RS,sql,[],'cobalto')
        return g
    def test_entity_rejected_even_if_valid_flag_true_when_identity_not_preserved(self):
        with self.assertRaisesRegex(ValueError,'identidad preservada'):self.validate(identity_review(False,[]),BAD_GROUP_SQL)
    def test_entity_without_check_is_rejected(self):
        decision=vm.SQLOperationReview(valid=True,errors=[],grouping_kind='entity')
        with self.assertRaisesRegex(ValueError,'Falta comprobar la identidad'):self.validate(decision)
    def test_entity_check_requires_nonempty_literal_evidence(self):
        for fragments in [[],['GROUP BY invented.agent_key'],['']]:
            with self.subTest(fragments=fragments),self.assertRaises(ValueError):self.validate(identity_review(True,fragments))
        decision=identity_review();decision.entity_grouping_checks[0].identity_columns=[]
        with self.assertRaisesRegex(ValueError,'sin evidencia'):self.validate(decision)
    def test_correct_identity_group_is_accepted_without_showing_key(self):
        g=self.validate(identity_review());g.client.responses.parse.assert_called_once()
        select=GOOD_GROUP_SQL.split('FROM')[0];self.assertNotIn('AS agent_id',select)
    def test_state_categories_and_plain_list_do_not_require_entity_keys(self):
        for kind,sql in [('category','SELECT status, COUNT(*) FROM support.cases GROUP BY status;'),('none','SELECT case_id FROM support.cases LIMIT 3;')]:
            with self.subTest(kind=kind):self.validate(vm.SQLOperationReview(valid=True,errors=[],grouping_kind=kind),sql)
    def test_reviewer_errors_cannot_be_overridden_by_identity_check(self):
        decision=identity_review();decision.errors=['Falta filtro HIGH.']
        with self.assertRaisesRegex(ValueError,'Falta filtro HIGH'):self.validate(decision)
    def test_counterexample_equal_totals_hide_merged_entities(self):
        db=sqlite3.connect(':memory:');self.addCleanup(db.close);db.execute("ATTACH DATABASE ':memory:' AS support")
        db.executescript('''CREATE TABLE support.agents(agent_id INTEGER PRIMARY KEY,agent_name TEXT);
        CREATE TABLE support.cases(case_id INTEGER PRIMARY KEY,assigned_agent_id INTEGER);
        INSERT INTO support.agents VALUES(1,'Ana'),(2,'Ana'),(3,'Sin asignar');
        INSERT INTO support.cases VALUES(1,1),(2,1),(3,2),(4,NULL),(5,3);''')
        bad_rows=db.execute(BAD_GROUP_SQL).fetchall();good_rows=db.execute(GOOD_GROUP_SQL).fetchall()
        self.assertEqual(sum(r[1] for r in bad_rows),5);self.assertEqual(sum(r[1] for r in good_rows),5)
        self.assertEqual(sorted(bad_rows),[('Ana',3),('Sin asignar',2)])
        self.assertEqual(len(good_rows),4);self.assertIn(('Ana',2),good_rows);self.assertIn(('Ana',1),good_rows)
        self.assertEqual(good_rows.count(('Sin asignar',1)),2)
    def test_actual_operation_review_blocks_bad_query_and_existing_repair_fixes_it(self):
        bad=good();bad.sql=BAD_GROUP_SQL;fixed=good();fixed.sql=GOOD_GROUP_SQL
        helper=RelatedSQLTests();self.addCleanup(helper.doCleanups);obj,execute,_=helper.fixture(bad,fixed)
        obj.text_to_sql.model='mock'
        obj.text_to_sql.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[
            SimpleNamespace(output_parsed=identity_review(False,[])),SimpleNamespace(output_parsed=identity_review())])))
        def semantic(**kwargs):
            return vm.validate_sql_operation(kwargs['generator'],GROUP_Q,SCOPE,RS,kwargs['sql'],[],'cobalto')
        with patch.object(sm,'validate_sql_semantics',side_effect=semantic):result=obj.ask(GROUP_Q+MARKER+json.dumps(SCOPE),'cobalto')
        self.assertTrue(result['sql_repaired']);execute.assert_called_once();obj.text_to_sql.repair.assert_called_once()
        self.assertEqual(execute.call_args.kwargs['sql'],GOOD_GROUP_SQL)
    def test_repeated_bad_identity_never_reaches_database(self):
        bad=good();bad.sql=BAD_GROUP_SQL
        helper=RelatedSQLTests();self.addCleanup(helper.doCleanups);obj,execute,_=helper.fixture(bad,bad)
        obj.text_to_sql.model='mock';obj.text_to_sql.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=identity_review(False,[])))))
        with patch.object(sm,'validate_sql_semantics',side_effect=lambda **kw:vm.validate_sql_operation(kw['generator'],GROUP_Q,SCOPE,RS,kw['sql'],[],'cobalto')),self.assertRaises(ValueError):obj.ask(GROUP_Q+MARKER+json.dumps(SCOPE),'cobalto')
        execute.assert_not_called();obj.text_to_sql.repair.assert_called_once()
    def test_strict_review_schema_requests_explicit_grouping_evidence(self):
        schema=to_strict_json_schema(vm.SQLOperationReview)
        self.assertIn('grouping_kind',schema['required']);self.assertIn('entity_grouping_checks',schema['required'])
        self.assertIn('grouping_kind según la solicitud',vm.OPERATION_REVIEW_PROMPT)
        self.assertIn('COUNT(DISTINCT case_id)',vm.OPERATION_REVIEW_PROMPT)

if __name__=='__main__':unittest.main(verbosity=2)
