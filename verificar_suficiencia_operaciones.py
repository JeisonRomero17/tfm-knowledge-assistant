"""Regresión acumulada: suficiencia por operación, valores afirmados y continuidad.

evidence_sufficient significa que la evidencia permite responder íntegramente
cada operación solicitada. El backend solo lo reduce, por causas verificadas,
y relaciona cada operación con las evidencias que necesita. Cada cifra, fecha
o identificador de la respuesta declara su procedencia (value_claims). Esa
comprobación es limitada: acredita el campo, el cálculo o el parámetro
declarados, no que la frase atribuya el valor a la entidad correcta.

Simulado: cursor de PostgreSQL, lectura de Monday, conexión de guardado y
respuestas del LLM. Real: execute_read_only_sql, result_size, SynthesisService,
orquestador, planner y guardado del turno.
"""
from verificar_sintesis_truncado import *
from backend.app.models.api_models import QueryResponse
from backend.app.models.synthesis_models import OperationAssessment, ValueClaim
from backend.app.services import conversation_context_service as context_module
from backend.app.services.planner_service import build_recent_successful_focus, prepare_planner_context
from backend.app.services.synthesis_service import SynthesisEvidenceError


def op(quote, ids, full, resolved=True):
    return OperationAssessment(request_quote=quote, evidence_ids=list(ids),
                               requires_full_tool_result=full, resolved=resolved)


def ev(text, evidence_id, field, row=None):
    return ValueClaim(text=text, source='evidence_value',
                      reference={'evidence_id': evidence_id, 'field': field, 'row': row})


def derived(text, operation, *operands):
    return ValueClaim(text=text, source='derivation', derivation={
        'operation': operation,
        'operands': [{'evidence_id': e, 'field': f, 'row': r} for e, f, r in operands]})


def asked(text):
    return ValueClaim(text=text, source='question_parameter')


def gen(answer, used, operations=(), sufficient=True, claims=()):
    return SynthesisGeneration(answer=answer, used_evidence_ids=list(used),
                               evidence_sufficient=sufficient, operations=list(operations),
                               value_claims=list(claims))


def synth(*generations, reviews=()):
    """Síntesis simulada; el revisor de recuperación recibe reviews en orden
    (sin afirmaciones si no se indican)."""
    from backend.app.models.synthesis_models import RetrievalAssertionReview
    pending, pending_reviews = list(generations), list(reviews)

    def parse(**kwargs):
        if kwargs['text_format'] is RetrievalAssertionReview:
            review = pending_reviews.pop(0) if pending_reviews else RetrievalAssertionReview(assertions=[])
            if isinstance(review, Exception):
                raise review
            return SimpleNamespace(output_parsed=review)
        return SimpleNamespace(output_parsed=pending.pop(0))
    service = SynthesisService.__new__(SynthesisService)
    service.client = Mock(responses=Mock(parse=Mock(side_effect=parse)))
    return service


def generation_calls(service):
    """Llamadas de síntesis, sin las del revisor de recuperación."""
    return [call.kwargs for call in service.client.responses.parse.call_args_list
            if call.kwargs['text_format'] is SynthesisGeneration]


def run(question, steps, *generations):
    service = synth(*generations)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        result = service.synthesize(question=question, step_results=steps)
    return result, service, output.getvalue()


def rejects(test, question, steps, generation):
    """La misma generación tras la corrección: debe rechazarse."""
    service = synth(generation, generation)
    with contextlib.redirect_stdout(io.StringIO()), test.assertRaises(SynthesisEvidenceError):
        service.synthesize(question=question, step_results=steps)
    return generation_calls(service)[1]['input']


def issues(question, steps, generation):
    _, index = SynthesisService.__new__(SynthesisService)._build_evidence(steps)
    with contextlib.redirect_stdout(io.StringIO()):
        return SynthesisService._generation_issues(question, generation, index, steps)['value_claim_issues']


def truncated_listing():
    return run_sql([(i,) for i in range(1, 102)], max_rows=100)


def complete_listing(n=3):
    return run_sql([(i,) for i in range(1, n + 1)], max_rows=100)


