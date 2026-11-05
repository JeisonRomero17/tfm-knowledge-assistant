"""Respuesta libre completa ante aclaraciones con opciones."""
from verificar_ambiguedad_fundamentada import *
from verificar_respuesta_libre_aclaracion import planner_for,repeat_plan,complete_review,ready_reply,REPLY
from verificar_fuente_fragmento_aclarado import ClarifiedLiteralSourceTests,CURRENT,RESOLVED
from verificar_procedencia_aclaracion import historical_context
from backend.app.services.conversation_clarification_service import FreeTextClarificationReview

class ChoiceFreeReplyTests(unittest.TestCase):
    def context(self):
        ctx=historical_context();pending=ctx['turns'][-1]['pending_clarification']
        pending['stage']='choose';pending['options']=['Conservar selección vigente.','Usar otra selección.']
        return ctx
    def test_choose_free_reply_is_reviewed_and_replanned(self):
        ctx=self.context();before=copy.deepcopy(ctx)
        obj=planner_for([repeat_plan(),complete_review(),ready_reply()])
        result,_=obj.plan_with_metadata(REPLY,CAT_NOOP,ctx)
        self.assertEqual(result.status,'ready');self.assertEqual(obj.client.responses.parse.call_count,3)
        self.assertEqual(ctx['turns'],before['turns'])
        payload=json.loads(obj.client.responses.parse.call_args_list[1].kwargs['input'][-1]['content'])
        self.assertEqual(payload['pending_clarification']['stage'],'choose')
    def test_uncertain_choose_reply_keeps_clarification(self):
        review=FreeTextClarificationReview(status='uncertain',evidence_quotes=[],missing_information=['Falta identificar la selección.'],reason='Referencia insuficiente.')
        obj=planner_for([repeat_plan(),review])
        with patch.dict(P,{'deferred_monday_metadata_catalog':lambda *a:{}}):
            result,_=obj.plan_with_metadata('Esa.',CAT_NOOP,self.context())
        self.assertEqual(result.status,'clarification_required');self.assertEqual(obj.client.responses.parse.call_count,2)
    def test_initial_ready_plan_does_not_add_review(self):
        obj=planner_for([ready_reply()]);result,_=obj.plan_with_metadata(REPLY,CAT_NOOP,self.context())
        self.assertEqual(result.status,'ready');obj.client.responses.parse.assert_called_once()
    def test_integrated_choice_reply_reaches_real_state_preparation_preserving_status(self):
        ctx=self.context();scope=ctx['turns'][-1]['analysis_state']['scopes'][0]
        scope['criteria']['status']={'origin':'user','statement':'Casos con estado CLOSED.','evidence_quote':'con estado CLOSED'}
        current='Quita únicamente el criterio de incumplimiento del SLA y conserva los demás filtros. ¿Cuántos casos hay?'
        helper=ClarifiedLiteralSourceTests();obj,proposed=helper.setup_orch(ctx=ctx,fragment=current)
        candidate=obj.analysis_state_service.resolve.return_value
        candidate['scopes'][0]['criteria']['status']=copy.deepcopy(scope['criteria']['status'])
        initial=plan('clarification_required',message='¿Selección vigente u otra?',resolved_question=current)
        review=FreeTextClarificationReview(status='complete',evidence_quotes=[current],missing_information=[],reason='Retira solo una condición y conserva el resto.')
        obj.planner=planner_for([initial,review,proposed])
        result=helper.run_real_prepare(obj,current)
        self.assertEqual(result['status'],'success');self.assertIsNone(proposed.steps[0].preparation_error)
        obj._execute_validated_plan.assert_called_once()
        self.assertEqual(obj.planner.client.responses.parse.call_count,3)
        self.assertIn('CLOSED',proposed.steps[0].query)
        self.assertEqual(candidate['scopes'][0]['criteria']['status'],scope['criteria']['status'])

if __name__=='__main__':unittest.main(verbosity=2)
