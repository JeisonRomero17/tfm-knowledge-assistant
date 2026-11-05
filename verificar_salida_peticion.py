"""Regresión acumulada: orden y límite de la petición actual frente a la selección.

Recorrido integrado con servicios simulados: OrchestratorService._prepare_sql_steps,
AnalysisStateService.resolve (intérprete y revisor del LLM simulados),
bind_analysis_criteria, build_sql_request_payload y compile_structured_query.
No se ejecuta ningún LLM, base de datos ni servicio externo.
"""
import copy
import json
from verificar_tamano_resultados import *
from verificar_aclaraciones import O, plan, load_code
from backend.app.services.analysis_state_service import (
    AnalysisStateService, AnalysisChange, AnalysisStateReview,
    build_documentary_context, bind_analysis_criteria, merge_analysis_change)
from backend.app.services.text_to_sql_service import build_sql_request_payload, build_sql_messages
from backend.app.services.structured_sql_service import compile_structured_query
from backend.app.models.sql_models import SQLStructuredQuery

# Caso reportado en la comprobación real; solo existe en esta prueba.
LISTING = 'Muéstrame las 3 facturas de Atlas con la fecha de emisión más reciente.'
FILTERED = 'Muéstrame las 3 facturas rechazadas de Atlas con la fecha de emisión más reciente.'
COUNT_FOLLOW_UP = '¿Y cuántas hay en total?'
CATALOG = {'atlas': {'sql': {'configured': True}}}
ATLAS_SCHEMA = {'domain': 'atlas', 'tables': [{'qualified_name': 'public.invoices', 'columns': [
    {'name': n, 'type': t} for n, t in [('invoice_id', 'integer'), ('issue_date', 'date'),
                                        ('status', 'text'), ('total_amount', 'numeric')]],
    'categorical_values': {'status': ['ISSUED', 'PAID', 'REJECTED']}}]}
NORMALIZE = load_code('orchestrator_service.py', {'normalize_user_fragment'})['normalize_user_fragment']


def op(key, statement, quote, kind='membership', action='set', origin='user'):
    return {'action': action, 'key': key, 'statement': statement, 'origin': origin,
            'evidence_quote': quote, 'kind': kind}


def decision(mode, operations, scopes=True):
    return AnalysisChange(mode=mode, message=None, execute_scope_ids=['invoices'], scopes=[{
        'scope_id': 'invoices', 'domain': 'atlas', 'entity': 'public.invoices',
        'changes': operations}] if scopes else [])


def population(quote='facturas de Atlas'):
    return op('population', 'Facturas de Atlas.', quote)


def listing_output():
    return [op('issue_date_order', 'Ordenar por fecha de emisión descendente.',
               'con la fecha de emisión más reciente', kind='output'),
            op('result_limit', 'Mostrar 3 facturas.', 'las 3 facturas', kind='output')]


def approve():
    return AnalysisStateReview(valid=True, errors=[])


def service(decisions, reviews=None):
    decisions = iter(decisions)
    reviews = iter(reviews or [])
    calls = []

    def parse(**kwargs):
        calls.append(copy.deepcopy(kwargs))
        if kwargs['text_format'] is AnalysisChange:
            return SimpleNamespace(output_parsed=next(decisions))
        return SimpleNamespace(output_parsed=next(reviews, approve()))
    client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
    return AnalysisStateService(client, 'mock'), calls


def turn_context(state=None, question=LISTING):
    if state is None:
        return {'turns': []}
    return {'turns': [{'question': question, 'status': 'success', 'evidence_sufficient': True,
                       'analysis_state': copy.deepcopy(state),
                       'executions': [{'step_id': 'sql', 'tool': 'sql_query',
                                       'domain': 'atlas', 'status': 'success'}]}]}


def prepare(question, decisions, ctx=None, reviews=None):
    """Recorrido real del orquestador hasta la consulta enlazada del paso SQL."""
    proposed = plan(steps=[{'step_id': 'sql', 'tool': 'sql_query', 'domain': 'atlas',
                            'user_fragment': question}])
    obj = O['OrchestratorService'].__new__(O['OrchestratorService'])
    obj.analysis_state_service, calls = service(decisions, reviews)
    with patch.dict(O, {'normalize_user_fragment': NORMALIZE,
                        'build_documentary_context': build_documentary_context,
                        'bind_analysis_criteria': bind_analysis_criteria}):
        state = obj._prepare_sql_steps(question, proposed, ctx or turn_context(), CATALOG)
    step = proposed.steps[0]
    return state, step, calls


def interpreter_calls(calls):
    return [c for c in calls if c['text_format'] is AnalysisChange]


