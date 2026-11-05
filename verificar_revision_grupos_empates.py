"""Revisor de agrupación y desempates. SQL local real, respuestas LLM simuladas."""
from verificar_errores_openai import *
from verificar_identidad_agrupacion import identity_review, BAD_GROUP_SQL
import sqlite3

LOG_SQL="""SELECT COALESCE(a.agent_name, 'Sin asignar') AS agent_name,
COUNT(*) AS assigned_cases_count
FROM support.cases c LEFT JOIN support.agents a
ON a.agent_id = c.assigned_agent_id
GROUP BY c.assigned_agent_id, a.agent_name
ORDER BY assigned_cases_count DESC, c.assigned_agent_id NULLS FIRST, a.agent_name ASC"""

class GroupingTieReviewTests(unittest.TestCase):
    def database(self):
        db=sqlite3.connect(':memory:');self.addCleanup(db.close)
        db.execute("ATTACH DATABASE ':memory:' AS support")
        db.executescript("""CREATE TABLE support.agents(agent_id INTEGER PRIMARY KEY,agent_name TEXT);
CREATE TABLE support.cases(case_id INTEGER PRIMARY KEY,assigned_agent_id INTEGER);
INSERT INTO support.agents VALUES(1,'Ana'),(2,'Ana'),(3,'Sin asignar');
INSERT INTO support.cases VALUES(1,1),(2,1),(3,2),(4,NULL),(5,3);""")
        return db
    def test_recorded_group_keeps_homonyms_and_null_label_separate(self):
        rows=self.database().execute(LOG_SQL).fetchall()
        self.assertEqual(len(rows),4)
        self.assertEqual(rows.count(('Sin asignar',1)),2)
        self.assertIn(('Ana',2),rows);self.assertIn(('Ana',1),rows)
    def test_group_only_by_label_still_merges_entities(self):
        db=self.database()
        self.assertEqual(len(db.execute(BAD_GROUP_SQL).fetchall()),2)
        self.assertEqual(len(db.execute(LOG_SQL).fetchall()),4)
    def test_secondary_order_preserves_descending_counts(self):
        db=self.database()
        rows=db.execute(LOG_SQL).fetchall()
        counts=[count for _,count in rows]
        self.assertEqual(counts,sorted(counts,reverse=True))
        self.assertEqual(sorted(rows),sorted(db.execute(LOG_SQL.split('ORDER BY')[0]+'ORDER BY assigned_cases_count DESC').fetchall()))
    def test_primary_wrong_order_can_break_requested_count_order(self):
        db=self.database()
        sql=LOG_SQL.split('ORDER BY')[0]+'ORDER BY c.assigned_agent_id DESC, assigned_cases_count DESC'
        counts=[r[1] for r in db.execute(sql).fetchall()]
        self.assertNotEqual(counts,sorted(counts,reverse=True))
    def test_model_receives_partition_and_tie_rules(self):
        from verificar_identidad_agrupacion import vm, GROUP_Q, SCOPE, RS
        decision=identity_review(True,['GROUP BY c.assigned_agent_id, a.agent_name'],sql=LOG_SQL)
        client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=decision))))
        obj=SimpleNamespace(client=client,model='mock')
        vm.validate_sql_operation(obj,GROUP_Q,SCOPE,RS,LOG_SQL,[],'cobalto')
        payload=str(client.responses.parse.call_args)
        self.assertIn('PARTICIÓN DE GRUPOS',payload)
        self.assertIn('ORDENACIÓN Y EMPATES',payload)
        self.assertIn('No las trates',payload)
    def test_recorded_query_executes_once_without_repair_when_review_accepts(self):
        from verificar_identidad_agrupacion import vm, sm, GROUP_Q, SCOPE, RS, MARKER, good, RelatedSQLTests, identity_review
        candidate=good();candidate.sql=LOG_SQL
        helper=RelatedSQLTests();self.addCleanup(helper.doCleanups)
        obj,execute,_=helper.fixture(candidate,candidate)
        obj.text_to_sql.model='mock'
        obj.text_to_sql.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(
            return_value=SimpleNamespace(output_parsed=identity_review(True,['GROUP BY c.assigned_agent_id, a.agent_name'],sql=LOG_SQL)))))
        with patch.object(sm,'validate_sql_semantics',side_effect=lambda **kw:vm.validate_sql_operation(
                kw['generator'],GROUP_Q,SCOPE,RS,kw['sql'],[],'cobalto')):
            result=obj.ask(GROUP_Q+MARKER+json.dumps(SCOPE),'cobalto')
        self.assertFalse(result['sql_repaired'])
        execute.assert_called_once();obj.text_to_sql.repair.assert_not_called()
    def test_review_rejection_is_never_overridden_by_new_rules(self):
        from verificar_identidad_agrupacion import GroupIdentityTests, identity_review
        decision=identity_review(False,[])
        with self.assertRaises(ValueError):GroupIdentityTests().validate(decision,BAD_GROUP_SQL)

if __name__=='__main__':unittest.main(verbosity=2)
