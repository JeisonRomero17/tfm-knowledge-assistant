"""Regresión acumulada sin servicios externos; JOIN sobre fixture SQLite."""
from verificar_correccion_salida_conjunta import *
import sqlite3
from contextlib import ExitStack
from unittest.mock import patch
import backend.app.services.sql_service as sm
import backend.app.services.text_to_sql_service as gm
import backend.app.services.sql_semantic_validator_service as vm

RS=copy.deepcopy(SCHEMA)
RS['tables'][0]['columns'].append({'name':'assigned_agent_id','type':'integer'})
RS['tables'].append({'qualified_name':'support.agents','columns':[{'name':'agent_id','type':'integer'},{'name':'agent_name','type':'text'}]})
SQL='SELECT c.case_id, a.agent_name FROM support.cases c LEFT JOIN support.agents a ON c.assigned_agent_id = a.agent_id ORDER BY c.case_id ASC LIMIT 3;'
SCOPE=copy.deepcopy(__import__('verificar_limites_sql').SCOPE)
MARKER='\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\n'
QUESTION=JOIN_QUESTION+MARKER+json.dumps(SCOPE)

def good():
    return SQLGenerationResult(answerable=True,structured_query=None,sql=SQL,tables_used=['support.cases','support.agents'],explanation='Casos y agente.')

def bad():
    q=query(limit=3);q.columns=['case_id','agent_name'];q.order_by=['case_id']
    return SQLGenerationResult(answerable=True,structured_query=q,sql='',tables_used=[],explanation='Incorrecta')

