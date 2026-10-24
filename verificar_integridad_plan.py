"""Regresión acumulada: IDs únicos antes de preparar o ejecutar el plan."""
from verificar_espacios_evidencia_sql import *
from verificar_aclaraciones import O,plan,orch,latest_pending,QueryResponse
from verificar_sql_aclarado import pending_population,FULL,LABEL,sql

class PlanIntegrityTests(unittest.TestCase):
    def step(self):return {'step_id':'step_1','tool':'sql_query','domain':'cobalto','query':GROUP_Q,'user_fragment':GROUP_Q}
    def normalize(self,p):return O['OrchestratorService']._normalize_plan_identity(p)
    def test_recorded_duplicate_is_collapsed_before_preparation(self):
        proposed=plan(steps=[self.step(),self.step()]);before=proposed.model_dump()
        obj=orch({'turns':[]},proposed);result=obj.ask(GROUP_Q,'conv')
        self.assertEqual(result['status'],'success');obj._prepare_sql_steps.assert_called_once();obj._execute_validated_plan.assert_called_once()
        prepared=obj._prepare_sql_steps.call_args.args[1];executed=obj._execute_validated_plan.call_args.kwargs['plan']
        self.assertEqual(len(prepared.steps),1);self.assertEqual(len(executed.steps),1)
        self.assertEqual(proposed.model_dump(),before)
    def test_alias_of_same_step_object_is_not_prepared_twice(self):
        proposed=plan(steps=[self.step()]);proposed.steps.append(proposed.steps[0]);before=proposed.model_dump()
        normalized=self.normalize(proposed);self.assertEqual(len(normalized.steps),1)
        normalized.steps[0].query+=' backend criteria'
        self.assertEqual(proposed.model_dump(),before)
    def test_same_id_with_any_content_difference_is_rejected(self):
        changes=[{'query':'Otro conteo'},{'user_fragment':'Otra petición'},{'domain':'atlas'},
            {'tool':'rag_search'},{'depends_on':['doc']},{'priority':'HIGH'},{'query':GROUP_Q+' '}]
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError):self.normalize(plan(steps=[self.step(),{**self.step(),**change}]))
    def test_distinct_ids_are_never_semantically_deduplicated(self):
        proposed=plan(steps=[self.step(),{**self.step(),'step_id':'step_2'}])
        normalized=self.normalize(proposed);self.assertEqual([s.step_id for s in normalized.steps],['step_1','step_2'])
    def test_exact_duplicate_keeps_dependency_identity_and_order(self):
        doc={'step_id':'doc','tool':'rag_search','domain':'cobalto','query':'Regla documental'}
        step={**self.step(),'depends_on':['doc']}
        normalized=self.normalize(plan(steps=[doc,copy.deepcopy(doc),step,copy.deepcopy(step)]))
        self.assertEqual([s.step_id for s in normalized.steps],['doc','step_1']);self.assertEqual(normalized.steps[1].depends_on,['doc'])
    def test_conflicting_id_returns_structured_failure_without_preparation_or_execution(self):
        proposed=plan(steps=[self.step(),{**self.step(),'query':'Una consulta diferente'}]);obj=orch({'turns':[]},proposed)
        result=obj.ask(GROUP_Q,'conv')
        self.assertEqual(result['status'],'failed');self.assertEqual(result['error']['type'],'plan_validation_error')
        obj._prepare_sql_steps.assert_not_called();obj._execute_validated_plan.assert_not_called();obj._remember_turn.assert_called_once()
        QueryResponse.model_validate(result)
    def test_invalid_dependencies_and_empty_id_fail_before_any_preparation(self):
        cases=[[{**self.step(),'depends_on':['missing']}],
            [{**self.step(),'depends_on':['step_1']}],
            [{**self.step(),'depends_on':['step_2']},{**self.step(),'step_id':'step_2'}],
            [{**self.step(),'step_id':'  '}]]
        for steps in cases:
            with self.subTest(steps=steps):
                obj=orch({'turns':[]},plan(steps=steps));result=obj.ask(GROUP_Q,'conv')
                self.assertEqual(result['error']['type'],'plan_validation_error')
                obj._prepare_sql_steps.assert_not_called();obj._execute_validated_plan.assert_not_called()
    def test_collapsing_duplicates_allows_single_sql_clarification_fragment_fallback(self):
        ctx=pending_population();proposed=plan(resolved_question=FULL,steps=[sql(),sql()]);obj=orch(ctx,proposed)
        obj.ask(LABEL,'conv',latest_pending(ctx)['id'],'2')
        prepared=obj._prepare_sql_steps.call_args.args[1]
        self.assertEqual(len(prepared.steps),1);self.assertEqual(prepared.steps[0].user_fragment,FULL)
        self.assertEqual(obj._prepare_sql_steps.call_args.args[0],FULL)
    def test_unique_multisource_plan_is_preserved(self):
        proposed=plan(steps=[{'step_id':'doc','tool':'rag_search','domain':'cobalto','query':'Regla SLA'},
            {**self.step(),'depends_on':['doc']},{'step_id':'tasks','tool':'monday_search','domain':'cobalto'}])
        before=proposed.model_dump();normalized=self.normalize(proposed)
        self.assertEqual(normalized.model_dump(),before)
    def test_duplicate_filter_difference_is_not_discarded(self):
        first={'step_id':'tasks','tool':'monday_search','domain':'cobalto','filters':[{'column_name':'Prioridad','requested_term':'Alta'}]}
        second={**first,'filters':[{'column_name':'Prioridad','requested_term':'Media'}]}
        with self.assertRaises(ValueError):self.normalize(plan(steps=[first,second]))

if __name__=='__main__':unittest.main(verbosity=2)