def count_result(value):
    return run_sql([(value,)], max_rows=100, columns=('count',))


LIST_ALL = 'Lista todos los registros.'
COMPOUND = 'Lista todos los registros y dime cuántos hay en total.'


class SimpleOperationTests(unittest.TestCase):
    def test_full_listing_over_truncated_result_is_not_sufficient(self):
        steps = {'list': step('list', 'sql_query', truncated_listing())}
        result, _, log = run(LIST_ALL, steps, gen(
            'Se recuperaron 100 filas.', ['list_sql'], [op(LIST_ALL, ['list_sql'], True)],
            claims=[ev('100', 'list_sql', 'result_summary.returned_count')]))
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.insufficiency_causes, ['retrieval_limit'])
        self.assertIn('[SYNTHESIS SUFFICIENCY]', log)

    def test_indeterminate_completeness_is_its_own_cause(self):
        steps = {'board': step('board', 'monday_search', {'items': monday_items(3)})}
        result, _, _ = run('Lista todas las tareas.', steps, gen('Tareas recuperadas.', ['board_monday_1'],
                           [op('Lista todas las tareas.', ['board_monday_1'], True)]))
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.insufficiency_causes, ['completeness_unconfirmed'])

    def test_existence_over_truncated_result_stays_sufficient(self):
        question = '¿Existe algún registro?'
        steps = {'list': step('list', 'sql_query', truncated_listing())}
        result, _, _ = run(question, steps, gen('Sí, existen registros.', ['list_sql'],
                                                [op(question, ['list_sql'], False)]))
        self.assertTrue(result.evidence_sufficient)
        self.assertEqual(result.insufficiency_causes, [])

    def test_sql_count_resolves_population_total_without_base_rows(self):
        question = '¿Cuántos registros hay?'
        steps = {'count': step('count', 'sql_query', count_result(101))}
        result, _, _ = run(question, steps, gen('Hay 101 registros.', ['count_sql'],
                                                [op(question, ['count_sql'], False)],
                                                claims=[ev('101', 'count_sql', 'count')]))
        self.assertTrue(result.evidence_sufficient)

    def test_requested_limit_is_a_complete_sql_result(self):
        # El SQL con LIMIT es un resultado completo, aunque no sea la población.
        question = 'Muéstrame los registros más recientes.'
        steps = {'top': step('top', 'sql_query', complete_listing(3))}
        result, _, _ = run(question, steps, gen(
            'Los más recientes son 1, 2 y 3.', ['top_sql'], [op(question, ['top_sql'], True)],
            claims=[ev(str(i), 'top_sql', 'record_id') for i in (1, 2, 3)]))
        self.assertTrue(result.evidence_sufficient)

    def test_extreme_by_order_and_limit_or_by_truncated_rows(self):
        question = '¿Cuál es el registro más reciente?'
        by_limit = {'top': step('top', 'sql_query', complete_listing(1))}
        result, _, _ = run(question, by_limit, gen('El registro 1.', ['top_sql'],
                                                   [op(question, ['top_sql'], False)],
                                                   claims=[ev('1', 'top_sql', 'record_id')]))
        self.assertTrue(result.evidence_sufficient)
        # Deducir el extremo a partir de filas truncadas exige el resultado completo.
        from_rows = {'list': step('list', 'sql_query', truncated_listing())}
        result, _, _ = run(question, from_rows, gen('El registro 100.', ['list_sql'],
                                                    [op(question, ['list_sql'], True)],
                                                    claims=[ev('100', 'list_sql', 'record_id')]))
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.insufficiency_causes, ['retrieval_limit'])

    def test_complete_empty_result_is_sufficient(self):
        question = '¿Qué registros cumplen la condición?'
        steps = {'empty': step('empty', 'sql_query', run_sql([], max_rows=100))}
        result, _, _ = run(question, steps, gen('No hay registros que la cumplan.', ['empty_sql'],
                                                [op(question, ['empty_sql'], True)]))
        self.assertTrue(result.evidence_sufficient)

    def test_backend_never_raises_model_judgment(self):
        question = '¿Cuántos registros hay?'
        steps = {'count': step('count', 'sql_query', count_result(4))}
        result, _, _ = run(question, steps, gen('Hay 4 registros.', ['count_sql'],
                                                [op(question, ['count_sql'], False)], sufficient=False,
                                                claims=[ev('4', 'count_sql', 'count')]))
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.insufficiency_causes, ['model_judgment'])

    def test_unresolved_operation_and_unanswerable_part(self):
        question = '¿Cuántos registros hay?'
        claims = [ev('4', 'count_sql', 'count')]
        steps = {'count': step('count', 'sql_query', count_result(4))}
        result, _, _ = run(question, steps, gen('Hay 4 registros.', ['count_sql'],
                                                [op(question, ['count_sql'], False, resolved=False)],
                                                claims=claims))
        self.assertEqual(result.insufficiency_causes, ['unresolved_operation'])
        steps['gap'] = step('gap', 'sql_query', {'status': 'not_answerable', 'rows': []})
        result, _, _ = run(question, steps, gen('Hay 4 registros.', ['count_sql'],
                                                [op(question, ['count_sql'], False)], claims=claims))
        self.assertFalse(result.evidence_sufficient)
        self.assertIn('unanswerable_part', result.insufficiency_causes)


