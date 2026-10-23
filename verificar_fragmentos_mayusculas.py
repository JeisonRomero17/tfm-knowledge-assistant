"""Regresión acumulada: restaurar texto original ante cambios de capitalización."""
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from verificar_sql_aclarado import PreviousTests, SelectionTests, MetadataTests, SynthesisEvidenceTests, ClarifiedSQLTests
from verificar_aclaraciones import O, plan, load_code
from backend.app.services.analysis_state_service import build_documentary_context, bind_analysis_criteria

QUESTION=('¿Cuántas tareas de prioridad alta tiene el proyecto Cobalto, '
          'cuántos casos de soporte tiene registrados y cuál es el SLA objetivo '
          'para los casos HIGH según su documentación?')


class FragmentCaseTests(unittest.TestCase):
    def normalize(self,fragment,question=QUESTION):
        return load_code('orchestrator_service.py',{'normalize_user_fragment'})['normalize_user_fragment'](fragment,question)

    def test_recorded_fragment_returns_exact_original_span(self):
        self.assertEqual(self.normalize('¿Cuántos casos de soporte tiene registrados?'),
                         'cuántos casos de soporte tiene registrados')

    def test_exact_fragment_is_unchanged(self):
        self.assertEqual(self.normalize('cuántos casos de soporte tiene registrados'),
                         'cuántos casos de soporte tiene registrados')

    def test_case_variants_preserve_original_codes(self):
        self.assertEqual(self.normalize('casos high','Cuenta casos HIGH.'),'casos HIGH')

    def test_added_filters_words_and_paraphrases_stay_rejected(self):
        for fragment in ('Cuántos casos de soporte HIGH tiene registrados',
                         'Cuántos casos de soporte tiene registrados en curso',
                         'Contar los casos de soporte registrados',
                         'Cuantos casos de soporte tiene registrados'):
            with self.subTest(fragment=fragment):
                with self.assertRaisesRegex(ValueError,'fragmento literal'):
                    self.normalize(fragment)

    def test_missing_fragment_stays_rejected_for_composite_query(self):
        for fragment in (None,'','  ','¿?'):
            with self.subTest(fragment=fragment):
                with self.assertRaises(ValueError):
                    self.normalize(fragment)

    def test_regex_characters_are_literal(self):
        self.assertEqual(self.normalize('CUENTA A+B','Cuenta A+B y C.'),'Cuenta A+B')
        with self.assertRaises(ValueError):
            self.normalize('cuenta .*','Cuenta A+B y C.')

    def test_case_insensitive_match_with_distinct_original_spans_is_rejected(self):
        with self.assertRaises(ValueError):
            self.normalize('HiGh','Compara HIGH con high.')

    def test_real_composite_sql_preparation_keeps_only_sql_subquestion(self):
        proposed=plan(steps=[{'step_id':'m','tool':'monday_search','domain':'cobalto',
            'filters':[{'column_name':'Prioridad','requested_term':'alta'}]},
            {'step_id':'sql','tool':'sql_query','domain':'cobalto',
             'user_fragment':'¿Cuántos casos de soporte tiene registrados?',
             'query':'Contar casos en support.cases'},
            {'step_id':'doc','tool':'rag_search','domain':'cobalto','query':'SLA HIGH'}])
        other_steps=[copy.deepcopy(proposed.steps[i].model_dump()) for i in (0,2)]
        candidate={'request_mode':'new','execute_scope_ids':['scope'],'scopes':[{
            'scope_id':'scope','domain':'cobalto','entity':'support.cases','criteria':{
                'population':{'statement':'Casos de soporte registrados.','origin':'user',
                              'evidence_quote':'cuántos casos de soporte tiene registrados'}}}]}
        obj=O['OrchestratorService'].__new__(O['OrchestratorService'])
        obj.analysis_state_service=SimpleNamespace(resolve=Mock(return_value=candidate))
        normalize=load_code('orchestrator_service.py',{'normalize_user_fragment'})['normalize_user_fragment']
        with patch.dict(O,{'build_documentary_context':build_documentary_context,
                          'bind_analysis_criteria':bind_analysis_criteria,'normalize_user_fragment':normalize}):
            state=obj._prepare_sql_steps(QUESTION,proposed,{'turns':[]},{'cobalto':{}})
        self.assertIsNone(proposed.steps[1].preparation_error)
        self.assertEqual(obj.analysis_state_service.resolve.call_args.args[0],
                         'cuántos casos de soporte tiene registrados')
        self.assertEqual(proposed.steps[1].user_fragment,'cuántos casos de soporte tiene registrados')
        self.assertEqual(state['execute_scope_ids'],['scope'])
        self.assertEqual([proposed.steps[i].model_dump() for i in (0,2)],other_steps)
        self.assertNotIn('HIGH',proposed.steps[1].query)
        self.assertNotIn('prioridad alta',proposed.steps[1].query)


if __name__=='__main__':
    unittest.main(verbosity=2)
