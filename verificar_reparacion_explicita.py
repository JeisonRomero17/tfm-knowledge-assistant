"""Reparación compilada, ejecución SQLite y reproducción de secuencia de fallo."""
from verificar_ramas_estructurales import *
from backend.app.services.explicit_case_repair_service import compile_explicit_case_repair,ExplicitExpression
from pydantic import create_model
from soporte_citas_sql import validating, with_unit_classification  # revisión 16 (M16)

D='El objetivo de banda A es 5 y el de B es 20. Para estado LIVE se usa 100 como extremo actual; para DONE se usa end_value. El inicio es start_value. Los extremos ausentes o menores al inicio son indeterminados. Otros estados no tienen regla.'
S={'scope_id':'records','domain':'test','entity':'ops.records','criteria':{
    'population':{'origin':'user','statement':'Registros.'},'rule':{'origin':'documentation','statement':'Superan su objetivo documentado.'}},
   'documentation_evidence':[{'text':D}]}
SC={'domain':'test','tables':[{'qualified_name':'ops.records','columns':[{'name':x,'type':'integer' if 'value' in x else 'text'} for x in ['band','status','start_value','end_value']]}]}
INITIAL="SELECT band, COUNT(*) AS count FROM ops.records WHERE CASE band WHEN 'A' THEN COALESCE(end_value,100)-start_value > 5 WHEN 'B' THEN COALESCE(end_value,100)-start_value > 20 ELSE FALSE END GROUP BY band"
SECOND="SELECT band, COUNT(*) AS count FROM ops.records WHERE status IN ('LIVE','DONE') AND CASE WHEN status='DONE' THEN end_value ELSE 100 END-start_value > CASE band WHEN 'A' THEN 5 WHEN 'B' THEN 20 END GROUP BY band"
DATA=[('A','LIVE',0,None),('A','DONE',0,10),('B','DONE',0,10),('B','LIVE',90,None),
      ('B','LIVE',0,1),('A','DONE',0,None),('A','OTHER',0,None),('A',None,0,None),
      ('A','DONE',10,1),('A','LIVE',110,None),('Z','LIVE',0,None),('B','DONE',0,30),('A','LIVE',None,None)]

def plan():
    return {'answerable':True,'sql':'','structured_query':None,'tables_used':['ops.records'],'explanation':'Reparación explícita',
      'sql_template':'SELECT band, COUNT(*) AS count FROM ops.records WHERE __formula_0__-start_value > __formula_1__ GROUP BY band ORDER BY band',
      'conditional_expressions':[
       {'expression_id':0,'branches':[{'condition_sql':"status='DONE' AND end_value >= start_value",'result_sql':'end_value'},
                                     {'condition_sql':"status='LIVE' AND 100 >= start_value",'result_sql':'100'}]},
       {'expression_id':1,'branches':[{'condition_sql':"band='A'",'result_sql':'5'},{'condition_sql':"band='B'",'result_sql':'20'}]}]}
FMT=create_model('RepairFixture',__base__=gm.SQLGenerationResult,sql_template=(str,...),conditional_expressions=(list[ExplicitExpression],...))

def compile_plan(data=None):return compile_explicit_case_repair(FMT.model_validate(data or plan()))

def database():
    db=sqlite3.connect(':memory:');db.execute("ATTACH DATABASE ':memory:' AS ops")
    db.execute('CREATE TABLE ops.records(band TEXT,status TEXT,start_value INTEGER,end_value INTEGER)')
    db.executemany('INSERT INTO ops.records VALUES(?,?,?,?)',DATA);return db