class RelatedSQLTests(unittest.TestCase):
    def test_output_request_blocked_at_all_boundaries(self):
        proposal=clean_proposal([{'action':'set','key':'output_request','statement':'Identificador y nombre.', 'origin':'user','evidence_quote':JOIN_QUESTION}])
        with self.assertRaisesRegex(ValueError,'output_request'):merge_analysis_change(None,proposal,JOIN_QUESTION,CATALOG)
        scope=copy.deepcopy(SCOPE);scope['criteria']['output_request']={'statement':'Nombre.','origin':'user'}
        with self.assertRaisesRegex(ValueError,'output_request'):compile_structured_query(query(limit=3),scope,RS)
        with self.assertRaisesRegex(ValueError,'output_request'):build_sql_request_payload(JOIN_QUESTION+MARKER+json.dumps(scope),'cobalto',None,schema_context='fixture')

    def test_compiler_explains_switch_without_authorizing_related_column(self):
        with self.assertRaises(ValueError) as caught:compile_structured_query(bad().structured_query,SCOPE,RS)
        for text in ['agent_name','support.cases','structured_query=null','JOIN','No elimines']:self.assertIn(text,str(caught.exception))

    def test_generation_and_repair_messages_allow_correct_representation(self):
        g=gm.TextToSQLService.__new__(gm.TextToSQLService);g.model='mock'
        g.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=SimpleNamespace(output_parsed=good()))))
        with patch.object(gm,'plan_requested_output',return_value=None), patch.object(gm,'build_sql_context',return_value='fixture'), patch.object(gm,'get_domain_schema',return_value=RS):
            g.generate(QUESTION,'cobalto')
            initial=json.dumps(g.client.responses.parse.call_args.kwargs['input'],ensure_ascii=False)
            for text in ['tablas físicas','structured_query=null','LEFT JOIN','No retires un campo']:self.assertIn(text,initial)
            g.repair(QUESTION,'cobalto','','Columna no autorizada: agent_name.',failed_structured_query=bad().structured_query.model_dump())
        payload=json.loads(g.client.responses.parse.call_args.kwargs['input'][-1]['content'])
        for text in ['structured_query=null','JOIN','No elimines campos','todos sus bindings']:self.assertIn(text,payload['repair_instruction'])
        self.assertEqual(payload['failed_structured_query']['columns'],['case_id','agent_name'])

    def fixture(self,first,repaired=None,review_error=None):
        obj=sm.SQLService.__new__(sm.SQLService)
        obj.text_to_sql=SimpleNamespace(generate=Mock(return_value=first),repair=Mock(return_value=repaired))
        db=sqlite3.connect(':memory:');db.execute("ATTACH DATABASE ':memory:' AS support")
        db.executescript('''CREATE TABLE support.agents(agent_id INTEGER PRIMARY KEY, agent_name TEXT);
        CREATE TABLE support.cases(case_id INTEGER PRIMARY KEY, assigned_agent_id INTEGER, priority TEXT);
        INSERT INTO support.agents VALUES(7,'Agente A'),(9,'Agente B');
        INSERT INTO support.cases VALUES(1,7,'HIGH'),(2,NULL,'HIGH'),(3,9,'LOW'),(4,7,'HIGH');''')
        def run(sql,domain):
            cursor=db.execute(sql);cols=[c[0] for c in cursor.description];rows=[dict(zip(cols,r)) for r in cursor.fetchall()]
            return dict(tables_used=['support.cases','support.agents'],columns=cols,rows=rows,row_count=len(rows),truncated=False)
        execute=Mock(side_effect=run);review=Mock(side_effect=review_error)
        stack=ExitStack();self.addCleanup(stack.close);self.addCleanup(db.close)
        for mod,name,value in [(sm,'get_domain_schema',Mock(return_value=RS)),(sm,'execute_read_only_sql',execute),(sm,'validate_sql_semantics',review),(gm,'build_sql_context',Mock(return_value='fixture'))]:stack.enter_context(patch.object(mod,name,value))
        return obj,execute,review

    def test_initial_join_preserves_unassigned_case_order_and_limit(self):
        obj,execute,review=self.fixture(good());result=obj.ask(QUESTION,'cobalto')
        self.assertEqual(result['rows'],[{'case_id':1,'agent_name':'Agente A'},{'case_id':2,'agent_name':None},{'case_id':3,'agent_name':'Agente B'}])
        self.assertFalse(result['sql_repaired']);obj.text_to_sql.repair.assert_not_called();review.assert_called_once();execute.assert_called_once()

    def test_structured_repair_switches_to_validated_raw_join(self):
        obj,execute,review=self.fixture(bad(),good());result=obj.ask(QUESTION,'cobalto')
        self.assertTrue(result['sql_repaired']);self.assertEqual(result['row_count'],3)
        execute.assert_called_once();review.assert_called_once();obj.text_to_sql.repair.assert_called_once()

    def test_join_preserves_priority_filter(self):
        g=good();g.sql=g.sql.replace('ORDER BY',"WHERE c.priority = 'HIGH' ORDER BY")
        scope=copy.deepcopy(SCOPE);scope['criteria']['priority']={'statement':'Prioridad HIGH.','origin':'user'}
        obj,execute,_=self.fixture(g);result=obj.ask(JOIN_QUESTION+MARKER+json.dumps(scope),'cobalto')
        self.assertEqual([r['case_id'] for r in result['rows']],[1,2,4])
        self.assertIn("priority = 'HIGH'",execute.call_args.kwargs['sql'])

    def test_semantic_rejection_never_executes(self):
        obj,execute,_=self.fixture(good(),good(),ValueError('Falta nombre solicitado'))
        with self.assertRaisesRegex(ValueError,'Falta nombre solicitado'):obj.ask(QUESTION,'cobalto')
        execute.assert_not_called();obj.text_to_sql.repair.assert_called_once()

    def test_unauthorized_join_never_executes(self):
        g=good();g.sql=g.sql.replace('support.agents','secret.agents');obj,execute,_=self.fixture(g,g)
        with self.assertRaises(ValueError):obj.ask(QUESTION,'cobalto')
        execute.assert_not_called()

    def test_missing_field_still_not_answerable(self):
        g=SQLGenerationResult(answerable=False,sql='',structured_query=None,tables_used=[],explanation='Falta signo zodiacal.')
        obj,execute,_=self.fixture(g);self.assertEqual(obj.ask(QUESTION,'cobalto')['status'],'not_answerable')
        execute.assert_not_called();obj.text_to_sql.repair.assert_not_called()

    def test_reviewer_does_not_require_agent_identifier_as_output(self):
        self.assertIn('no exige también el identificador del agente',vm.OPERATION_REVIEW_PROMPT)
        self.assertIn('LEFT JOIN',vm.OPERATION_REVIEW_PROMPT)

if __name__=='__main__':unittest.main(verbosity=2)
