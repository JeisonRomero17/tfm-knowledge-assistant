"""Regresión acumulada: identificación de la entidad frente a restricciones (D13).

En las rondas reales 3 a 6, population se redactó con la descripción del
registro ("Facturas electrónicas procesadas por Atlas."). El intérprete la
recibe en sql_capabilities para identificar la entidad.

Distinción que se garantiza:
- IDENTIFICACIÓN: la entidad (entity, validada contra el registro) y el texto
  de population pueden usar la descripción autorizada o el contexto vigente.
  El usuario no tiene que repetirla.
- RESTRICCIÓN: una condición de pertenencia necesita el texto literal del
  usuario o documentación aplicable.
  * En SQL estructurado, una condición dentro de population se acredita con
    su evidence_quote, no con su statement, y no puede afirmar un valor que
    el usuario niega.
  * La explicación separa la identificación de las restricciones ejecutadas.

La regla sobre las palabras de population es solo una PROTECCIÓN LÉXICA:
impide palabras sin ninguna fuente, pero no acredita la conservación de la
selección. Una condición omitida sin key propia no se detecta de forma
determinista; depende de la revisión LLM (prueba de limitación).

Real: AnalysisStateService.resolve, merge_analysis_change, preparación del
orquestador hasta la consulta enlazada, compile_structured_query, explicación
de SQLService._execute_checked y scope_descriptions. Simulado: el intérprete
y los revisores LLM, la revisión de operación SQL y PostgreSQL.
"""
from verificar_citas_literales import *
from backend.app.services import analysis_state_service as state_module
from backend.app.services.analysis_state_service import AnalysisChange as StateChange
from backend.app.core.schema_registry import SCHEMA_REGISTRY
import verificar_prioridad_desconocida_atomica as prioridad

INVOICES = SCHEMA_REGISTRY['atlas']['tables']['public.invoices']
NEGATED = 'Muéstrame las facturas de Atlas que no están rechazadas.'
COBALTO = {'cobalto': {'sql': {'configured': True}}}


def status(operator, values, quote):
    return {'kind': 'column', 'column': 'status', 'duration': None, 'operator': operator,
            'values': values, 'value_quote': quote}


def compile_scope(scope, population=(), others=None):
    criteria = [{'key': 'population', 'conditions': list(population)}]
    for key in scope['criteria']:
        if key != 'population':
            criteria.append({'key': key, 'conditions': (others or {}).get(key, [])})
    query = SQLStructuredQuery(operation='count', columns=[], order_by=[], criteria=criteria)
    return compile_structured_query(query, scope, salida.ATLAS_SCHEMA)


def catalog_copying_prepare(question, extra=(), quote='facturas de Atlas'):
    """Intérprete que repite el comportamiento real: copia a population la
    descripción de la tabla que recibe en sql_capabilities."""
    calls = []

    def parse(**kwargs):
        calls.append(copy.deepcopy(kwargs))
        if kwargs['text_format'] is not StateChange:
            return SimpleNamespace(output_parsed=salida.approve())
        payload = json.loads(kwargs['input'][1]['content'])
        described = payload['sql_capabilities']['atlas']['tables']['public.invoices']
        return SimpleNamespace(output_parsed=salida.decision('new', [
            salida.op('population', described, quote), *extra]))

    proposed = salida.plan(steps=[{'step_id': 'sql', 'tool': 'sql_query', 'domain': 'atlas',
                                   'user_fragment': question}])
    obj = salida.O['OrchestratorService'].__new__(salida.O['OrchestratorService'])
    obj.analysis_state_service = state_module.AnalysisStateService(
        SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))), 'mock')
    with patch.dict(salida.O, {'normalize_user_fragment': salida.NORMALIZE,
                               'build_documentary_context': salida.build_documentary_context,
                               'bind_analysis_criteria': salida.bind_analysis_criteria}), \
         contextlib.redirect_stdout(io.StringIO()):
        state = obj._prepare_sql_steps(question, proposed, salida.turn_context(), salida.CATALOG)
    return state, proposed.steps[0], calls