class ExplicitRepairTests(unittest.TestCase):
    def test_exact_recorded_repair_is_blocked_before_execution(self):
        recorded="SELECT\n  c.priority,\n  COUNT(*) AS case_count\nFROM support.cases AS c\nWHERE\n  c.status IN ('OPEN', 'IN_PROGRESS', 'CLOSED')\n  AND (\n    CASE\n      WHEN c.priority = 'CRITICAL' THEN\n        EXTRACT(EPOCH FROM (\n          CASE\n            WHEN c.status = 'CLOSED' THEN c.closed_at\n            ELSE CURRENT_TIMESTAMP\n          END - c.created_at\n        )) / 3600.0 > 2\n      WHEN c.priority = 'HIGH' THEN\n        EXTRACT(EPOCH FROM (\n          CASE\n            WHEN c.status = 'CLOSED' THEN c.closed_at\n            ELSE CURRENT_TIMESTAMP\n          END - c.created_at\n        )) / 3600.0 > 8\n      WHEN c.priority = 'MEDIUM' THEN\n        EXTRACT(EPOCH FROM (\n          CASE\n            WHEN c.status = 'CLOSED' THEN c.closed_at\n            ELSE CURRENT_TIMESTAMP\n          END - c.created_at\n        )) / 3600.0 > 24\n      WHEN c.priority = 'LOW' THEN\n        EXTRACT(EPOCH FROM (\n          CASE\n            WHEN c.status = 'CLOSED' THEN c.closed_at\n            ELSE CURRENT_TIMESTAMP\n          END - c.created_at\n        )) / 3600.0 > 48\n      ELSE FALSE\n    END\n  )\nGROUP BY c.priority\nORDER BY c.priority;"
        with self.assertRaisesRegex(ValueError,'Cobertura estructural'):guard(recorded)

    def test_reproduce_initial_and_second_candidate_failures(self):
        db=database()
        self.assertEqual(sum(row[1] for row in db.execute(INITIAL)),6);db.close()
        with self.assertRaisesRegex(ValueError,'Cobertura estructural'):guard(SECOND)
    def test_compiled_repair_executes_on_edge_cases_with_correct_totals(self):
        result=compile_plan();db=database()
        self.assertEqual(db.execute(result.sql).fetchall(),[('A',2),('B',2)])
        db.close();guard(result.sql)
        self.assertNotIn('COALESCE',result.sql.upper())
        self.assertEqual(result.sql.upper().count('ELSE NULL END'),2)
    def test_generated_repair_cannot_add_free_case_or_coalesce(self):
        for location in ['sql_template','condition_sql','result_sql']:
            for expression in ["CASE WHEN status='DONE' THEN end_value ELSE 100 END",'COALESCE(end_value,100)']:
                data=plan()
                if location=='sql_template':data[location]='SELECT '+expression+' FROM ops.records'
                else:data['conditional_expressions'][0]['branches'][0][location]=expression
                with self.subTest(location=location,expression=expression),self.assertRaisesRegex(ValueError,'CASE ni COALESCE'):compile_plan(data)
    def test_bad_references_duplicates_unused_and_literal_markers_are_rejected(self):
        for variant in ['missing','forward','duplicate','unused','literal']:
            data=plan()
            if variant=='missing':data['sql_template']='SELECT __formula_99__ FROM ops.records'
            if variant=='forward':data['conditional_expressions'][0]['branches'][0]['result_sql']='__formula_1__'
            if variant=='duplicate':data['conditional_expressions'][1]['expression_id']=0
            if variant=='unused':data['sql_template']='SELECT __formula_0__ FROM ops.records'
            if variant=='literal':data['sql_template']="SELECT '__formula_0__', __formula_1__ FROM ops.records"
            with self.subTest(variant=variant),self.assertRaises(ValueError):compile_plan(data)
    def test_nested_expressions_reference_previous_explicit_expression(self):
        data=plan();data['conditional_expressions'][1]['branches'][0]['result_sql']='__formula_0__'
        result=compile_plan(data);guard(result.sql)
        self.assertNotIn('__formula_',result.sql)
    def test_raw_sql_cannot_override_compiled_template(self):
        data=plan();data['sql']=INITIAL
        with self.assertRaises(ValueError):compile_plan(data)
    def test_no_evidence_can_return_not_answerable(self):
        data=plan();data.update(answerable=False,sql_template='',conditional_expressions=[])
        self.assertFalse(compile_plan(data).answerable)
    def test_limits_block_expansion_before_building_unbounded_sql(self):
        data=plan();data['conditional_expressions'][0]['branches'][0]['result_sql']="'"+'x'*200001+"'"
        with self.assertRaisesRegex(ValueError,'límite de tamaño'):compile_plan(data)
    def test_strict_sdk_contract_requires_explicit_template_and_branches(self):
        from openai.lib._pydantic import to_strict_json_schema
        schema=to_strict_json_schema(FMT)
        self.assertIn('conditional_expressions',schema['required']);self.assertIn('sql_template',schema['required'])
    def test_complete_failed_generation_actual_repair_validation_and_sqlite_execution(self):
        generator=gm.TextToSQLService.__new__(gm.TextToSQLService);generator.model='mock'
        first=gm.SQLGenerationResult(answerable=True,sql=INITIAL,structured_query=None,tables_used=['ops.records'],explanation='Candidato inicial')
        object.__setattr__(first,'_requires_full_sql',True)
        reviews=[{'key':'rule','mode':'row_dependent','applicability_columns':['ops.records.band','ops.records.status']}]
        object.__setattr__(first,'_documentary_predicate_reviews',reviews)
        generator.generate=Mock(return_value=first)
        def parse(**kwargs):
            fmt=kwargs['text_format']
            if 'conditional_expressions' in fmt.model_fields:
                from openai.lib._pydantic import to_strict_json_schema
                schema=to_strict_json_schema(fmt)
                self.assertEqual(schema['properties']['sql']['const'],'')
                return SimpleNamespace(output_parsed=fmt.model_validate(plan()))
            payload=json.loads(kwargs['input'][-1]['content']);sql=payload['sql']
            if fmt is vm.SQLCriteriaReview:
                # Citas SQL como referencias a líneas del candidato recibido (soporte_citas_sql).
                data=with_sql_refs({'checks':[{'key':k,'covered':True,'sql_fragments':['FROM ops.records'],'reason':'fixture'} for k in S['criteria']]},sql)
            else:
                data={'valid':True,'errors':[],'grouping_kind':'category','entity_grouping_checks':[],
                    'documentary_applicability_checks':[{'key':'rule','valid':True,'reason':'fixture','mode':'row_dependent',
                    'document_quotes':[D],'sql_fragments':[sql], 'applicability_columns':['ops.records.band','ops.records.status'],
                    'selection_criterion_keys':[], 'formula_checks':[{'aspect':a,'assessment':'verified','reason':'fixture',
                    'document_quotes':[D],'sql_fragments':[sql]} for a in ['branches','default_behavior','missing_data','inconsistent_data']]}]}
                # Revisión 13 (P2): citas documentales por referencia a los fragmentos recibidos.
                data=with_document_refs(with_sql_refs(data,sql),request_fragments(kwargs))
            return SimpleNamespace(output_parsed=validating(fmt, kwargs).model_validate(data))
        generator.client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
        obj=sm.SQLService.__new__(sm.SQLService);obj.text_to_sql=generator;db=database();executed=[]
        def execute(sql,domain):
            executed.append(sql);cursor=db.execute(sql);cols=[x[0] for x in cursor.description]
            rows=[dict(zip(cols,row)) for row in cursor.fetchall()]
            return {'tables_used':['ops.records'],'columns':cols,'rows':rows,'row_count':len(rows),'truncated':False}
        with patch.object(gm,'build_sql_context',return_value='Texto'),patch.object(vm,'build_sql_context',return_value='Texto'),patch.object(vm,'get_domain_schema',return_value=SC),patch.object(sm,'validate_sql'),patch.object(sm,'execute_read_only_sql',side_effect=execute):
            result=obj.ask('Agrupa la selección.'+MARKER+json.dumps(S),'test')
        db.close();self.assertTrue(result['sql_repaired']);self.assertEqual(len(executed),1)
        self.assertEqual(result['rows'],[{'band':'A','count':2},{'band':'B','count':2}])
        calls=generator.client.responses.parse.call_args_list
        repair=[call for call in calls if 'conditional_expressions' in call.kwargs['text_format'].model_fields]
        self.assertEqual(len(repair),1)
        self.assertEqual(json.loads(repair[0].kwargs['input'][-1]['content'])['repair_representation'],'explicit_conditional_expressions')

if __name__=='__main__':unittest.main(verbosity=2)