class CompoundOperationTests(unittest.TestCase):
    def steps(self):
        return {'list': step('list', 'sql_query', truncated_listing()),
                'count': step('count', 'sql_query', count_result(101))}

    def test_only_the_operation_needing_the_full_listing_is_affected(self):
        operations = [op('Lista todos los registros', ['list_sql'], True),
                      op('dime cuántos hay en total', ['count_sql'], False)]
        result, _, _ = run(COMPOUND, self.steps(), gen(
            'Hay 101 registros; se recuperaron 100.', ['list_sql', 'count_sql'], operations,
            claims=[ev('101', 'count_sql', 'count'), ev('100', 'list_sql', 'result_summary.returned_count')]))
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.insufficiency_causes, ['retrieval_limit'])

    def test_compound_with_subset_operation_stays_sufficient(self):
        question = 'Dame algunos ejemplos de registros y dime cuántos hay en total.'
        operations = [op('Dame algunos ejemplos de registros', ['list_sql'], False),
                      op('dime cuántos hay en total', ['count_sql'], False)]
        result, _, _ = run(question, self.steps(), gen(
            'Ejemplos: 1 y 2. Hay 101 registros.', ['list_sql', 'count_sql'], operations,
            claims=[ev('1', 'list_sql', 'record_id'), ev('2', 'list_sql', 'record_id'),
                    ev('101', 'count_sql', 'count')]))
        self.assertTrue(result.evidence_sufficient)

    def test_omitting_evidence_cannot_hide_an_unanswered_part(self):
        # El modelo omite el listado truncado en operaciones y citas.
        partial = gen('Hay 101 registros.', ['count_sql'], [op('dime cuántos hay en total', ['count_sql'], False)],
                      claims=[ev('101', 'count_sql', 'count')])
        result, service, _ = run(COMPOUND, self.steps(), partial, partial)
        self.assertEqual(len(generation_calls(service)), 2)
        self.assertIn('"uncovered_steps": ["list"]', generation_calls(service)[1]['input'])
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.insufficiency_causes, ['unlinked_result'])

    def test_coverage_uses_operations_not_only_citations(self):
        operations = [op('Lista todos los registros', ['list_sql'], True),
                      op('dime cuántos hay en total', ['count_sql'], False)]
        # used_evidence_ids omite el listado, pero la operación lo vincula.
        result, service, _ = run(COMPOUND, self.steps(), gen('Hay 101 registros.', ['count_sql'], operations,
                                                             claims=[ev('101', 'count_sql', 'count')]))
        self.assertEqual(len(generation_calls(service)), 1)
        self.assertEqual(result.insufficiency_causes, ['retrieval_limit'])

    def test_undeclared_operations_fall_back_to_conservative_assessment(self):
        result, _, _ = run(COMPOUND, self.steps(), gen('Hay 101 registros.', ['count_sql'],
                                                       claims=[ev('101', 'count_sql', 'count')]))
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.insufficiency_causes, ['retrieval_limit'])
        complete = {'count': step('count', 'sql_query', count_result(4))}
        result, _, _ = run('¿Cuántos hay?', complete, gen('Hay 4.', ['count_sql'],
                                                         claims=[ev('4', 'count_sql', 'count')]))
        self.assertTrue(result.evidence_sufficient)


