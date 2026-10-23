"""Regresión acumulada: aclaración de población con SQL sin fragmento."""
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from verificar_evidencia_sintesis import PreviousTests, SelectionTests, MetadataTests, SynthesisEvidenceTests
from verificar_aclaraciones import O, plan, orch, load_code, clarification_result, prepare, latest_pending
from verificar_seleccion_aclaraciones import mixed_pending
from backend.app.services.analysis_state_service import build_documentary_context, bind_analysis_criteria

FULL='¿Cuántos casos de soporte registrados del proyecto Cobalto están en curso?'
LABEL='De los casos de soporte registrados del proyecto Cobalto.'


def pending_population():
    ctx=mixed_pending();ctx['turns'].pop()
    result=clarification_result('¿Cuántos de ellos están en curso?',plan(
        'clarification_required',message='¿A cuáles te refieres?',
        clarification_options=['De las tareas de prioridad alta del proyecto Cobalto.',LABEL]),
        ctx,prepare(ctx))
    ctx['turns'].append(result)
    return ctx


def sql(fragment=None):
    return {'step_id':'sql','tool':'sql_query','domain':'cobalto',
            'query':FULL,'user_fragment':fragment}


class ClarifiedSQLTests(unittest.TestCase):
    def test_recorded_missing_fragment_uses_pending_resolved_question(self):
        for fragment in (None,'','  '):
            with self.subTest(fragment=fragment):
                ctx=pending_population();proposed=plan(resolved_question=FULL,steps=[sql(fragment)])
                obj=orch(ctx,proposed)
                obj.ask(LABEL,'conv',latest_pending(ctx)['id'],'2')
                self.assertEqual(proposed.steps[0].user_fragment,FULL)
                self.assertEqual(obj._prepare_sql_steps.call_args.args[0],FULL)

    def test_real_sql_preparation_receives_filter_from_pending_question(self):
        ctx=pending_population();proposed=plan(resolved_question=FULL,steps=[sql()])
        obj=orch(ctx,proposed)
        obj._prepare_sql_steps=O['OrchestratorService']._prepare_sql_steps.__get__(obj)
        candidate={'request_mode':'new','execute_scope_ids':['scope'],'scopes':[{
            'scope_id':'scope','domain':'cobalto','entity':'support.cases','criteria':{
                'population':{'statement':'Casos de soporte de Cobalto.','origin':'user'},
                'status':{'statement':'Casos en curso.','origin':'user','evidence_quote':'están en curso'}}}]}
        obj.analysis_state_service=SimpleNamespace(resolve=Mock(return_value=candidate))
        normalize=load_code('orchestrator_service.py',{'normalize_user_fragment'})['normalize_user_fragment']
        with patch.dict(O,{'build_documentary_context':build_documentary_context,
                          'bind_analysis_criteria':bind_analysis_criteria,'normalize_user_fragment':normalize}):
            result=obj.ask(LABEL,'conv',latest_pending(ctx)['id'],'2')
        obj.analysis_state_service.resolve.assert_called_once()
        self.assertEqual(obj.analysis_state_service.resolve.call_args.args[0],FULL)
        self.assertIsNone(proposed.steps[0].preparation_error)
        self.assertEqual(proposed.steps[0].analysis_scope_id,'scope')
        self.assertIn('Casos en curso.',proposed.steps[0].query)
        self.assertNotIn('prioridad HIGH',proposed.steps[0].query)
        self.assertEqual(result['question'],LABEL)
        self.assertEqual(result['resolved_question'],FULL)

    def test_without_pending_model_rewrite_cannot_supply_missing_fragment(self):
        proposed=plan(resolved_question=FULL,steps=[sql()])
        obj=orch({'turns':[]},proposed)
        obj.ask('Cuenta casos','conv')
        self.assertIsNone(proposed.steps[0].user_fragment)
        self.assertIsNone(proposed.resolved_question)
        self.assertEqual(obj._prepare_sql_steps.call_args.args[0],'Cuenta casos')

    def test_nonliteral_existing_fragment_is_not_overwritten(self):
        ctx=pending_population();proposed=plan(resolved_question=FULL,steps=[sql('Cuenta casos HIGH con SLA vencido')])
        obj=orch(ctx,proposed);obj.ask(LABEL,'conv',latest_pending(ctx)['id'],'2')
        self.assertEqual(proposed.steps[0].user_fragment,'Cuenta casos HIGH con SLA vencido')
        normalize=load_code('orchestrator_service.py',{'normalize_user_fragment'})['normalize_user_fragment']
        with self.assertRaises(ValueError):
            normalize(proposed.steps[0].user_fragment,FULL)

    def test_multiple_sql_steps_still_require_distinct_literal_fragments(self):
        ctx=pending_population();second=sql();second['step_id']='sql2'
        proposed=plan(resolved_question=FULL,steps=[sql(),second])
        obj=orch(ctx,proposed);obj.ask(LABEL,'conv',latest_pending(ctx)['id'],'2')
        self.assertTrue(all(s.user_fragment is None for s in proposed.steps))

    def test_mixed_sources_do_not_reuse_whole_resolved_question_as_sql_fragment(self):
        ctx=pending_population();proposed=plan(resolved_question=FULL,steps=[sql(),{
            'step_id':'doc','tool':'rag_search','domain':'cobalto','query':'SLA'}])
        obj=orch(ctx,proposed);obj.ask(LABEL,'conv',latest_pending(ctx)['id'],'2')
        self.assertIsNone(proposed.steps[0].user_fragment)

    def test_existing_literal_fragment_and_previous_turns_are_preserved(self):
        ctx=pending_population();before=copy.deepcopy(ctx)
        proposed=plan(resolved_question=FULL,steps=[sql('están en curso')])
        obj=orch(ctx,proposed);obj.ask(LABEL,'conv',latest_pending(ctx)['id'],'2')
        self.assertEqual(proposed.steps[0].user_fragment,'están en curso')
        self.assertEqual(ctx,before)

    def test_missing_resolved_question_still_requests_clarification(self):
        ctx=pending_population();proposed=plan(steps=[sql()])
        obj=orch(ctx,proposed)
        result=obj.ask(LABEL,'conv',latest_pending(ctx)['id'],'2')
        self.assertEqual(result['status'],'clarification_required')
        obj._prepare_sql_steps.assert_not_called()
        obj._execute_validated_plan.assert_not_called()


if __name__=='__main__':
    unittest.main(verbosity=2)
