"""Auditoría tipada obligatoria antes de reutilizar composición histórica."""
from verificar_composicion_poblacion import *
from verificar_composicion_poblacion import prior_state, change, set_base, BASE, SLA_Q, CAT
from backend.app.services.analysis_state_service import AnalysisChange, AnalysisStateReview, AnalysisStateService

def duplicate_review():
    return AnalysisStateReview(valid=True,errors=[],population_composition='requires_normalization',
        population_issues=['scope_id=sla; population=Casos de soporte de Cobalto con prioridad HIGH que han incumplido su SLA.; equivalentes priority y sla_rule.'],
        normalization_preserves_selection=True)
def base_review(**kwargs):
    return AnalysisStateReview(valid=True,errors=[],population_composition='base_only',
        population_issues=[],normalization_preserves_selection=True,**kwargs)
def run(previous,outputs,policy=False):
    client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[
        SimpleNamespace(output_parsed=item) for item in outputs])))
    context={'turns':[{'analysis_state':previous}]}
    if policy:context['selection_policy']={'intent':'same_selection','question':SLA_Q,
        'scope_id':'sla','domain':'cobalto','entity':'support.cases'}
    result=AnalysisStateService(client,'mock').resolve(SLA_Q,context,CAT)
    return result,client

class PopulationAuditTests(unittest.TestCase):
    def test_valid_true_cannot_override_duplicate_classification(self):
        with self.assertRaisesRegex(ValueError,'requires_normalization'):
            run(prior_state(mixed=True),[change([]),duplicate_review(),change([]),duplicate_review()])
    def test_recorded_noop_is_repaired_then_audited(self):
        previous=prior_state(mixed=True);before=copy.deepcopy(previous)
        state,client=run(previous,[change([]),duplicate_review(),change([set_base()]),base_review()])
        self.assertEqual(state['scopes'][0]['criteria']['population']['statement'],BASE)
        for key in ['priority','sla_rule']:
            self.assertEqual(state['scopes'][0]['criteria'][key],previous['scopes'][0]['criteria'][key])
        self.assertEqual(client.responses.parse.call_count,4)
        self.assertEqual(state['population_composition_audit'],{'version':1,'scope_ids':['sla']})
        self.assertEqual(previous,before)
    def test_uncertain_composition_never_approves(self):
        decision=AnalysisStateReview(valid=True,errors=[],population_composition='uncertain',
            population_issues=['Condición histórica sin equivalente acreditado.'])
        with self.assertRaisesRegex(ValueError,'uncertain'):
            run(prior_state(mixed=True),[change([]),decision,change([]),decision])
    def test_normalization_must_explicitly_preserve_selection(self):
        decision=base_review();decision.normalization_preserves_selection=False
        with self.assertRaisesRegex(ValueError,'conservación'):
            run(prior_state(mixed=True),[change([set_base()]),decision,change([set_base()]),decision])
    def test_inconsistent_clean_classification_with_issues_is_blocked(self):
        decision=base_review();decision.population_issues=['Pendiente normalizar sla.']
        with self.assertRaisesRegex(ValueError,'contradictoria'):
            run(prior_state(),[change([]),decision,change([]),decision])
    def test_legacy_exact_preservation_does_not_skip_new_audit(self):
        state,client=run(prior_state(),[change([]),base_review()],policy=True)
        self.assertEqual(client.responses.parse.call_count,2)
        # Ajuste justificado (revisión 18, C5b de E4): en same_selection con la selección verificada idéntica, la
        # revisión usa SameSelectionStateReview, subclase con los mismos campos de auditoría más las objeciones
        # tipificadas a criterios heredados. Lo que fija esta prueba se conserva: la auditoría completa se ejecuta.
        fmt=client.responses.parse.call_args_list[-1].kwargs['text_format']
        self.assertTrue(issubclass(fmt,AnalysisStateReview))
        self.assertEqual(set(AnalysisStateReview.model_fields)-set(fmt.model_fields),set())
        self.assertIn('population_composition_audit',state)
    def test_same_selection_policy_allows_reviewed_population_only_normalization(self):
        state,client=run(prior_state(mixed=True),[
            change([]),duplicate_review(),change([set_base()]),base_review()],policy=True)
        self.assertEqual(state['scopes'][0]['criteria']['population']['statement'],BASE)
        self.assertEqual(client.responses.parse.call_count,4)
    def test_audited_exact_same_criteria_reuse_fast_path(self):
        previous,_=run(prior_state(),[change([]),base_review()],policy=True)
        state,client=run(previous,[change([])],policy=True)
        self.assertEqual(client.responses.parse.call_count,1)
        self.assertEqual(state['scopes'][0]['criteria'],previous['scopes'][0]['criteria'])
    def test_audit_of_other_scope_cannot_be_reused(self):
        previous=prior_state()
        previous['population_composition_audit']={'version':1,'scope_ids':['other']}
        _,client=run(previous,[change([]),base_review()],policy=True)
        self.assertEqual(client.responses.parse.call_count,2)
    def test_normalization_does_not_allow_removing_priority_under_same_selection(self):
        correction=change([set_base(),{'action':'remove','key':'priority','statement':None,
            'origin':'user','evidence_quote':'prioridad HIGH'}])
        with self.assertRaises(ValueError):
            run(prior_state(mixed=True),[change([]),duplicate_review(),correction,base_review()],policy=True)
    def test_unaudited_population_edit_not_allowed_as_same_selection(self):
        with self.assertRaises(ValueError):
            run(prior_state(mixed=True),[change([set_base()]),change([set_base()])],policy=True)
    def test_explicit_audit_fields_are_required_in_sdk_contract(self):
        from openai.lib._pydantic import to_strict_json_schema
        schema=to_strict_json_schema(AnalysisStateReview)
        for name in ['population_composition','population_issues','normalization_preserves_selection']:
            self.assertIn(name,schema['required'])
        with self.assertRaises(ValidationError):
            AnalysisStateReview(valid=True,errors=[],population_composition='skip')
    def test_unknown_audit_version_requires_new_review(self):
        previous=prior_state()
        # Un marcador de una versión desconocida tampoco acredita auditoría.
        previous['population_composition_audit']={'version':0,'scope_ids':['sla']}
        _,client=run(previous,[change([]),base_review()],policy=True)
        self.assertEqual(client.responses.parse.call_count,2)

if __name__=='__main__':unittest.main(verbosity=2)