class AttributionTests(unittest.TestCase):
    """Un número presente en la evidencia no se acredita por coincidencia."""

    def steps(self):
        return {'count': step('count', 'sql_query', count_result(4)),
                'list': step('list', 'sql_query', complete_listing(9))}

    def test_value_without_declared_origin_is_rejected_even_if_present(self):
        found = issues('¿Cuántos hay?', self.steps(), gen('Hay 9 registros.', ['count_sql', 'list_sql']))
        self.assertEqual(found, ['9: valor de answer sin procedencia declarada'])

    def test_value_bound_to_another_metric_is_rejected(self):
        # 9 existe como identificador del listado, pero no es el conteo.
        found = issues('¿Cuántos hay?', self.steps(),
                       gen('Hay 9 registros.', ['count_sql'], claims=[ev('9', 'count_sql', 'count')]))
        self.assertEqual(found, ['9: no coincide con count_sql.count'])

    def test_value_from_uncited_evidence_is_rejected(self):
        found = issues('¿Cuántos hay?', self.steps(),
                       gen('Hay 9 registros.', ['count_sql'], claims=[ev('9', 'list_sql', 'record_id')]))
        self.assertEqual(found, ['9: list_sql no está citada'])

    def test_generated_sql_and_explanations_are_not_evidence_fields(self):
        steps = {'list': step('list', 'sql_query', truncated_listing())}
        for field in ('generated_sql', 'explanation'):
            with self.subTest(field=field):
                found = issues(LIST_ALL, steps, gen('Hay 100.', ['list_sql'], claims=[ev('100', 'list_sql', field)]))
                self.assertEqual(found, [f'100: columna inexistente: {field}'])

    def test_documented_limit_semantic_attribution_is_model_dependent(self):
        # Límite: el backend verifica el campo declarado, no la frase. Un
        # identificador declarado como tal se acepta aunque se redacte como conteo.
        found = issues('¿Cuántos hay?', self.steps(),
                       gen('Hay 9 registros.', ['list_sql'], claims=[ev('9', 'list_sql', 'record_id')]))
        self.assertEqual(found, [])


class RequestedQuantityTests(unittest.TestCase):
    QUESTION = 'Muéstrame 3 registros.'

    def steps(self):
        return {'top': step('top', 'sql_query', complete_listing(2))}

    def test_quantity_in_question_does_not_support_retrieved_count(self):
        undeclared = issues(self.QUESTION, self.steps(), gen('Se recuperaron 3 registros.', ['top_sql']))
        self.assertEqual(undeclared, ['3: valor de answer sin procedencia declarada'])
        bound = issues(self.QUESTION, self.steps(), gen('Se recuperaron 3 registros.', ['top_sql'], claims=[
            ev('3', 'top_sql', 'result_summary.returned_count')]))
        self.assertEqual(bound, ['3: no coincide con top_sql.result_summary.returned_count'])

    def test_question_parameter_must_be_in_question(self):
        found = issues(self.QUESTION, self.steps(), gen('Pediste 5 registros.', ['top_sql'], claims=[asked('5')]))
        self.assertEqual(found, ['5: no es un parámetro de la pregunta'])

    def test_documented_limit_restating_the_request(self):
        # Límite: question_parameter solo acredita que el valor está en la
        # pregunta. El prompt prohíbe usarlo como cantidad recuperada.
        found = issues(self.QUESTION, self.steps(), gen(
            'Pediste 3 registros; se recuperaron 2.', ['top_sql'],
            claims=[asked('3'), ev('2', 'top_sql', 'result_summary.returned_count')]))
        self.assertEqual(found, [])


