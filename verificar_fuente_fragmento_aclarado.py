"""Fragmentos originales y pregunta resuelta: procedencia durante aclaraciones."""
from verificar_procedencia_aclaracion import *
from verificar_aclaraciones import O,orch,plan,load_code
from verificar_sql_aclarado import pending_population,FULL,LABEL,sql
from backend.app.services.analysis_state_service import build_documentary_context,bind_analysis_criteria

RESOLVED='Sobre los casos de soporte de Cobalto, quitando únicamente el criterio de incumplimiento del SLA, ¿cuántos casos hay en total?'

class ClarifiedLiteralSourceTests(unittest.TestCase):
    def setup_orch(self,fragment=CURRENT,resolved=RESOLVED,ctx=None,steps=None):
        proposed=plan('ready',resolved_question=resolved,steps=steps or [{'step_id':'sql','tool':'sql_query','domain':'cobalto','user_fragment':fragment}])
        obj=orch(ctx or historical_context(),proposed)
        obj._prepare_sql_steps=O['OrchestratorService']._prepare_sql_steps.__get__(obj)
        candidate={'request_mode':'follow_up','execute_scope_ids':['scope'],'scopes':[{
            'scope_id':'scope','domain':'cobalto','entity':'support.cases','criteria':{'population':{
                'origin':'user','statement':'Casos de soporte de Cobalto.','evidence_quote':HISTORY}}}]}
        obj.analysis_state_service=SimpleNamespace(resolve=Mock(return_value=candidate))
        return obj,proposed
    def run_real_prepare(self,obj,question):
        normalize=load_code('orchestrator_service.py',{'normalize_user_fragment'})['normalize_user_fragment']
        with patch.dict(O,{'normalize_user_fragment':normalize,'build_documentary_context':build_documentary_context,'bind_analysis_criteria':bind_analysis_criteria}):
            return obj.ask(question,'conv')
    def test_recorded_original_fragment_survives_resolved_rephrasing(self):
        obj,proposed=self.setup_orch()
        result=self.run_real_prepare(obj,CURRENT)
        self.assertIsNone(proposed.steps[0].preparation_error)
        self.assertEqual(proposed.steps[0].user_fragment,CURRENT)
        self.assertEqual(obj.analysis_state_service.resolve.call_args.args[0],CURRENT)
        self.assertEqual(result['question'],CURRENT);self.assertEqual(result['resolved_question'],RESOLVED)
        self.assertEqual(obj._execute_validated_plan.call_args.kwargs['question'],RESOLVED)
    def test_resolved_fragment_remains_valid_after_option_clarification(self):
        ctx=pending_population();obj,proposed=self.setup_orch(fragment=FULL,resolved=FULL,ctx=ctx)
        self.run_real_prepare(obj,LABEL)
        self.assertIsNone(proposed.steps[0].preparation_error)
        self.assertEqual(obj.analysis_state_service.resolve.call_args.args[0],FULL)
    def test_nonliteral_fragment_in_neither_source_is_still_rejected(self):
        obj,proposed=self.setup_orch(fragment='Casos de otro ámbito con restricciones inventadas.')
        self.run_real_prepare(obj,CURRENT)
        self.assertIsNotNone(proposed.steps[0].preparation_error)
        obj.analysis_state_service.resolve.assert_not_called()
    def test_without_pending_original_override_does_not_supply_another_source(self):
        obj,proposed=self.setup_orch(fragment=CURRENT,ctx={'turns':[]})
        normalize=load_code('orchestrator_service.py',{'normalize_user_fragment'})['normalize_user_fragment']
        with patch.dict(O,{'normalize_user_fragment':normalize}):
            obj._prepare_sql_steps('Otro mensaje actual.',proposed,{'turns':[]},CAT_NOOP,original_question=CURRENT)
        self.assertIsNotNone(proposed.steps[0].preparation_error);obj.analysis_state_service.resolve.assert_not_called()
    def test_compound_plan_validates_only_the_sql_fragment(self):
        fragment='Cuenta todos los casos de soporte de Cobalto.'
        original=fragment+' También consulta la documentación del proyecto.'
        steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto','user_fragment':fragment},
               {'step_id':'doc','tool':'rag_search','domain':'cobalto','query':'Documentación','depends_on':[]}]
        obj,proposed=self.setup_orch(resolved='Cuenta casos y consulta documentación de Cobalto.',steps=steps)
        self.run_real_prepare(obj,original)
        self.assertIsNone(proposed.steps[0].preparation_error)
        self.assertEqual(obj.analysis_state_service.resolve.call_args.args[0],fragment)
        self.assertEqual(proposed.steps[0].user_fragment,fragment)
    def test_missing_fragment_in_compound_plan_is_not_filled_with_entire_question(self):
        steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto','user_fragment':None},
               {'step_id':'doc','tool':'rag_search','domain':'cobalto','query':'Documentación','depends_on':[]}]
        obj,proposed=self.setup_orch(steps=steps)
        self.run_real_prepare(obj,CURRENT)
        self.assertIsNotNone(proposed.steps[0].preparation_error)
        obj.analysis_state_service.resolve.assert_not_called()
    def test_missing_single_sql_fragment_keeps_authorized_resolved_source(self):
        obj,proposed=self.setup_orch(fragment=None)
        self.run_real_prepare(obj,CURRENT)
        self.assertIsNone(proposed.steps[0].preparation_error)
        self.assertEqual(proposed.steps[0].user_fragment,RESOLVED)

if __name__=='__main__':unittest.main(verbosity=2)