def review_payloads(calls):
    return [json.loads(c['input'][-1]['content']) for c in calls
            if c['text_format'] is AnalysisStateReview]


def sql_payload(step):
    return build_sql_request_payload(step.query, 'atlas', None, None)


def criteria(state):
    return state['scopes'][0]['criteria']


def count_sql(scope):
    bindings = [{'key': key, 'conditions': []} for key in scope['criteria']]
    for binding in bindings:
        if binding['key'] == 'status':
            binding['conditions'] = [{'kind': 'column', 'column': 'status', 'duration': None,
                                      'operator': 'eq', 'values': ['REJECTED'], 'value_quote': 'rechazadas'}]
    query = SQLStructuredQuery(operation='count', columns=[], order_by=[], criteria=bindings)
    return compile_structured_query(query, scope, ATLAS_SCHEMA)['sql']


def first_listing():
    return prepare(LISTING, [decision('new', [population()] + listing_output())])


class RequestOutputTests(unittest.TestCase):
    # 1. Nueva consulta con orden descendente y límite.
    def test_new_ranked_listing_keeps_base_population_and_sends_output_to_sql(self):
        state, step, calls = first_listing()
        self.assertIsNone(step.preparation_error)
        self.assertEqual(set(criteria(state)), {'population'})
        self.assertEqual(set(state['request_output']['invoices']),
                         {'issue_date_order', 'result_limit'})
        # El revisor recibe la salida separada de la selección que audita.
        candidate = review_payloads(calls)[0]['candidate_analysis']
        self.assertEqual(set(candidate['scopes'][0]['criteria']), {'population'})
        self.assertEqual(set(candidate['request_output']['invoices']),
                         {'issue_date_order', 'result_limit'})
        # La generación SQL recibe orden y límite en la pregunta actual,
        # no como criterios del contrato.
        payload = sql_payload(step)
        self.assertEqual(payload['current_question'], LISTING)
        self.assertEqual(set(payload['analysis_scope']['criteria']), {'population'})
        self.assertNotIn('request_output', payload['analysis_scope'])
        sent = json.dumps(build_sql_messages(payload), ensure_ascii=False)
        self.assertIn('las 3 facturas', sent)
        self.assertIn('con la fecha de emisión más reciente', sent)
        self.assertNotIn('result_limit', sent)
        self.assertNotIn('issue_date_order', sent)

    # 2. Seguimiento que cuenta la misma población.
    def test_follow_up_count_does_not_inherit_listing_limit(self):
        first, _, _ = first_listing()
        state, step, calls = prepare(COUNT_FOLLOW_UP, [decision('follow_up', [])],
                                     turn_context(first))
        self.assertIsNone(step.preparation_error)
        self.assertEqual(state['request_mode'], 'follow_up')
        self.assertEqual(criteria(state), criteria(first))
        self.assertNotIn('request_output', state)
        # El intérprete ve la salida anterior solo como referencia, fuera de los criterios.
        sent = json.loads(interpreter_calls(calls)[0]['input'][1]['content'])
        self.assertEqual(set(sent['previous_request_output']['invoices']),
                         {'issue_date_order', 'result_limit'})
        self.assertEqual(set(sent['active_analysis']['scopes'][0]['criteria']), {'population'})
        payload = sql_payload(step)
        self.assertEqual(payload['current_question'], COUNT_FOLLOW_UP)
        self.assertEqual(set(payload['analysis_scope']['criteria']), {'population'})
        sql = count_sql(payload['analysis_scope'])
        self.assertEqual(sql, 'SELECT COUNT(*) AS count\nFROM public.invoices;')

    def test_turn_without_sql_drops_previous_output(self):
        first, _, _ = first_listing()
        proposed = plan(steps=[{'step_id': 'doc', 'tool': 'rag_search', 'domain': 'atlas',
                                'query': 'Política de facturación'}])
        obj = O['OrchestratorService'].__new__(O['OrchestratorService'])
        state = obj._prepare_sql_steps('¿Qué dice la política?', proposed, turn_context(first), CATALOG)
        self.assertNotIn('request_output', state)
        self.assertEqual(state['scopes'], first['scopes'])

    # 3. Filtro real más orden y límite.
    def test_real_filter_is_kept_while_order_and_limit_stay_output(self):
        first, step, _ = prepare(FILTERED, [decision('new', [
            population('de Atlas'), op('status', 'Estado REJECTED.', 'facturas rechazadas'),
        ] + listing_output())])
        self.assertIsNone(step.preparation_error)
        self.assertEqual(set(criteria(first)), {'population', 'status'})
        self.assertEqual(set(first['request_output']['invoices']),
                         {'issue_date_order', 'result_limit'})
        payload = sql_payload(step)
        self.assertEqual(set(payload['analysis_scope']['criteria']), {'population', 'status'})
        self.assertIn('con la fecha de emisión más reciente', payload['current_question'])
        # El conteo siguiente conserva el filtro y no hereda el límite.
        state, step, _ = prepare(COUNT_FOLLOW_UP, [decision('follow_up', [])],
                                 turn_context(first, FILTERED))
        self.assertEqual(criteria(state), criteria(first))
        self.assertNotIn('request_output', state)
        sql = count_sql(sql_payload(step)['analysis_scope'])
        self.assertIn('"status" = \'REJECTED\'', sql)
        self.assertNotIn('LIMIT', sql)

    # Distinción: un subconjunto ordenado definido expresamente sí es selección.
    def test_reference_to_shown_records_promotes_ranked_subset_to_membership(self):
        first, _, _ = first_listing()
        question = 'De esas, ¿cuántas están pagadas?'
        subset = op('ranked_subset', 'Las 3 facturas de Atlas con la fecha de emisión más reciente.', 'De esas')
        paid = op('status', 'Estado PAID.', 'están pagadas')
        state, step, calls = prepare(question, [decision('follow_up', [subset, paid])], turn_context(first))
        self.assertIsNone(step.preparation_error)
        self.assertEqual(set(criteria(state)), {'population', 'ranked_subset', 'status'})
        self.assertIn('ranked_subset', sql_payload(step)['analysis_scope']['criteria'])
        self.assertEqual(set(review_payloads(calls)[0]['previous_request_output']['invoices']),
                         {'issue_date_order', 'result_limit'})
        # Sin una salida anterior que lo respalde, la cantidad no tiene cita válida.
        previous = copy.deepcopy(first)
        previous.pop('request_output')
        _, step, _ = prepare(question, [decision('follow_up', [subset, paid])] * 2,
                             turn_context(previous))
        self.assertIn('valores numéricos', step.preparation_error)

    def test_expressly_defined_working_subset_is_membership(self):
        question = ('Toma las 3 facturas de Atlas con la fecha de emisión más reciente '
                    'como selección para las siguientes consultas.')
        subset = op('ranked_subset', 'Las 3 facturas de Atlas con la fecha de emisión más reciente.',
                    'Toma las 3 facturas de Atlas con la fecha de emisión más reciente')
        state, step, _ = prepare(question, [decision('new', [population(), subset])])
        self.assertIsNone(step.preparation_error)
        self.assertEqual(set(criteria(state)), {'population', 'ranked_subset'})
        self.assertNotIn('request_output', state)

    def test_output_contract_is_validated(self):
        cases = {
            'inventa límite': [population(), op('result_limit', 'Mostrar 5 facturas.', 'las 3 facturas', kind='output')],
            'retira salida': [population(), op('result_limit', None, 'las 3 facturas', kind='output', action='remove')],
            'cita inexistente': [population(), op('issue_date_order', 'Orden.', 'más antiguas', kind='output')],
        }
        for name, operations in cases.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    merge_analysis_change(None, decision('new', operations), LISTING, CATALOG)
        # Una salida no puede sustituir un criterio vigente.
        first, _, _ = first_listing()
        overwrite = decision('follow_up', [op('population', 'Ordenar por fecha.', 'facturas de Atlas', kind='output')])
        with self.assertRaises(ValueError):
            merge_analysis_change(first, overwrite, LISTING, CATALOG)
        # Las claves reservadas siguen rechazadas como criterio de pertenencia.
        with self.assertRaises(ValueError):
            merge_analysis_change(None, decision('new', [population(), op('limit', 'Mostrar 3 facturas.', 'las 3 facturas')]),
                                  LISTING, CATALOG)
        # Una salida para un ámbito que no se ejecuta no se acepta.
        idle = decision('new', [population()] + listing_output())
        idle.execute_scope_ids = []
        with self.assertRaises(ValueError):
            merge_analysis_change(None, idle, LISTING, CATALOG)

    def test_bound_query_must_contain_declared_output(self):
        state, _, _ = first_listing()
        trimmed = plan(steps=[{'step_id': 'sql', 'tool': 'sql_query', 'domain': 'atlas',
                               'analysis_scope_id': 'invoices', 'query': 'Facturas de Atlas.'}])
        with self.assertRaises(ValueError):
            bind_analysis_criteria(trimmed, state)

    # 4. Reparación de una decisión inválida.
    def test_rejected_new_decision_is_repaired_without_changing_mode(self):
        stored_as_filters = decision('new', [
            population(),
            op('issue_date_order', 'Facturas ordenadas por fecha de emisión descendente.',
               'con la fecha de emisión más reciente'),
            op('result_limit', 'Las 3 facturas más recientes.', 'las 3 facturas')])
        rejection = AnalysisStateReview(valid=False, errors=[
            'scope_id=invoices; population no incorpora la fecha ni la cantidad solicitadas.'])
        repaired = decision('new', [population()] + listing_output())
        state, step, calls = prepare(LISTING, [stored_as_filters, repaired], reviews=[rejection])
        self.assertIsNone(step.preparation_error)
        self.assertEqual(state['request_mode'], 'new')
        self.assertEqual(set(criteria(state)), {'population'})
        repair = interpreter_calls(calls)[1]['input'][-1]['content']
        self.assertIn('Mantén mode=new', repair)
        self.assertIn('kind=output', repair)
        self.assertNotIn('changes=[] o scopes=[] en un seguimiento', repair)

    def test_logged_real_run_is_repaired_with_output_kind(self):
        # Decisión y rechazo copiados del log de la comprobación real B.
        sid = 'atlas.invoices.recent_issue_date'
        logged = AnalysisChange.model_validate({'mode': 'new', 'message': None, 'execute_scope_ids': [sid],
            'scopes': [{'scope_id': sid, 'domain': 'atlas', 'entity': 'public.invoices', 'changes': [
                {'action': 'set', 'key': 'population', 'statement': 'Facturas electrónicas procesadas por Atlas.',
                 'origin': 'user', 'evidence_quote': 'las 3 facturas de Atlas'},
                {'action': 'set', 'key': 'issue_date_order', 'statement': 'Ordenadas por fecha de emisión más reciente.',
                 'origin': 'user', 'evidence_quote': 'con la fecha de emisión más reciente'},
                {'action': 'set', 'key': 'result_limit', 'statement': 'Limitar el resultado a 3 facturas.',
                 'origin': 'user', 'evidence_quote': 'las 3 facturas'}]}]})
        rejection = AnalysisStateReview(valid=False, errors=[
            "scope_id=atlas.invoices.recent_issue_date; key=population; criterio='Facturas electrónicas "
            "procesadas por Atlas.'; la selección no acredita el filtro de 'las 3 facturas de Atlas con la "
            "fecha de emisión más reciente' porque la población solo describe la entidad base y no restringe "
            "por fecha ni cantidad; esos criterios están separados en issue_date_order y result_limit, que no "
            "son filtros de pertenencia."], population_composition='base_only')
        repaired = logged.model_copy(deep=True)
        for operation in repaired.scopes[0].changes[1:]:
            operation.kind = 'output'
        state, step, calls = prepare(LISTING, [logged, repaired], reviews=[rejection])
        self.assertIsNone(step.preparation_error)
        self.assertEqual(set(state['scopes'][0]['criteria']), {'population'})
        self.assertEqual(set(state['request_output'][sid]), {'issue_date_order', 'result_limit'})
        repair = interpreter_calls(calls)[1]['input'][-1]['content']
        self.assertIn('Mantén mode=new', repair)
        self.assertNotIn('changes=[] o scopes=[] en un seguimiento', repair)
        self.assertEqual(sql_payload(step)['current_question'], LISTING)

    def test_mode_change_without_active_analysis_is_still_rejected(self):
        bad = decision('new', [population(), op('limit', 'Mostrar 3 facturas.', 'las 3 facturas')])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            _, step, _ = prepare(LISTING, [bad, decision('follow_up', [], scopes=False)])
        self.assertIn('cambió el tipo de solicitud', step.preparation_error)
        # La decisión rechazada queda registrada para diagnosticar el modo propuesto.
        self.assertIn('Corrección rechazada por cambio de modo (new -> follow_up)', output.getvalue())

    def test_follow_up_to_new_correction_is_still_allowed_without_active_analysis(self):
        wrong = decision('follow_up', [population()])
        _, step, calls = prepare(LISTING, [wrong, decision('new', [population()] + listing_output())])
        self.assertIsNone(step.preparation_error)
        self.assertIn('corrígelo a mode=new', interpreter_calls(calls)[1]['input'][-1]['content'])

    def test_follow_up_repair_keeps_follow_up_and_listing_guidance(self):
        first, _, _ = first_listing()
        bad = decision('follow_up', [op('limit', 'Mostrar 3 facturas.', 'cuántas')])
        state, step, calls = prepare(COUNT_FOLLOW_UP, [bad, decision('follow_up', [])], turn_context(first))
        self.assertIsNone(step.preparation_error)
        self.assertEqual(state['request_mode'], 'follow_up')
        repair = interpreter_calls(calls)[1]['input'][-1]['content']
        self.assertIn('Mantén mode=follow_up', repair)
        self.assertIn('changes=[] o scopes=[] en un seguimiento', repair)


if __name__ == '__main__':
    unittest.main(verbosity=2)