class DerivedValueTests(unittest.TestCase):
    def amounts(self, truncated=False):
        rows = [(1, 10), (2, 20.5), (3, 30)]
        if truncated:
            return run_sql(rows, max_rows=2, columns=('record_id', 'amount'))
        return run_sql(rows, max_rows=100, columns=('record_id', 'amount'))

    def test_sum_over_complete_column_is_verified(self):
        steps = {'a': step('a', 'sql_query', self.amounts())}
        self.assertEqual(issues('¿Cuánto suman?', steps, gen('Suman 60,5.', ['a_sql'], claims=[
            derived('60,5', 'sum', ('a_sql', 'amount', None))])), [])
        # 61 es un redondeo válido de 60,5 a unidades; 62 no lo es.
        self.assertEqual(issues('¿Cuánto suman?', steps, gen('Suman 61.', ['a_sql'], claims=[
            derived('61', 'sum', ('a_sql', 'amount', None))])), [])
        self.assertEqual(issues('¿Cuánto suman?', steps, gen('Suman 62.', ['a_sql'], claims=[
            derived('62', 'sum', ('a_sql', 'amount', None))])), ['62: el cálculo da 60.5'])

    def test_sum_over_truncated_result_must_be_delegated(self):
        steps = {'a': step('a', 'sql_query', self.amounts(truncated=True))}
        found = issues('¿Cuánto suman?', steps, gen('Suman 30,5.', ['a_sql'], claims=[
            derived('30,5', 'sum', ('a_sql', 'amount', None))]))
        self.assertEqual(found, ['30,5: el cálculo usa un resultado incompleto o no confirmado; '
                                 'debe calcularlo la herramienta'])

    def test_percentage_and_difference_with_displayed_rounding(self):
        steps = {'part': step('part', 'sql_query', count_result(2)),
                 'whole': step('whole', 'sql_query', count_result(8))}
        used = ['part_sql', 'whole_sql']
        pct = ('part_sql', 'count', None), ('whole_sql', 'count', None)
        self.assertEqual(issues('¿Qué porcentaje?', steps, gen('El 25 %.', used, claims=[
            derived('25', 'percentage', *pct)])), [])
        self.assertEqual(issues('¿Qué porcentaje?', steps, gen('El 25,0 %.', used, claims=[
            derived('25,0', 'percentage', *pct)])), [])
        self.assertEqual(issues('¿Qué porcentaje?', steps, gen('El 30 %.', used, claims=[
            derived('30', 'percentage', *pct)])), ['30: el cálculo da 25'])
        self.assertEqual(issues('¿Diferencia?', steps, gen('Difieren en 6.', used, claims=[
            derived('6', 'difference', ('whole_sql', 'count', None), ('part_sql', 'count', None))])), [])
        self.assertEqual(issues('¿Diferencia?', steps, gen('Difieren en 6.', used, claims=[
            derived('6', 'difference', ('part_sql', 'count', None), ('whole_sql', 'count', None))])),
            ['6: el cálculo da -6'])

    def test_difference_needs_single_values(self):
        steps = {'a': step('a', 'sql_query', self.amounts())}
        found = issues('¿Diferencia?', steps, gen('Difieren en 10.', ['a_sql'], claims=[
            derived('10', 'difference', ('a_sql', 'amount', None), ('a_sql', 'amount', 0))]))
        self.assertEqual(found, ['10: difference requiere dos valores únicos'])
        found = issues('¿Diferencia?', steps, gen('Difieren en 20.', ['a_sql'], claims=[
            derived('20', 'difference', ('a_sql', 'amount', 2), ('a_sql', 'amount', 0))]))
        self.assertEqual(found, [])


