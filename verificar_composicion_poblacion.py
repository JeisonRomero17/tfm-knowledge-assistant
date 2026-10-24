"""Criterios separados y normalización histórica revisada; servicios simulados."""
from verificar_conteo_sla_documentado import *
from backend.app.services.analysis_state_service import AnalysisChange, AnalysisStateReview, AnalysisStateService
from verificar_conteo_sla_documentado import SLA_SCOPE, SLA_Q, SLA_SCHEMA, sla_query, SLA_DEP
from verificar_aclaraciones import load_code

CAT={'cobalto':{'sql':{'configured':True},'confluence':{'detected':True}}}
BASE='Casos de soporte de Cobalto.'
MIXED='Casos de soporte de Cobalto con prioridad HIGH que han incumplido su SLA.'
def prior_state(mixed=False,coverage=False):
    scope=copy.deepcopy(SLA_SCOPE)
    if mixed:scope['criteria']['population']['statement']=MIXED
    if coverage:scope['criteria']['status_scope']={'statement':'Incluir tanto abiertos como cerrados.',
        'origin':'user','evidence_quote':'Incluye tanto abiertos como cerrados'}
    return {'request_mode':'follow_up','scopes':[scope],'execute_scope_ids':['sla']}
def change(ops,mode='follow_up'):
    return AnalysisChange(mode=mode,message=None,scopes=[{'scope_id':'sla','domain':'cobalto',
        'entity':'support.cases','changes':ops}],execute_scope_ids=['sla'])
def set_base(quote=SLA_Q):
    return {'action':'set','key':'population','statement':BASE,'origin':'user','evidence_quote':quote}
def remove(key,quote):
    return {'action':'remove','key':key,'statement':None,'origin':'user','evidence_quote':quote}
def resolver(previous,question,outputs):
    client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=[
        SimpleNamespace(output_parsed=value) for value in outputs])))
    result=AnalysisStateService(client,'mock').resolve(question,{'turns':[{'analysis_state':previous}]},CAT)
    return result,client
def approved():return AnalysisStateReview(valid=True,errors=[])

