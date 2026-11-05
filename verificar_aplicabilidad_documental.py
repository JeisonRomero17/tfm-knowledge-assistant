"""Reglas documentales condicionales: regresión acumulada con servicios simulados."""
from verificar_reglas_atomicas_generales import *
import sqlite3
from backend.app.services import sql_semantic_validator_service as vm
from backend.app.services.structured_sql_service import is_simple_count_query
from backend.app.models.sql_models import SQLGenerationResult,SQLStructuredQuery
from verificar_representacion_sql import gm,sm,RequestedOutputPlan
from soporte_citas_sql import (sql_refs,request_refs,request_sql,with_sql_refs,FOREIGN_CANDIDATE,
    with_document_refs,document_fragments,document_ref,request_fragments,FOREIGN_FRAGMENT_HASH)
from soporte_citas_sql import validating, to_rule_checks
import copy
import soporte_citas_sql as SOPORTE_R18  # revisión 18: fragmentos y respuesta que recibe la comprobación

DOC='El objetivo depende de la banda: A tiene objetivo 5; B tiene objetivo 20.'
SCOPE_RULE={'scope_id':'records','domain':'test','entity':'ops.records','criteria':{
    'population':{'statement':'Registros del dominio.','origin':'user'},
    'rule':{'statement':'Superan el objetivo documental aplicable.','origin':'documentation'}},
    'documentation_evidence':[{'text':DOC}]}
SCHEMA_RULE={'domain':'test','tables':[{'qualified_name':'ops.records','columns':[
    {'name':'band','type':'text'},{'name':'elapsed','type':'integer'}]}]}
BAD='SELECT COUNT(*) AS count FROM ops.records WHERE elapsed > 5;'
GOOD="SELECT COUNT(*) AS count FROM ops.records WHERE elapsed > CASE WHEN band = 'A' THEN 5 WHEN band = 'B' THEN 20 ELSE NULL END;"

def op_review(valid=True,checks=True,sql=GOOD,scope=None,dependency=None):
    # Citas SQL por referencia a líneas del candidato revisado y citas
    # documentales por referencia a sus unidades (soporte_citas_sql).
    return LegacyReview(with_document_refs(with_sql_refs(dict(valid=True,errors=[],
        documentary_applicability_checks=([{'key':'rule','valid':valid,
        'reason':'La condición de aplicación se conserva.' if valid else 'El valor no es universal.',
        'mode':'row_dependent','document_quotes':[DOC],'sql_fragments':[GOOD],
        'applicability_columns':['ops.records.band'],'selection_criterion_keys':[],
        'formula_checks':[{'aspect':aspect,'assessment':'verified' if aspect in ('branches','default_behavior') else 'not_applicable',
            'reason':'Regla por banda; sin campos de fechas ni fórmulas temporales.',
            'document_quotes':[DOC],'sql_fragments':[GOOD]}
            for aspect in ['branches','default_behavior','missing_data','inconsistent_data']]}] if checks else [])),sql),
        document_fragments(scope or SCOPE_RULE,dependency)))

class LegacyReview:
    """Revisión del contrato anterior conservada como datos (revisión 17): se
    valida en la llamada con el formato real, tras la migración M17 que conserva
    sus errores (soporte_citas_sql.to_rule_checks). mutate(data) modifica la
    revisión ya migrada (contrato por unidad) antes de validarla."""
    def __init__(self,data,mutate=None):self.data,self.mutate=data,mutate
    def model_dump(self,**_):return copy.deepcopy(self.data)
    def with_mutation(self,mutate):return LegacyReview(self.data,mutate)

def generator(review):
    def parse(**kwargs):
        if isinstance(review,LegacyReview):
            data=to_rule_checks(review.model_dump(),kwargs)
            if review.mutate:review.mutate(data)
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))
        return SimpleNamespace(output_parsed=review)
    return SimpleNamespace(model='mock',client=SimpleNamespace(responses=SimpleNamespace(
        parse=Mock(side_effect=parse))))

def validate(review,sql=GOOD,scope=None,dependency=None):
    gen=generator(review)
    vm.validate_sql_operation(gen,'Cuenta los registros.',scope or SCOPE_RULE,
        SCHEMA_RULE,sql,[],'test',dependency_context=dependency)
    return gen