def cobalto_decision(mode, operations, scope_id='sla', entity='support.cases'):
    return StateChange(mode=mode, message=None, execute_scope_ids=[scope_id], scopes=[{
        'scope_id': scope_id, 'domain': 'cobalto', 'entity': entity, 'changes': operations}])


def resolve(question, decision, context=None, catalog=COBALTO):
    service, _ = salida.service([decision])
    with contextlib.redirect_stdout(io.StringIO()):
        return service.resolve(question, context or {'turns': []}, catalog)


class IdentificationTests(unittest.TestCase):
    """La entidad se identifica con el catálogo o el contexto, sin exigir que el
    usuario escriba su descripción."""

    def test_registry_description_reaches_the_interpreter(self):
        _, _, calls = catalog_copying_prepare(salida.LISTING)
        payload = json.loads(calls[0]['input'][1]['content'])
        self.assertEqual(payload['sql_capabilities']['atlas']['tables']['public.invoices'],
                         INVOICES['description'])

    def test_recorded_real_population_identifies_the_entity_without_restricting(self):
        state, step, _ = catalog_copying_prepare(salida.LISTING)
        self.assertIsNone(step.preparation_error)
        self.assertEqual(salida.criteria(state)['population']['statement'], INVOICES['description'])
        scope = salida.sql_payload(step)['analysis_scope']
        sql = compile_scope(scope)['sql']
        self.assertNotIn('WHERE', sql)  # la descripción no se convierte en condición

    def test_original_fixture_question_resolves_the_entity_from_the_registry(self):
        # Pregunta original: no dice "de soporte"; el registro describe support.cases
        # como "Casos o solicitudes de soporte de clientes".
        self.assertNotIn('soporte', prioridad.QUESTION)
        state, _ = prioridad.resolve_new([prioridad.proposal(), prioridad.clean_review()])
        self.assertEqual(state['scopes'][0]['criteria']['population']['statement'], prioridad.BASE)
        self.assertIn('soporte', SCHEMA_REGISTRY['cobalto']['tables']['support.cases']['description'])

    def test_unambiguous_context_reference_to_another_entity(self):
        previous = {'scopes': [{'scope_id': 'sla', 'domain': 'cobalto', 'entity': 'support.cases',
                                'criteria': {'population': {'statement': 'Casos de soporte de Cobalto.',
                                                            'origin': 'user', 'evidence_quote': 'casos'}}}],
                    'execute_scope_ids': ['sla']}
        context = {'turns': [{'question': '¿Cuántos casos tiene Cobalto?', 'status': 'success',
                              'analysis_state': previous, 'executions': []}]}
        # Una entidad nueva es mode=new (contrato existente); el estado previo
        # sigue disponible como contexto de identificación.
        decision = cobalto_decision('new', [
            {'action': 'set', 'key': 'population', 'statement': 'Reaperturas de los casos de soporte de Cobalto.',
             'origin': 'user', 'evidence_quote': 'sus reaperturas'}], scope_id='reopen', entity='support.case_reopenings')
        state = resolve('¿Y sus reaperturas?', decision, context)
        scope = next(s for s in state['scopes'] if s['scope_id'] == 'reopen')
        self.assertEqual(scope['criteria']['population']['statement'], 'Reaperturas de los casos de soporte de Cobalto.')

    def test_words_without_any_source_are_rejected(self):
        for statement in ['Casos urgentes de soporte de Cobalto.', 'Casos de soporte de Cobalto abiertos en 2026.',
                          'Casos sin respuesta de Cobalto.',  # una negación nunca se ignora
                          'De los.']:                          # solo palabras funcionales
            decision = cobalto_decision('new', [{'action': 'set', 'key': 'population', 'statement': statement,
                                                 'origin': 'user', 'evidence_quote': 'casos'}])
            service, _ = salida.service([decision, decision])
            with self.subTest(statement=statement), contextlib.redirect_stdout(io.StringIO()):
                # 'sin respuesta' se rechaza antes como exclusión (preparación del estado).
                with self.assertRaisesRegex(ValueError, 'Palabras no acreditadas|population vacía|exclusión o negación'):
                    service.resolve('¿Cuántos casos tiene Cobalto?', {'turns': []}, COBALTO)