class ValueTypeTests(unittest.TestCase):
    def steps(self):
        rows = [('2026-09-30', 'INV-1030', -5, 1234.56)]
        return {'r': step('r', 'sql_query', run_sql(
            rows, max_rows=100, columns=('issue_date', 'invoice_number', 'amount', 'total')))}

    def check(self, answer, *claims):
        return issues('Detalle del registro.', self.steps(), gen(answer, ['r_sql'], claims=list(claims)))

    def test_tokenizer_keeps_types_apart(self):
        kinds = [kind for kind, _, _ in SynthesisService._value_tokens(
            'El 2026-09-30, a las 10:30, INV-1030 tenía -5 y 1.234,56; el 30/09/2026.')]
        self.assertEqual(kinds, ['date', 'time', 'identifier', 'number', 'number', 'date'])

    def test_dates(self):
        self.assertEqual(self.check('Emitida el 2026-09-30.', ev('2026-09-30', 'r_sql', 'issue_date')), [])
        self.assertEqual(self.check('Emitida el 30/09/2026.', ev('30/09/2026', 'r_sql', 'issue_date')), [])
        self.assertEqual(self.check('Hay 30.', ev('30', 'r_sql', 'issue_date')),
                         ['30: no coincide con r_sql.issue_date'])

    def test_identifiers(self):
        self.assertEqual(self.check('Factura INV-1030.', ev('INV-1030', 'r_sql', 'invoice_number')), [])
        self.assertEqual(self.check('Importe 1030.', ev('1030', 'r_sql', 'invoice_number')),
                         ['1030: no coincide con r_sql.invoice_number'])

    def test_sign_and_decimals(self):
        self.assertEqual(self.check('Saldo -5.', ev('-5', 'r_sql', 'amount')), [])
        self.assertEqual(self.check('Saldo 5.', ev('5', 'r_sql', 'amount')),
                         ['5: no coincide con r_sql.amount'])
        self.assertEqual(self.check('Total 1.234,56.', ev('1.234,56', 'r_sql', 'total')), [])
        self.assertEqual(self.check('Total 1234,5.', ev('1234,5', 'r_sql', 'total')),
                         ['1234,5: no coincide con r_sql.total'])

    def test_claim_must_contain_a_single_value(self):
        self.assertEqual(self.check('Saldo -5.', ev('-5 y 6', 'r_sql', 'amount')),
                         ['-5 y 6: text debe contener un único valor',
                          '-5: valor de answer sin procedencia declarada'])


class ClaimSupportFlowTests(unittest.TestCase):
    def test_invalid_claim_is_rejected_after_one_correction(self):
        steps = {'list': step('list', 'sql_query', truncated_listing())}
        correction = rejects(self, LIST_ALL, steps, gen(
            'Hay 101 registros.', ['list_sql'], [op(LIST_ALL, ['list_sql'], True)],
            claims=[ev('101', 'list_sql', 'result_summary.returned_count')]))
        self.assertIn('101: no coincide con list_sql.result_summary.returned_count', correction)

    def test_correction_can_fix_the_claim(self):
        steps = {'list': step('list', 'sql_query', truncated_listing())}
        invented = gen('Hay 101 registros.', ['list_sql'], [op(LIST_ALL, ['list_sql'], True)])
        fixed = gen('Se recuperaron 100 registros; hay más y el total no se conoce.', ['list_sql'],
                    [op(LIST_ALL, ['list_sql'], True)],
                    claims=[ev('100', 'list_sql', 'result_summary.returned_count')])
        result, _, _ = run(LIST_ALL, steps, invented, fixed)
        self.assertFalse(result.evidence_sufficient)

    def test_list_markers_are_not_claims(self):
        question = 'Muéstrame registros.'
        steps = {'top': step('top', 'sql_query', complete_listing(2))}
        answer = '1. Registro A\n2. Registro B'
        result, service, _ = run(question, steps, gen(answer, ['top_sql'], [op(question, ['top_sql'], True)]))
        service.client.responses.parse.assert_called_once()
        self.assertTrue(result.evidence_sufficient)

    def test_operation_quote_and_ids_are_validated(self):
        steps = {'count': step('count', 'sql_query', count_result(4))}
        for bad in (op('pregunta inexistente', ['count_sql'], False), op('¿Cuántos hay?', ['otro'], False)):
            with self.subTest(bad=bad.request_quote):
                rejects(self, '¿Cuántos hay?', steps, gen('Hay 4.', ['count_sql'], [bad],
                                                          claims=[ev('4', 'count_sql', 'count')]))

    def test_existing_reference_validation_is_kept(self):
        steps = {'count': step('count', 'sql_query', count_result(4))}
        rejects(self, '¿Cuántos hay?', steps, gen('Hay 4.', [], [op('¿Cuántos hay?', ['count_sql'], False)],
                                                  claims=[ev('4', 'count_sql', 'count')]))


