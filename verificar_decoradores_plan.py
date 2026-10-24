"""Regresión con decoradores REALES de rendimiento y snapshot del esquema."""
from verificar_integridad_plan import *
from verificar_aclaraciones import load_code
from backend.app.services.performance_service import measure_stage as real_measure_stage
from backend.app.services.schema_registry_service import schema_snapshot_scope as real_schema_snapshot_scope
from contextlib import redirect_stdout
import io

SOURCE='orchestrator_service.py'

def decorated_class():
    return load_code(SOURCE,{'OrchestratorService'},{**O,
        'measure_stage':real_measure_stage,'schema_snapshot_scope':real_schema_snapshot_scope})['OrchestratorService']

class RealPlanDecoratorTests(unittest.TestCase):
    def prepared_instance(self,proposed):
        base=orch({'turns':[]},proposed);cls=decorated_class();obj=cls.__new__(cls)
        obj.__dict__.update(base.__dict__);return obj
    def test_static_normalizer_called_from_instance_with_real_decorators(self):
        cls=decorated_class();obj=cls.__new__(cls)
        proposed=plan(steps=[{'step_id':'s','tool':'sql_query','domain':'cobalto','query':GROUP_Q}])
        with redirect_stdout(io.StringIO()) as output:result=obj._normalize_plan_identity(proposed)
        self.assertEqual(len(result.steps),1);self.assertNotIn('state.prepare_total',output.getvalue())
    def test_duplicate_normalizer_called_from_instance_without_type_error(self):
        cls=decorated_class();obj=cls.__new__(cls)
        step={'step_id':'s','tool':'sql_query','domain':'cobalto','query':GROUP_Q}
        self.assertEqual(len(obj._normalize_plan_identity(plan(steps=[step,step])).steps),1)
    def test_actual_ask_decorators_allow_single_step_to_reach_preparation(self):
        obj=self.prepared_instance(plan(steps=[{'step_id':'s','tool':'sql_query','domain':'cobalto','query':GROUP_Q}]))
        with redirect_stdout(io.StringIO()):result=obj.ask(GROUP_Q,'conv')
        self.assertEqual(result['status'],'success');obj._prepare_sql_steps.assert_called_once();obj._execute_validated_plan.assert_called_once()
    def test_actual_ask_decorators_collapse_duplicate_before_preparation(self):
        step={'step_id':'s','tool':'sql_query','domain':'cobalto','query':GROUP_Q}
        obj=self.prepared_instance(plan(steps=[step,step]))
        with redirect_stdout(io.StringIO()):result=obj.ask(GROUP_Q,'conv')
        self.assertEqual(result['status'],'success')
        self.assertEqual(len(obj._prepare_sql_steps.call_args.args[1].steps),1)
    def test_preparation_still_measured_by_real_decorator(self):
        cls=decorated_class();obj=cls.__new__(cls)
        with redirect_stdout(io.StringIO()) as output:result=obj._prepare_sql_steps(GROUP_Q,plan(),{'turns':[]},{})
        self.assertEqual(result,{'execute_scope_ids':[]})
        self.assertIn('"stage": "state.prepare_total"',output.getvalue())
    def test_conflicting_plan_still_returns_controlled_failure_with_real_decorators(self):
        step={'step_id':'s','tool':'sql_query','domain':'cobalto','query':GROUP_Q}
        obj=self.prepared_instance(plan(steps=[step,{**step,'query':'Diferente'}]))
        with redirect_stdout(io.StringIO()):result=obj.ask(GROUP_Q,'conv')
        self.assertEqual(result['status'],'failed');self.assertEqual(result['error']['type'],'plan_validation_error')
        obj._prepare_sql_steps.assert_not_called();obj._execute_validated_plan.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
