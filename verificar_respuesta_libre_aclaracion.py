"""Resolución de aclaración de texto libre con reconsideración interna acotada."""
from verificar_correccion_alcance_ausente import *
from verificar_aclaraciones import pending,context,prepare
from backend.app.services.conversation_clarification_service import FreeTextClarificationReview,review_free_text_clarification

REPLY='Conserva los registros del proyecto indicado que cumplen la regla documental, sin filtrar por categoría. Cuenta cuántos hay.'

def free_context():
    ctx=pending();item=ctx['turns'][-1]['pending_clarification']
    item['stage']='specify_filters';item['options']=[]
    item['message']='¿Qué criterios deseas conservar?'
    return ctx

def repeat_plan():return plan('clarification_required',message='¿Qué criterios deseas conservar?',resolved_question=REPLY)
def complete_review():return FreeTextClarificationReview(status='complete',evidence_quotes=[REPLY],missing_information=[],reason='La respuesta expresa la selección y el conteo.')
def ready_reply():return plan('ready',resolved_question=REPLY,steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto','user_fragment':REPLY}])
def planner_for(outputs):
    obj=P['PlannerService'].__new__(P['PlannerService']);obj.model='mock';obj.client=scope_client(*outputs)
    obj.get_monday_metadata_context=Mock(return_value={})
    return obj

class FreeTextReplyTests(unittest.TestCase):
    def test_repeated_clarification_is_reconsidered_with_current_reply_evidence(self):
        ctx=free_context();before=copy.deepcopy(ctx)
        obj=planner_for([repeat_plan(),complete_review(),ready_reply()])
        result,_=obj.plan_with_metadata(REPLY,CAT_NOOP,ctx)
        self.assertEqual(result.status,'ready');self.assertEqual(result.resolved_question,REPLY)
        self.assertEqual(obj.client.responses.parse.call_count,3)
        self.assertEqual(ctx['turns'],before['turns'])
        types=[c.kwargs['text_format'] for c in obj.client.responses.parse.call_args_list]
        self.assertIs(types[1],FreeTextClarificationReview)
        review_payload=json.loads(obj.client.responses.parse.call_args_list[1].kwargs['input'][-1]['content'])
        self.assertEqual(review_payload['current_reply'],REPLY)
        self.assertEqual(review_payload['pending_clarification']['stage'],'specify_filters')

    def test_actual_planner_through_orchestrator_clears_pending_and_executes_ready_plan(self):
        ctx=free_context();obj=orch(ctx,repeat_plan())
        obj.project_catalog_service.get_catalog=lambda:CAT_NOOP
        obj.planner=planner_for([repeat_plan(),complete_review(),ready_reply()])
        result=obj.ask(REPLY,'conv')
        self.assertEqual(result['status'],'success')
        self.assertIsNone(result.get('pending_clarification'))
        obj._execute_validated_plan.assert_called_once()
        self.assertEqual(obj._execute_validated_plan.call_args.kwargs['question'],REPLY)

    def test_incomplete_response_does_not_trigger_replan(self):
        obj=planner_for([repeat_plan(),FreeTextClarificationReview(status='incomplete',
            evidence_quotes=[],missing_information=['Entidad no identificada.'],reason='Falta un referente indispensable.')])
        with patch.dict(P,{'deferred_monday_metadata_catalog':lambda *a:{}}):
            result,_=obj.plan_with_metadata('No sé.',CAT_NOOP,free_context())
        self.assertEqual(result.status,'clarification_required')
        self.assertEqual(obj.client.responses.parse.call_count,2)

    def test_fabricated_quote_or_missing_information_prevents_reconsideration(self):
        for review in [complete_review().model_copy(update={'evidence_quotes':['Texto no escrito.']}),
                       complete_review().model_copy(update={'missing_information':['Falta entidad.']}),
                       complete_review().model_copy(update={'evidence_quotes':[]})]:
            with self.subTest(review=review):
                client=scope_client(review)
                self.assertIsNone(review_free_text_clarification(client,'mock',REPLY,prepare(free_context()),repeat_plan()))
                client.responses.parse.assert_called_once()

    def test_ready_initial_plan_needs_no_reply_review(self):
        obj=planner_for([ready_reply()]);result,_=obj.plan_with_metadata(REPLY,CAT_NOOP,free_context())
        self.assertEqual(result.status,'ready');obj.client.responses.parse.assert_called_once()

    def test_reconsideration_can_still_clarify_another_indispensable_missing_datum(self):
        specific=plan('clarification_required',message='¿Cuál es el intervalo temporal?',resolved_question=REPLY)
        obj=planner_for([repeat_plan(),complete_review(),specific])
        with patch.dict(P,{'deferred_monday_metadata_catalog':lambda *a:{}}):
            result,_=obj.plan_with_metadata(REPLY,CAT_NOOP,free_context())
        self.assertEqual(result.status,'clarification_required')
        self.assertEqual(result.message,specific.message)
        self.assertEqual(obj.client.responses.parse.call_count,3)

    def test_review_provider_exception_propagates_without_fake_resolution(self):
        obj=planner_for([repeat_plan(),RuntimeError('simulated provider failure')])
        with self.assertRaisesRegex(RuntimeError,'simulated provider failure'):
            obj.plan_with_metadata(REPLY,CAT_NOOP,free_context())

if __name__=='__main__':unittest.main(verbosity=2)