def sql_turn(context_reliable=None, evidence_sufficient=False, truncated=True, status='success'):
    turn = {'question': 'Lista todos los registros.', 'status': status,
            'evidence_sufficient': evidence_sufficient,
            'plan': {'steps': [{'step_id': 's1', 'tool': 'sql_query', 'domain': 'demo',
                                'analysis_scope_id': 'scope'}]},
            'analysis_state': {'execute_scope_ids': ['scope'], 'scopes': [{
                'scope_id': 'scope', 'domain': 'demo', 'entity': 'ops.records', 'criteria': {
                    'population': {'statement': 'Registros.', 'origin': 'user', 'evidence_quote': 'registros'}}}]},
            'executions': [{'step_id': 's1', 'tool': 'sql_query', 'domain': 'demo', 'status': 'success',
                            'truncated': truncated, 'row_count': 100}]}
    if context_reliable is not None:
        turn['context_reliable'] = context_reliable
    return turn


class ContinuityTests(unittest.TestCase):
    def test_truncated_but_reliable_turn_remains_the_antecedent(self):
        focus = build_recent_successful_focus([sql_turn(context_reliable=True)])
        self.assertIsNotNone(focus)
        population = focus['result_populations'][0]
        self.assertEqual(set(population['criteria']), {'population'})
        self.assertFalse(population['retrieved_rows_complete'])
        context = prepare_planner_context({'turns': [sql_turn(context_reliable=True)]})
        self.assertIn('active_analysis', context)

    def test_failed_turn_is_not_an_antecedent_even_if_marked_sufficient(self):
        for turn in (sql_turn(context_reliable=False, evidence_sufficient=True),
                     sql_turn(context_reliable=True, status='failed')):
            with self.subTest(turn=turn['status']):
                self.assertIsNone(build_recent_successful_focus([turn]))
                self.assertNotIn('active_analysis', prepare_planner_context({'turns': [turn]}))

    def test_legacy_turn_without_flag_keeps_previous_rule(self):
        self.assertIsNotNone(build_recent_successful_focus([sql_turn(evidence_sufficient=True)]))
        self.assertIsNone(build_recent_successful_focus([sql_turn(evidence_sufficient=False)]))

    def test_complete_rows_are_marked_complete(self):
        focus = build_recent_successful_focus([sql_turn(context_reliable=True, truncated=False)])
        self.assertTrue(focus['result_populations'][0]['retrieved_rows_complete'])

    def test_planner_rule_is_general(self):
        from backend.app.services.planner_service import PLANNER_SYSTEM_PROMPT
        self.assertIn('Si\nretrieved_rows_complete es false', PLANNER_SYSTEM_PROMPT)