class RestrictionTests(unittest.TestCase):
    """Las restricciones necesitan el texto del usuario; se verifica el SQL."""

    def scope(self, population_quote='facturas de Atlas', statement=None, extra=()):
        return {'scope_id': 'invoices', 'domain': 'atlas', 'entity': 'public.invoices', 'criteria': {
            'population': {'statement': statement or INVOICES['description'], 'origin': 'user',
                           'evidence_quote': population_quote},
            **dict(extra)}}

    def test_catalog_text_cannot_accredit_a_condition(self):
        scope = self.scope()
        with self.assertRaisesRegex(ValueError, 'no está respaldada por el texto literal'):
            compile_scope(scope, [status('eq', ['PAID'], 'procesadas')])

    def test_user_text_accredits_a_condition_inside_population(self):
        scope = self.scope('facturas rechazadas de Atlas', 'Facturas rechazadas de Atlas.')
        sql = compile_scope(scope, [status('eq', ['REJECTED'], 'rechazadas')])['sql']
        self.assertIn('"status" = \'REJECTED\'', sql)

    def test_negated_value_cannot_become_a_positive_condition(self):
        scope = self.scope('facturas de Atlas que no están rechazadas', 'Facturas rechazadas de Atlas.')
        with self.assertRaisesRegex(ValueError, 'el usuario niega el valor citado'):
            compile_scope(scope, [status('eq', ['REJECTED'], 'rechazadas')])

    def test_negation_in_its_own_key_is_executed(self):
        state, step, _ = catalog_copying_prepare(NEGATED, quote='facturas de Atlas', extra=[
            salida.op('status', 'Estado distinto de REJECTED.', 'no están rechazadas')])
        self.assertEqual(set(salida.criteria(state)), {'population', 'status'})
        scope = salida.sql_payload(step)['analysis_scope']
        sql = compile_scope(scope, others={'status': [status('ne', ['REJECTED'], 'no están rechazadas')]})['sql']
        self.assertRegex(sql, r'"status" (<>|!=) \'REJECTED\'')
        self.assertNotIn('"status" = \'REJECTED\'', sql)

    def test_explicit_filter_and_follow_up_keep_the_selection(self):
        first, step, _ = catalog_copying_prepare(salida.FILTERED, quote='de Atlas', extra=[
            salida.op('status', 'Estado REJECTED.', 'facturas rechazadas')])
        self.assertIn('"status" = \'REJECTED\'', salida.count_sql(salida.sql_payload(step)['analysis_scope']))
        state, step, _ = salida.prepare(salida.COUNT_FOLLOW_UP, [salida.decision('follow_up', [])],
                                        salida.turn_context(first, salida.FILTERED))
        self.assertEqual(salida.criteria(state), salida.criteria(first))
        self.assertIn('"status" = \'REJECTED\'', salida.count_sql(salida.sql_payload(step)['analysis_scope']))

    def test_changing_the_description_does_not_change_the_restrictions(self):
        sqls = []
        for description in ['Facturas electrónicas procesadas por Atlas.',
                            'Facturas emitidas y validadas por la agencia tributaria de Atlas.']:
            with patch.dict(INVOICES, {'description': description}):
                state, step, _ = catalog_copying_prepare(salida.FILTERED, quote='de Atlas', extra=[
                    salida.op('status', 'Estado REJECTED.', 'facturas rechazadas')])
            criteria = salida.criteria(state)
            self.assertEqual(criteria['population']['statement'], description)  # identificación
            sqls.append(salida.count_sql(salida.sql_payload(step)['analysis_scope']))
            with self.assertRaises(ValueError):  # la nueva descripción tampoco acredita condiciones
                compile_scope(salida.sql_payload(step)['analysis_scope'],
                              [status('eq', ['PAID'], 'validadas')])
        self.assertEqual(sqls[0], sqls[1])

    def test_documentary_rules_keep_their_wording_and_origin(self):
        rule = salida.op('rule', 'Facturas que superan el umbral documentado de revisión.',
                         'facturas de Atlas', origin='documentation')
        service, _ = salida.service([salida.decision('new', [salida.population(), rule])])
        with contextlib.redirect_stdout(io.StringIO()):
            state = service.resolve(salida.LISTING, {'turns': []}, salida.CATALOG)
        saved = salida.criteria(state)['rule']
        self.assertEqual((saved['origin'], saved['statement']),
                         ('documentation', 'Facturas que superan el umbral documentado de revisión.'))

    def test_limitation_omitted_condition_without_key_is_not_detected_deterministically(self):
        """LIMITACIÓN documentada: si el intérprete omite la exclusión y no crea
        una key, ninguna capa determinista lo detecta. Solo la revisión LLM del
        estado (aquí simulada como aprobada) puede rechazarlo. La selección se
        amplía."""
        state, step, _ = catalog_copying_prepare(NEGATED)
        self.assertEqual(set(salida.criteria(state)), {'population'})
        self.assertNotIn('status', compile_scope(salida.sql_payload(step)['analysis_scope'])['sql'])