class DocumentaryApplicabilityTests(unittest.TestCase):
    def test_valid_flag_does_not_override_failed_applicability(self):
        with self.assertRaisesRegex(ValueError,'Aplicabilidad documental rechazada'):
            validate(op_review(False),BAD)

    @unittest.skip("ARCHIVADA (revisión 18): comprobaciones por criterio duplicadas u omitidas: imposibles con el formato cerrado; sustituta: ReglasCheckFormatTests")
    def test_missing_duplicate_or_wrong_criterion_checks_are_rejected(self):
        for checks in [[],[{'key':'other','valid':True,'reason':'ok'}],
                       [{'key':'rule','valid':True,'reason':'ok'}]*2]:
            with self.subTest(checks=checks),self.assertRaisesRegex(ValueError,'revisión exacta'):
                validate(vm.SQLOperationReview(valid=True,errors=[],documentary_applicability_checks=checks))

    def test_historical_and_current_documents_reach_the_review(self):
        # Revisión 17: el contexto actual es un fragmento más y su unidad se decide
        # explícitamente (no condiciona la regla por banda).
        def classify_context(data):
            data['documentary_rule_checks'][0]['units']['fragment_2']['u1']={
                'status':'non_condition','evidence_ids':[],'reason':''}
        gen=validate(op_review().with_mutation(classify_context),dependency='current documents')
        payload=json.loads(gen.client.responses.parse.call_args.kwargs['input'][-1]['content'])
        # Revisión 18: la documentación (histórica y actual) llega a la comprobación por regla, no a la operación.
        self.assertNotIn('documentation_evidence', payload)
        texts = [fragment['text'] for fragment in SOPORTE_R18._M18['fragments']]
        self.assertIn(SCOPE_RULE['documentation_evidence'][0]['text'], texts)
        self.assertIn('current documents', texts)
        self.assertEqual(payload['dependency_context'],'current documents')

    def test_conditional_rule_routes_to_full_sql(self):
        plan=RequestedOutputPlan(operation='count',count_target='rows',fields=[],
            unsupported_features=['conditional_rule'],explanation='Objetivo dependiente de atributos.')
        fmt=gm.initial_generation_format({'analysis_scope':SCOPE_RULE},SCHEMA_RULE,plan)
        data={'answerable':True,'sql':GOOD,'tables_used':['ops.records'],'explanation':'Conteo','structured_query':None}
        self.assertIsNone(fmt.model_validate(data).structured_query)
        data['structured_query']={'operation':'count','columns':[],'order_by':[],
            'criteria':[{'key':'population','conditions':[]}],'limit':None}
        with self.assertRaises(Exception):fmt.model_validate(data)

    def test_conditional_count_is_not_forced_to_scalar_structure(self):
        self.assertFalse(is_simple_count_query(GOOD,SCOPE_RULE))
        self.assertFalse(is_simple_count_query("SELECT COUNT(*) FROM ops.records WHERE (band='A' AND elapsed>5) OR (band='B' AND elapsed>20)",SCOPE_RULE))
        self.assertTrue(is_simple_count_query(BAD,SCOPE_RULE))
        self.assertTrue(is_simple_count_query("SELECT COUNT(*) FROM ops.records WHERE band = 'OR'",SCOPE_RULE))

    def test_conditional_execution_has_different_result_from_universal_threshold(self):
        db=sqlite3.connect(':memory:');db.execute("ATTACH DATABASE ':memory:' AS ops")
        db.execute('CREATE TABLE ops.records (band TEXT,elapsed INTEGER)')
        db.executemany('INSERT INTO ops.records VALUES (?,?)',[('A',6),('B',10),('B',21),('Z',99)])
        self.assertEqual(db.execute(BAD).fetchone()[0],4)
        self.assertEqual(db.execute(GOOD).fetchone()[0],2)
        db.close();validate(op_review(),GOOD)

    def test_single_applicable_value_still_allows_structured_count(self):
        plan=RequestedOutputPlan(operation='count',count_target='rows',fields=[],unsupported_features=[],explanation='Un objetivo aplicable.')
        fmt=gm.initial_generation_format({'analysis_scope':SCOPE_RULE},SCHEMA_RULE,plan)
        self.assertNotEqual(fmt.model_fields['structured_query'].annotation,type(None))

    def test_bad_structured_documentary_scalar_never_reaches_database(self):
        query=SQLStructuredQuery(operation='count',columns=[],order_by=[],criteria=[
            {'key':'population','conditions':[]},
            {'key':'rule','conditions':[{'kind':'column','column':'elapsed','duration':None,'operator':'gt','values':['5'],'value_quote':DOC}]}])
        generation=SQLGenerationResult(answerable=True,structured_query=query,sql='',tables_used=[],explanation='Conteo')
        obj=sm.SQLService.__new__(sm.SQLService);obj.text_to_sql=generator(op_review(False))
        question='Cuenta los registros.\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\n'+json.dumps(SCOPE_RULE)
        with patch.object(sm,'get_domain_schema',return_value=SCHEMA_RULE),patch.object(sm,'validate_sql'),patch.object(sm,'execute_read_only_sql') as execute:
            with self.assertRaisesRegex(ValueError,'Aplicabilidad documental rechazada'):
                obj._execute_checked(generation,question,'test',None)
        execute.assert_not_called()

    def test_cached_scalar_cannot_replace_conditional_candidate(self):
        from backend.app.services.structured_sql_service import cached_count_query
        scope=copy.deepcopy(SCOPE_RULE)
        scope['selection_contract']={'version':1,'domain':'test','entity':'ops.records','bindings':{
            key:{'criterion':{'statement':value['statement'],'origin':value['origin']},
                 'binding':{'key':key,'conditions':[]}}
            for key,value in scope['criteria'].items()}}
        self.assertIsNone(cached_count_query(GOOD,scope))

    @unittest.skip("ARCHIVADA (revisión 18): contrato de aplicabilidad en el esquema de la operación retirado; sustituta: ReglasCheckFormatTests")
    def test_applicability_contract_is_required_by_strict_sdk_schema(self):
        from openai.lib._pydantic import to_strict_json_schema
        schema=to_strict_json_schema(vm.SQLOperationReview)
        self.assertIn('documentary_rule_checks',schema['required'])

if __name__=='__main__':unittest.main(verbosity=2)
