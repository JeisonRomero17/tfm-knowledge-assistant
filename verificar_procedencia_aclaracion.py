"""Citas actuales y referentes previos: resolución de aclaración sin mezclarlos."""
from verificar_destino_ausente_incompleto import *
from verificar_respuesta_libre_aclaracion import free_context,repeat_plan,ready_reply,planner_for
from verificar_aclaraciones import plan
from backend.app.services.conversation_clarification_service import FreeTextClarificationReview,review_free_text_clarification,ClarificationContextEvidence

CURRENT='Quita únicamente el criterio de incumplimiento del SLA. ¿Cuántos casos hay en total?'
HISTORY='Conserva todos los casos de soporte de Cobalto'

def historical_context():
    ctx=free_context()
    ctx['turns'][-1]['analysis_state']={'request_mode':'follow_up','execute_scope_ids':['scope'], 'scopes':[{
        'scope_id':'scope','domain':'cobalto','entity':'support.cases','criteria':{'population':{
            'origin':'user','statement':'Casos de soporte de Cobalto.','evidence_quote':HISTORY}}}]}
    ctx['turns'][-1]['pending_clarification']['reference_focus']={
        'executions':[{'step_id':'sql','tool':'sql_query','domain':'cobalto','status':'success'}],
        'result_populations':[{'domain':'cobalto','entity':'support.cases'}]}
    return ctx

def mixed_review():
    return FreeTextClarificationReview(status='complete',evidence_quotes=[json.dumps(CURRENT,ensure_ascii=False),json.dumps(HISTORY,ensure_ascii=False)],missing_information=[],reason='La instrucción actual y su referente previo resuelven el alcance.')

class ClarificationProvenanceTests(unittest.TestCase):
    def evaluate(self,review,ctx=None):
        client=scope_client(review)
        result=review_free_text_clarification(client,'mock',CURRENT,prepare(ctx or historical_context()),repeat_plan())
        client.responses.parse.assert_called_once();return result
    def test_exact_recorded_mixed_quotes_are_separated_with_verified_provenance(self):
        result=self.evaluate(mixed_review())
        self.assertIsNotNone(result);self.assertEqual(result.evidence_quotes,[CURRENT])
        self.assertTrue(any(ref.source=='active_analysis' and ref.quote==HISTORY for ref in result.context_evidence))
    def test_quoted_current_reply_alone_is_valid(self):
        review=mixed_review();review.evidence_quotes=[json.dumps(CURRENT)]
        self.assertIsNotNone(self.evaluate(review))
    def test_explicit_context_reference_is_checked_against_its_named_source(self):
        review=mixed_review();review.evidence_quotes=[CURRENT]
        review.context_evidence=[ClarificationContextEvidence(source='active_analysis',quote=HISTORY)]
        self.assertIsNotNone(self.evaluate(review))
        review.context_evidence=[ClarificationContextEvidence(source='pending_clarification',quote=HISTORY)]
        self.assertIsNone(self.evaluate(review))
    def test_history_alone_does_not_replace_current_instruction(self):
        review=mixed_review();review.evidence_quotes=[HISTORY]
        self.assertIsNone(self.evaluate(review))
    def test_unverified_or_fabricated_quote_remains_blocked(self):
        review=mixed_review();review.evidence_quotes.append('Una instrucción que no figura en ninguna fuente.')
        self.assertIsNone(self.evaluate(review))
    def test_proposed_clarification_cannot_validate_its_own_evidence(self):
        review=mixed_review();review.evidence_quotes=[CURRENT,'FRASE EXCLUSIVA DEL PLAN PROPUESTO']
        client=scope_client(review)
        proposed=plan('clarification_required',message='FRASE EXCLUSIVA DEL PLAN PROPUESTO')
        self.assertIsNone(review_free_text_clarification(client,'mock',CURRENT,prepare(historical_context()),proposed))
    def test_complete_still_requires_no_missing_information(self):
        for update in [{'missing_information':['Falta un dato indispensable.']},{'status':'uncertain'}]:
            with self.subTest(update=update):self.assertIsNone(self.evaluate(mixed_review().model_copy(update=update)))
    def test_review_does_not_mutate_current_context_or_input_review(self):
        ctx=historical_context();before=copy.deepcopy(ctx);review=mixed_review();original=review.model_dump()
        self.evaluate(review,ctx);self.assertEqual(ctx,before);self.assertEqual(review.model_dump(),original)
    def test_actual_planner_and_orchestrator_reconsider_once_and_clear_pending(self):
        ctx=historical_context()
        repeated=plan('clarification_required',message='¿Qué criterios de la selección anterior quieres conservar?',resolved_question=CURRENT)
        ready=plan('ready',resolved_question=CURRENT,steps=[{'step_id':'sql','tool':'sql_query','domain':'cobalto','user_fragment':CURRENT}])
        obj=orch(ctx,repeated);obj.project_catalog_service.get_catalog=lambda:CAT_NOOP
        obj.planner=planner_for([repeated,mixed_review(),ready])
        result=obj.ask(CURRENT,'conv')
        self.assertEqual(result['status'],'success');self.assertIsNone(result.get('pending_clarification'))
        self.assertEqual(obj.planner.client.responses.parse.call_count,3)
        obj._execute_validated_plan.assert_called_once()
        self.assertEqual(obj._execute_validated_plan.call_args.kwargs['question'],CURRENT)
        replan_input=obj.planner.client.responses.parse.call_args.kwargs['input']
        self.assertIn('context_evidence',str(replan_input))
    def test_strict_sdk_schema_requires_both_provenance_channels(self):
        from openai.lib._pydantic import to_strict_json_schema
        schema=to_strict_json_schema(FreeTextClarificationReview)
        self.assertIn('evidence_quotes',schema['required']);self.assertIn('context_evidence',schema['required'])

if __name__=='__main__':unittest.main(verbosity=2)