class OrchestratorSufficiencyTests(unittest.TestCase):
    def orchestrate(self, sql_service, generation):
        orchestrator = OrchestratorService.__new__(OrchestratorService)
        orchestrator.sql_service = sql_service
        orchestrator.synthesis_service = synth(generation)
        plan = QueryPlan(reasoning='prueba', status='ready', steps=[
            PlanStep(step_id='step_1', tool='sql_query', domain='demo', query=LIST_ALL)])
        with contextlib.redirect_stdout(io.StringIO()):
            return orchestrator._execute_validated_plan(
                question=LIST_ALL, plan=plan, catalog={'demo': {}}, validation={'valid': True},
                monday_contexts={}, start_time=time.perf_counter())

    def sql(self, rows):
        service = SQLService.__new__(SQLService)
        service.text_to_sql = Mock(generate=Mock(return_value=SimpleNamespace(
            answerable=True, sql=LISTING_SQL, structured_query=None,
            tables_used=['ops.records'], explanation='Listado.')))
        service._execute_checked = lambda **kwargs: run_sql(rows, max_rows=100)
        return service

    def test_truncated_full_listing_keeps_continuity_without_public_fields(self):
        result = self.orchestrate(self.sql([(i,) for i in range(1, 102)]), gen(
            'Se recuperaron 100 registros.', ['step_1_sql'], [op(LIST_ALL, ['step_1_sql'], True)],
            claims=[ev('100', 'step_1_sql', 'result_summary.returned_count')]))
        self.assertEqual(result['status'], 'success')
        self.assertFalse(result['evidence_sufficient'])
        self.assertEqual(result['insufficiency_causes'], ['retrieval_limit'])
        self.assertTrue(result['context_reliable'])
        public = QueryResponse.model_validate(result).model_dump()
        self.assertNotIn('insufficiency_causes', public)
        self.assertNotIn('context_reliable', public)
        self.assertEqual(set(public), set(QueryResponse.model_fields))

    def test_failed_step_breaks_continuity_and_sufficiency(self):
        failing = Mock(ask=Mock(side_effect=RuntimeError('fallo simulado')))
        result = self.orchestrate(failing, gen('Sin datos.', [], [], sufficient=False))
        self.assertFalse(result.get('context_reliable', False))
        self.assertIsNot(result.get('evidence_sufficient'), True)

    def test_partial_tool_failure_marks_cause_and_breaks_continuity(self):
        orchestrator = OrchestratorService.__new__(OrchestratorService)
        orchestrator.sql_service = self.sql([(1,), (2,)])
        monday = MondayService.__new__(MondayService)
        monday.get_all_items = Mock(side_effect=RuntimeError('fallo simulado'))
        orchestrator.monday_service = monday
        question = 'Lista registros y tareas.'
        orchestrator.synthesis_service = synth(gen(
            'Registros 1 y 2.', ['step_1_sql'], [op('Lista registros', ['step_1_sql'], True)],
            claims=[ev('1', 'step_1_sql', 'record_id'), ev('2', 'step_1_sql', 'record_id')]))
        plan = QueryPlan(reasoning='prueba', status='ready', steps=[
            PlanStep(step_id='step_1', tool='sql_query', domain='demo', query='Lista registros'),
            PlanStep(step_id='step_2', tool='monday_search', domain='demo', query='tareas')])
        with contextlib.redirect_stdout(io.StringIO()):
            result = orchestrator._execute_validated_plan(
                question=question, plan=plan, catalog={'demo': {'monday': {'board_id': '10'}}},
                validation={'valid': True}, monday_contexts={}, start_time=time.perf_counter())
        self.assertFalse(result['evidence_sufficient'])
        self.assertIn('failed_step', result['insufficiency_causes'])
        self.assertFalse(result['context_reliable'])

    def test_turn_payload_stores_internal_continuity(self):
        captured = []
        cursor = Mock(); cursor.__enter__ = Mock(return_value=cursor); cursor.__exit__ = Mock(return_value=False)
        cursor.execute = Mock(side_effect=lambda sql, params: captured.append(params[1]))
        connection = Mock(); connection.__enter__ = Mock(return_value=connection)
        connection.__exit__ = Mock(return_value=False); connection.cursor = Mock(return_value=cursor)
        with patch.object(context_module, 'get_connection', return_value=connection), \
             patch.object(context_module, 'Jsonb', side_effect=lambda value: value):
            context_module.save_conversation_turn('conv', {'status': 'success', 'evidence_sufficient': False,
                                                           'context_reliable': True, 'steps': {}})
        self.assertTrue(captured[0]['context_reliable'])
        self.assertFalse(captured[0]['evidence_sufficient'])


class GeneralRuleTests(unittest.TestCase):
    def test_synthesis_rules_are_general(self):
        block = SYNTHESIS_SYSTEM_PROMPT.split('4. operations:', 1)[1].split('IDIOMA', 1)[0]
        for fragment in ('requires_full_tool_result', 'Un resultado SQL completo no es la población completa',
                         'Asigna a alguna operación al menos una evidencia', 'value_claims',
                         'Nunca acredita que se hayan obtenido esos registros',
                         'debe hacerlo la herramienta'):
            self.assertIn(fragment, block)
        for specific in ('Boreal', 'Atlas', 'Cobalto', 'factura', 'intento', '101', '100'):
            self.assertNotIn(specific, block)


if __name__ == '__main__':
    unittest.main(verbosity=2)
