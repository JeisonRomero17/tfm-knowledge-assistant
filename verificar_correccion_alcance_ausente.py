"""Formato restringido para corregir un destino declarado vigente pero ausente."""
from verificar_transmision_retiro_ausente import *
from backend.app.services.conversation_scope_review_service import SCOPE_REVIEW_PROMPT
from pydantic import ValidationError
from typing import Literal

class AbsentScopeCorrectionTests(unittest.TestCase):
    def absent_context(self):
        ctx=scope_context(extra=True);del ctx['active_analysis']['scopes'][0]['criteria']['priority']
        return ctx
    def absent_decision(self):
        return decision(filter_target_status='already_absent',filter_absence_confirmed=True,message=None,options=[])
    def test_second_sdk_format_cannot_repeat_unique(self):
        client=scope_client(decision(),self.absent_decision())
        facts,blocked=check(client,self.absent_context());self.assertIsNone(blocked)
        fmt=client.responses.parse.call_args.kwargs['text_format']
        with self.assertRaises(ValidationError):fmt.model_validate(decision().model_dump())
        self.assertEqual(fmt.model_fields['filter_target_status'].annotation,Literal['already_absent','ambiguous'])
        self.assertEqual(facts['validated_filter_target']['criterion_keys'],[])
        self.assertEqual(facts['validated_filter_target']['already_absent_keys'],['priority'])
    def test_mock_repeating_invalid_unique_never_authorizes_removal(self):
        facts,blocked=check(scope_client(decision(),decision()),self.absent_context())
        self.assertIsNotNone(blocked)
        self.assertNotIn('validated_filter_target',facts)
    def test_uncertain_semantic_absence_can_still_clarify(self):
        ambiguous=decision(filter_target_status='ambiguous',message='¿Qué condición identifica?',options=[])
        _,blocked=check(scope_client(decision(),ambiguous),self.absent_context())
        self.assertIsNotNone(blocked)
    def test_correction_schema_does_not_allow_changing_scope_or_keys(self):
        client=scope_client(decision(),self.absent_decision());check(client,self.absent_context())
        fmt=client.responses.parse.call_args.kwargs['text_format']
        for update in [{'filter_target_scope_id':'other'},{'filter_target_keys':['status']}]:
            with self.subTest(update=update),self.assertRaises(ValidationError):
                fmt.model_validate({**self.absent_decision().model_dump(),**update})
    def test_existing_filter_keeps_normal_format(self):
        client=scope_client(decision());check(client,scope_context())
        self.assertIs(client.responses.parse.call_args.kwargs['text_format'],ScopeReview)
    def test_correction_receives_current_statements(self):
        ctx=self.absent_context();client=scope_client(decision(),self.absent_decision());check(client,ctx)
        payload=json.loads(client.responses.parse.call_args.kwargs['input'][-1]['content'])
        self.assertEqual(payload['current_scope_criteria'],ctx['active_analysis']['scopes'][0]['criteria'])
    def test_updated_instructions_have_one_consistent_filter_section_without_specific_examples(self):
        section=SCOPE_REVIEW_PROMPT.split('CLASIFICACIÓN ÚNICA DE INSTRUCCIONES DE FILTROS:')[1]
        for term in ['Cobalto','HIGH','ULTRA',"['priority']",'Ejemplo']:
            self.assertNotIn(term,section)
        self.assertNotIn('INSTRUCCIONES EXPLÍCITAS DE FILTROS:',SCOPE_REVIEW_PROMPT)
        self.assertIn('no equivale a filtrar',section)

if __name__=='__main__':unittest.main(verbosity=2)
