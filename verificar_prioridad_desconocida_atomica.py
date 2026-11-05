"""Regresión acumulada: filtros desconocidos fuera de population.
Servicios externos y decisiones LLM simulados; no demuestra exactitud semántica del LLM real.
"""
from verificar_resultado_sql_vacio import *
from verificar_revision_candidato_actual import make_client
from verificar_composicion_poblacion import CAT, BASE, change, set_base, remove
from backend.app.services.analysis_state_service import (
    AnalysisStateService, AnalysisStateReview, STATE_SYSTEM_PROMPT, STATE_REVIEW_PROMPT)

QUESTION = 'Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad ULTRA han incumplido su SLA?'
MIXED_ULTRA = 'Casos de soporte de Cobalto de prioridad ULTRA.'

def op(key, statement, origin='user'):
    return {'action':'set','key':key,'statement':statement,'origin':origin,
            'evidence_quote':QUESTION}

def proposal(mixed=False):
    ops=[op('population',MIXED_ULTRA if mixed else BASE),
         op('sla_rule','Casos que han incumplido el SLA documentado de Cobalto.','documentation')]
    if not mixed: ops.append(op('priority','Casos con prioridad ULTRA.'))
    return change(ops,mode='new')

def clean_review():
    return AnalysisStateReview(valid=True,errors=[],population_composition='base_only',
        normalization_preserves_selection=True,population_issues=[])

def mixed_review(valid=False):
    return AnalysisStateReview(valid=valid,errors=[],population_composition='requires_normalization',
        normalization_preserves_selection=False,population_issues=[
            'scope_id=sla; population='+MIXED_ULTRA+'; separar prioridad ULTRA en priority sin perderla.'])

def resolve_new(outputs):
    client=make_client(outputs)
    state=AnalysisStateService(client,'mock').resolve(QUESTION,{},CAT)
    return state,client

class UnknownPriorityAtomicTests(unittest.TestCase):
    def test_clean_unknown_priority_is_preserved_without_invented_sla(self):
        state,client=resolve_new([proposal(),clean_review()])
        criteria=state['scopes'][0]['criteria']
        self.assertEqual(criteria['population']['statement'],BASE)
        self.assertEqual(criteria['priority']['statement'],'Casos con prioridad ULTRA.')
        self.assertEqual(criteria['priority']['origin'],'user')
        self.assertEqual(criteria['sla_rule']['origin'],'documentation')
        self.assertNotIn('HIGH',str(criteria));self.assertNotIn('8 horas',str(criteria))
        self.assertEqual(client.responses.parse.call_count,2)

    def test_recorded_mixed_population_without_priority_key_gets_one_correction(self):
        state,client=resolve_new([proposal(True),mixed_review(),proposal(),clean_review()])
        criteria=state['scopes'][0]['criteria']
        self.assertEqual(set(criteria),{'population','priority','sla_rule'})
        self.assertEqual(criteria['population']['statement'],BASE)
        self.assertIn('ULTRA',criteria['priority']['statement'])
        self.assertEqual(client.responses.parse.call_count,4)

    def test_repeated_mixed_proposal_is_blocked_instead_of_saved(self):
        with self.assertRaisesRegex(ValueError,'requires_normalization'):
            resolve_new([proposal(True),mixed_review(),proposal(True),mixed_review()])

    def test_valid_flag_cannot_override_requires_normalization(self):
        with self.assertRaisesRegex(ValueError,'requires_normalization'):
            resolve_new([proposal(True),mixed_review(True),proposal(True),mixed_review(True)])

    def test_remove_only_priority_keeps_documentary_rule_and_base(self):
        previous,_=resolve_new([proposal(),clean_review()]);before=copy.deepcopy(previous)
        question='Quita únicamente el filtro de prioridad.'
        client=make_client([change([remove('priority',question)]),clean_review()])
        state=AnalysisStateService(client,'mock').resolve(question,
            {'turns':[{'analysis_state':previous}]},CAT)
        criteria=state['scopes'][0]['criteria']
        self.assertEqual(set(criteria),{'population','sla_rule'})
        self.assertEqual(criteria['population'],previous['scopes'][0]['criteria']['population'])
        self.assertEqual(criteria['sla_rule'],previous['scopes'][0]['criteria']['sla_rule'])
        self.assertNotIn('ULTRA',criteria['population']['statement'])
        self.assertEqual(previous,before)

    def test_unknown_filter_instruction_and_review_are_both_explicit(self):
        self.assertIn('VALORES SOLICITADOS SIN DEFINICIÓN',STATE_SYSTEM_PROMPT)
        self.assertIn('restricciones que SOLO figuran en population',STATE_REVIEW_PROMPT)
        self.assertIn('No apruebes ese candidato por ser no respondible',STATE_REVIEW_PROMPT)
        description=AnalysisStateReview.model_fields['population_composition'].description
        self.assertIn('NO tiene key propia',description)

if __name__=='__main__': unittest.main(verbosity=2)