class PopulationCompositionTests(unittest.TestCase):
    def test_correct_separate_criteria_are_approved_on_first_review(self):
        state,client=resolver(prior_state(),SLA_Q,[change([]),approved()])
        self.assertEqual(state['scopes'][0]['criteria']['population']['statement'],BASE)
        self.assertEqual(client.responses.parse.call_count,2)
        review=client.responses.parse.call_args_list[-1].kwargs
        developer=' '.join(m['content'] for m in review['input'] if m['role']=='developer')
        self.assertIn('INTERSECCIÓN',developer)
        self.assertIn('NO omite HIGH ni incumplimiento',developer)
    def test_status_coverage_correction_keeps_base_and_separate_filters(self):
        state,_=resolver(prior_state(coverage=True),SLA_Q,[
            change([remove('status_scope','Incluye tanto abiertos como cerrados')]),approved()])
        criteria=state['scopes'][0]['criteria']
        self.assertEqual(criteria['population']['statement'],BASE)
        self.assertEqual(set(criteria),{'population','priority','sla_rule'})
        self.assertEqual(criteria['sla_rule']['origin'],'documentation')
    def test_retry_does_not_require_duplicating_filters_in_population(self):
        previous=prior_state(coverage=True)
        rejected=AnalysisStateReview(valid=False,errors=[
            'population debe incorporar HIGH e incumplimiento; status_scope redundante'])
        state,client=resolver(previous,SLA_Q,[change([]),rejected,
            change([remove('status_scope','Incluye tanto abiertos como cerrados')]),approved()])
        self.assertEqual(state['scopes'][0]['criteria']['population']['statement'],BASE)
        correction=client.responses.parse.call_args_list[2].kwargs['input'][-1]['content']
        self.assertIn('no sigas esa redistribución',correction)
        self.assertEqual(client.responses.parse.call_count,4)
    def test_recorded_historical_population_can_be_normalized_without_losing_filters(self):
        previous=prior_state(mixed=True);before=copy.deepcopy(previous)
        state,_=resolver(previous,SLA_Q,[change([set_base()]),approved()])
        criteria=state['scopes'][0]['criteria']
        self.assertEqual(criteria['population']['statement'],BASE)
        for key in ['priority','sla_rule']:
            self.assertEqual(criteria[key],previous['scopes'][0]['criteria'][key])
        self.assertEqual(previous,before)
    def test_remove_sla_from_mixed_history_keeps_only_priority(self):
        question='Quita únicamente el filtro de incumplimiento del SLA y conserva la prioridad HIGH. Cuenta los casos de soporte de Cobalto.'
        state,_=resolver(prior_state(mixed=True),question,[
            change([set_base(question),remove('sla_rule','Quita únicamente el filtro de incumplimiento del SLA')]),approved()])
        criteria=state['scopes'][0]['criteria']
        self.assertEqual(set(criteria),{'population','priority'})
        self.assertEqual(criteria['population']['statement'],BASE)
        q=sla_query();q.criteria=[c for c in q.criteria if c.key!='sla_rule']
        sql=compile_structured_query(q,state['scopes'][0],SLA_SCHEMA,SLA_DEP)['sql']
        self.assertIn("""WHERE ("priority" = 'HIGH')""",sql)
        self.assertNotIn('CASE',sql);self.assertNotIn('8',sql)
    def test_remove_priority_after_sla_does_not_keep_hidden_filter(self):
        previous=prior_state()
        del previous['scopes'][0]['criteria']['sla_rule']
        question='Quita únicamente el filtro de prioridad. Cuenta los casos de soporte de Cobalto.'
        state,_=resolver(previous,question,[change([remove('priority','Quita únicamente el filtro de prioridad')]),approved()])
        criteria=state['scopes'][0]['criteria']
        self.assertEqual(set(criteria),{'population'})
        q=sla_query();q.criteria=[c for c in q.criteria if c.key=='population']
        self.assertEqual(compile_structured_query(q,state['scopes'][0],SLA_SCHEMA)['sql'],
            'SELECT COUNT(*) AS count\nFROM support.cases;')
    def test_separate_sla_compiles_with_documentation_after_normalization(self):
        state,_=resolver(prior_state(mixed=True),SLA_Q,[change([set_base()]),approved()])
        sql=compile_structured_query(sla_query(),state['scopes'][0],SLA_SCHEMA,SLA_DEP)['sql']
        self.assertIn('> 8',sql);self.assertIn('CURRENT_TIMESTAMP',sql)
        self.assertIn('"closed_at" - "created_at"',sql)
    def test_review_rejections_are_not_automatically_overridden(self):
        bad=AnalysisStateReview(valid=False,errors=['Falta una restricción real no cubierta.'])
        with self.assertRaisesRegex(ValueError,'restricción real'):
            resolver(prior_state(),SLA_Q,[change([]),bad,change([]),bad])
    def test_normalizing_base_keeps_real_status_filter(self):
        previous=prior_state(mixed=True)
        previous['scopes'][0]['criteria']['status']={'statement':'Solo CLOSED.','origin':'user','evidence_quote':'solo cerrados'}
        question='Para esa misma selección de casos de soporte de Cobalto, cuenta los casos.'
        state,_=resolver(previous,question,[change([set_base(question)]),approved()])
        self.assertEqual(state['scopes'][0]['criteria']['status'],previous['scopes'][0]['criteria']['status'])
    def test_both_prompts_cover_historical_origin_and_ambiguity(self):
        from backend.app.services.analysis_state_service import STATE_SYSTEM_PROMPT, STATE_REVIEW_PROMPT
        for prompt in [STATE_SYSTEM_PROMPT,STATE_REVIEW_PROMPT]:
            self.assertIn('COMPOSICIÓN NORMALIZADA',prompt)
            self.assertIn('No conviertas una regla documental',prompt)
            self.assertIn('rechaza la simplificación',prompt)

if __name__=='__main__':unittest.main(verbosity=2)