class ExplanationTests(unittest.TestCase):
    """La explicación separa la identificación de las restricciones ejecutadas."""

    def run_structured(self, step, others=None):
        scope = salida.sql_payload(step)['analysis_scope']
        criteria = [{'key': key, 'conditions': (others or {}).get(key, [])} for key in scope['criteria']]
        generation = gm.SQLGenerationResult(answerable=True, sql='', tables_used=[], explanation='x',
                                            structured_query=SQLStructuredQuery(operation='count', columns=[],
                                                                                order_by=[], criteria=criteria))
        obj = sm.SQLService.__new__(sm.SQLService)
        obj.text_to_sql = SimpleNamespace(model='mock', client=None)
        with patch.object(sm, 'get_domain_schema', return_value=salida.ATLAS_SCHEMA), \
             patch.object(sm, 'validate_sql'), patch.object(sm, 'validate_sql_operation'), \
             patch.object(sm, 'execute_read_only_sql', side_effect=lambda sql, domain: {
                 'rows': [{'count': 4}], 'columns': ['count'], 'row_count': 1, 'returned_row_count': 1,
                 'total_row_count': 1, 'truncated': False, 'generated_sql': sql, 'tables_used': ['public.invoices']}), \
             contextlib.redirect_stdout(io.StringIO()):
            execution = obj._execute_checked(generation, step.query, 'atlas', None)
        from backend.app.services.execution_scope_service import scope_descriptions
        blocks = scope_descriptions({'sql': {'step_id': 'sql', 'tool': 'sql_query', 'domain': 'atlas',
                                             'status': 'success', 'result': execution}})
        return generation.explanation, blocks

    def test_restrictions_listed_apart_from_identification(self):
        _, step, _ = catalog_copying_prepare(salida.FILTERED, quote='de Atlas', extra=[
            salida.op('status', 'Estado REJECTED.', 'facturas rechazadas')])
        explanation, blocks = self.run_structured(step, {'status': [status('eq', ['REJECTED'], 'rechazadas')]})
        self.assertEqual(explanation, 'Operación count sobre public.invoices (Facturas electrónicas procesadas '
                                      'por Atlas.). Criterios aplicados: Estado REJECTED.')
        self.assertEqual(blocks, ['**Registros de Atlas:**\n  - Estado: REJECTED'])

    def test_identification_only_has_no_applied_criteria(self):
        _, step, _ = catalog_copying_prepare(salida.LISTING)
        explanation, blocks = self.run_structured(step)
        self.assertTrue(explanation.endswith('Criterios aplicados: ninguno además de la entidad.'))
        self.assertEqual(blocks, ['**Registros de Atlas:**\n  - sin filtros adicionales'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
