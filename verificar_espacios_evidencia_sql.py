"""Regresión acumulada: tolerar formato SQL sin cambiar tokens de evidencia."""
from verificar_identidad_agrupacion import *
from backend.app.services.sql_semantic_validator_service import sql_fragment_matches

RECORDED_SQL="""SELECT
  COALESCE(a.agent_name, 'Sin asignar') AS agent_name,
  c.assigned_agent_id,
  COUNT(*) AS case_count
FROM support.cases AS c
LEFT JOIN support.agents AS a
  ON a.agent_id = c.assigned_agent_id
GROUP BY
  c.assigned_agent_id,
  a.agent_name
ORDER BY
  case_count DESC,
  agent_name ASC;"""

def recorded_review():
    return identity_review(True,['LEFT JOIN support.agents AS a','ON a.agent_id = c.assigned_agent_id','GROUP BY c.assigned_agent_id, a.agent_name'],RECORDED_SQL)

class SQLEvidenceWhitespaceTests(unittest.TestCase):
    def test_recorded_multiline_group_by_accepts_one_line_fragment(self):
        fragment='GROUP BY c.assigned_agent_id, a.agent_name'
        self.assertNotIn(fragment,RECORDED_SQL)
        self.assertTrue(sql_fragment_matches(fragment,RECORDED_SQL))
        helper=GroupIdentityTests();helper.validate(recorded_review(),RECORDED_SQL)
    def test_newlines_tabs_and_punctuation_spacing_are_accepted(self):
        for fragment in ['GROUP\tBY c . assigned_agent_id , a . agent_name','GROUP BY\n c.assigned_agent_id,\n a.agent_name']:
            with self.subTest(fragment=fragment):self.assertTrue(sql_fragment_matches(fragment,RECORDED_SQL))
    def test_literals_and_quoted_identifiers_keep_internal_spaces_and_case(self):
        for sql,fragment in [("SELECT 'Sin  asignar';","'Sin asignar'"),('SELECT "Agent  Name";','"Agent Name"'),("SELECT 'HIGH';","'high'"),('SELECT "Agent";','"agent"')]:
            with self.subTest(sql=sql):self.assertFalse(sql_fragment_matches(fragment,sql))
        self.assertTrue(sql_fragment_matches("'Sin asignar'",RECORDED_SQL))
    def test_identifiers_numbers_and_operators_cannot_be_changed(self):
        for fragment in ['GROUP BY c.agent_id, a.agent_name','GROUP BY c.assigned_agent_id, a.team','c.assigned_agent','case_count ASC']:
            with self.subTest(fragment=fragment):self.assertFalse(sql_fragment_matches(fragment,RECORDED_SQL))
        self.assertFalse(sql_fragment_matches('value >= 10','SELECT value > 10;'))
        self.assertFalse(sql_fragment_matches('value = 1 0','SELECT value = 10;'))
        self.assertFalse(sql_fragment_matches('value : : text','SELECT value::text;'))
    def test_code_only_inside_comment_or_string_is_not_evidence(self):
        for sql in ["SELECT 1; -- GROUP BY c.assigned_agent_id, a.agent_name",'SELECT 1; /* GROUP BY c.assigned_agent_id, a.agent_name */',"SELECT 'GROUP BY c.assigned_agent_id, a.agent_name';",'SELECT $q$GROUP BY c.assigned_agent_id, a.agent_name$q$;']:
            with self.subTest(sql=sql):self.assertFalse(sql_fragment_matches('GROUP BY c.assigned_agent_id, a.agent_name',sql))
    def test_escaped_quotes_dollar_strings_and_nested_comments_are_opaque(self):
        for fragment,sql,expected in [
            ("'O''Brien'","SELECT 'O''Brien';",True),
            ('"Agent""Name"','SELECT "Agent""Name";',True),
            ('$tag$a  b$tag$','SELECT $tag$a  b$tag$;',True),
            ('$tag$a b$tag$','SELECT $tag$a  b$tag$;',False),
            (r"E'a\'  b'",r"SELECT E'a\'  b';",True),
            (r"E'a\' b'",r"SELECT E'a\'  b';",False),
            ('c.agent_id','SELECT 1 /* outer /* c.agent_id */ outer */;',False),
        ]:
            with self.subTest(fragment=fragment):self.assertEqual(sql_fragment_matches(fragment,sql),expected)
    def test_empty_or_unterminated_fragments_are_rejected(self):
        for fragment in ['', '  ',"'Sin asignar",'"agent_id','/* missing','$$missing']:
            with self.subTest(fragment=fragment):self.assertFalse(sql_fragment_matches(fragment,RECORDED_SQL))
    def test_identity_rejection_and_invented_evidence_remain_blocked(self):
        helper=GroupIdentityTests()
        for decision in [identity_review(False,[]),identity_review(True,['GROUP BY c.nonexistent'],RECORDED_SQL)]:
            with self.subTest(decision=decision),self.assertRaises(ValueError):helper.validate(decision,RECORDED_SQL)
    def test_recorded_query_executes_without_sql_repair_or_extra_review(self):
        generation=good();generation.sql=RECORDED_SQL
        helper=RelatedSQLTests();self.addCleanup(helper.doCleanups);obj,execute,_=helper.fixture(generation)
        obj.text_to_sql.model='mock';obj.text_to_sql.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=recorded_review()))))
        with patch.object(sm,'validate_sql_semantics',side_effect=lambda **kw:vm.validate_sql_operation(kw['generator'],GROUP_Q,SCOPE,RS,kw['sql'],[],'cobalto')):
            result=obj.ask(GROUP_Q+MARKER+json.dumps(SCOPE),'cobalto')
        self.assertFalse(result['sql_repaired']);obj.text_to_sql.repair.assert_not_called();execute.assert_called_once()
        obj.text_to_sql.client.responses.parse.assert_called_once();self.assertEqual(result['generated_sql'],RECORDED_SQL)

if __name__=='__main__':unittest.main(verbosity=2)
