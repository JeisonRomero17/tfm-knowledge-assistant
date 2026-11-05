"""Regresión acumulada: exclusión mezclada en population (D13, revisión 3).

Repetición de la validación manual (pregunta 2): el intérprete guardó la
exclusión dentro de population ("Facturas electrónicas procesadas por Atlas que
no estén rechazadas.") y la revisión LLM la clasificó como base_only.
- El generador puso `status <> 'REJECTED'` en population con value_quote vacío.
- El compilador lo rechazó pidiendo "una key propia", algo que la reparación
  SQL no puede crear.
- La reparación inventó `user_filter_1` y la comprobación de conservación la
  rechazó.

Reparto corregido:
- PREPARACIÓN DEL ESTADO: una population nueva o modificada con una
  exclusión o negación se rechaza y vuelve al intérprete (corrección única),
  que debe darle una key propia con su cita literal.
- COMPILACIÓN: los mensajes piden lo que la reparación puede hacer: citar el
  value_quote literal, usar un operador de exclusión o declarar
  answerable=false.
- FORMATO ESTRUCTURADO: generación y reparación solo admiten las keys del
  contrato vigente.
No cambian la comprobación de conservación ni el respaldo de las condiciones.

Real: AnalysisStateService.resolve, merge_analysis_change, preparación del
orquestador, initial_generation_format, compile_structured_query,
assert_repair_preserves_conditions y SQLService._execute_checked.
Simulado: intérprete, revisores y generador LLM, revisión de operación SQL y
PostgreSQL.
"""
from verificar_identificadores_sintesis import *
from pydantic import ValidationError
from backend.app.services.structured_sql_service import assert_repair_preserves_conditions
from backend.app.services.text_to_sql_service import initial_generation_format

QUESTION_EXCLUSION = 'Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.'
OUTPUT_OP = salida.op('output', 'Mostrar 5 facturas con su número y su estado.', QUESTION_EXCLUSION, kind='output')


def logged_decision():
    """Decisión registrada: la exclusión dentro de population."""
    return salida.decision('new', [
        salida.op('population', 'Facturas electrónicas procesadas por Atlas que no estén rechazadas.',
                  'facturas de Atlas que no estén rechazadas'), OUTPUT_OP])


def corrected_decision():
    return salida.decision('new', [
        salida.op('population', 'Facturas electrónicas procesadas por Atlas.', 'facturas de Atlas'),
        salida.op('status_exclusion', 'Facturas que no estén rechazadas.', 'que no estén rechazadas'), OUTPUT_OP])


def ne_rejected(quote='no estén rechazadas'):
    return {'kind': 'column', 'column': 'status', 'duration': None, 'operator': 'ne',
            'values': ['REJECTED'], 'value_quote': quote}


def structured(criteria, operation='list', limit=5):
    return SQLStructuredQuery(operation=operation, columns=['invoice_id', 'status'] if operation == 'list' else [],
                              order_by=[], criteria=criteria, limit=limit if operation == 'list' else None)


class StatePreparationTests(unittest.TestCase):
    """El estado registrado se separa durante la preparación."""

    def test_logged_state_is_corrected_into_a_separate_exclusion(self):
        state, step, calls = salida.prepare(QUESTION_EXCLUSION, [logged_decision(), corrected_decision()])
        self.assertIsNone(step.preparation_error)
        criteria = salida.criteria(state)
        self.assertEqual(set(criteria), {'population', 'status_exclusion'})
        self.assertEqual(criteria['status_exclusion']['evidence_quote'], 'que no estén rechazadas')
        self.assertNotIn('rechazadas', criteria['population']['statement'])
        correction = salida.interpreter_calls(calls)[1]['input'][-1]['content']
        self.assertIn("population contiene una exclusión o negación ('no')", correction)
        # La consulta del paso lleva el contrato con la exclusión separada.
        scope = salida.sql_payload(step)['analysis_scope']
        self.assertEqual(set(scope['criteria']), {'population', 'status_exclusion'})

    def test_persisting_mixed_population_fails_without_dropping_the_exclusion(self):
        _, step, _ = salida.prepare(QUESTION_EXCLUSION, [logged_decision(), logged_decision()])
        self.assertIn('population contiene una exclusión', step.preparation_error or '')

    def test_inherited_identical_population_is_not_revalidated(self):
        previous = {'scopes': [{'scope_id': 'invoices', 'domain': 'atlas', 'entity': 'public.invoices', 'criteria': {
            'population': {'statement': 'Facturas de Atlas que no estén rechazadas.', 'origin': 'user',
                           'evidence_quote': 'facturas de Atlas que no estén rechazadas'}}}],
            'execute_scope_ids': ['invoices']}
        repeated = salida.decision('follow_up', [salida.op('population', 'Facturas de Atlas que no estén rechazadas.',
                                                           '¿Y cuántas son en total?')])
        state = state_module.merge_analysis_change(previous, repeated, '¿Y cuántas son en total?', salida.CATALOG)
        self.assertEqual(state['scopes'][0]['criteria']['population']['statement'],
                         'Facturas de Atlas que no estén rechazadas.')

    def test_identification_without_exclusion_is_unaffected(self):
        for statement in ['Facturas electrónicas procesadas por Atlas.', 'Facturas de Atlas.']:
            with self.subTest(statement=statement):
                state_module.assert_population_without_exclusion(statement)


class SqlExecutionTests(unittest.TestCase):
    """El SQL del estado corregido conserva la exclusión."""

    def test_corrected_state_executes_the_exclusion(self):
        _, step, _ = salida.prepare(QUESTION_EXCLUSION, [logged_decision(), corrected_decision()])
        generation = gm.SQLGenerationResult(answerable=True, sql='', tables_used=[], explanation='x',
                                            structured_query=structured([
                                                {'key': 'population', 'conditions': []},
                                                {'key': 'status_exclusion', 'conditions': [ne_rejected()]}]))
        obj = sm.SQLService.__new__(sm.SQLService)
        obj.text_to_sql = SimpleNamespace(model='mock', client=None)
        with patch.object(sm, 'get_domain_schema', return_value=salida.ATLAS_SCHEMA), \
             patch.object(sm, 'validate_sql'), patch.object(sm, 'validate_sql_operation'), \
             patch.object(sm, 'execute_read_only_sql', side_effect=lambda sql, domain: {
                 'rows': [], 'columns': ['invoice_id', 'status'], 'row_count': 0, 'returned_row_count': 0,
                 'total_row_count': 0, 'truncated': False, 'generated_sql': sql,
                 'tables_used': ['public.invoices']}) as database, \
             contextlib.redirect_stdout(io.StringIO()):
            obj._execute_checked(generation, step.query, 'atlas', None)
        sql = database.call_args.kwargs['sql']
        self.assertIn('"status" <> \'REJECTED\'', sql)
        self.assertIn('LIMIT 5', sql)
        self.assertTrue(generation.explanation.endswith('Criterios aplicados: Facturas que no estén rechazadas.'))


class CompilationAndRepairTests(unittest.TestCase):
    """Compilación y reparación trabajan con las keys autorizadas."""

    def scope(self, population=None, extra=None):
        return {'scope_id': 'invoices', 'domain': 'atlas', 'entity': 'public.invoices', 'criteria': {
            'population': population or {'statement': 'Facturas de Atlas que no estén rechazadas.', 'origin': 'user',
                                         'evidence_quote': 'facturas de Atlas que no estén rechazadas'},
            **(extra or {})}}

    def test_logged_compile_failure_asks_for_an_action_the_repair_can_take(self):
        with self.assertRaises(ValueError) as caught:
            compile_structured_query(structured([{'key': 'population', 'conditions': [ne_rejected('')]}]),
                                     self.scope(), salida.ATLAS_SCHEMA)
        message = str(caught.exception)
        self.assertIn('Escribe en value_quote el fragmento literal', message)
        self.assertIn('no crees keys nuevas', message)
        self.assertNotIn('una key propia', message)

    def test_repair_that_cites_the_user_text_keeps_the_condition(self):
        failed = structured([{'key': 'population', 'conditions': [ne_rejected('')]}]).model_dump(mode='json')
        repaired = structured([{'key': 'population', 'conditions': [ne_rejected()]}])
        assert_repair_preserves_conditions(failed, repaired.model_dump(mode='json'))
        sql = compile_structured_query(repaired, self.scope(), salida.ATLAS_SCHEMA)['sql']
        self.assertIn('"status" <> \'REJECTED\'', sql)

    def test_logged_repair_with_an_invented_key_is_still_rejected(self):
        failed = structured([{'key': 'population', 'conditions': [ne_rejected('')]}]).model_dump(mode='json')
        logged_repair = structured([{'key': 'population', 'conditions': []},
                                    {'key': 'user_filter_1', 'conditions': [ne_rejected()]}])
        with self.assertRaisesRegex(ValueError, 'eliminó una comparación'):
            assert_repair_preserves_conditions(failed, logged_repair.model_dump(mode='json'))
        with self.assertRaisesRegex(ValueError, 'desconocidas'):
            compile_structured_query(logged_repair, self.scope(), salida.ATLAS_SCHEMA)

    def test_structured_format_only_accepts_contract_keys(self):
        payload = {'analysis_scope': self.scope(extra={'status_exclusion': {
            'statement': 'Facturas que no estén rechazadas.', 'origin': 'user',
            'evidence_quote': 'que no estén rechazadas'}})}
        fmt = initial_generation_format(payload, salida.ATLAS_SCHEMA)
        base = {'answerable': True, 'sql': '', 'tables_used': [], 'explanation': 'x'}
        valid = dict(base, structured_query={'operation': 'list', 'columns': ['invoice_id'], 'order_by': [],
                                             'limit': 5, 'criteria': [{'key': 'status_exclusion', 'conditions': []}]})
        fmt.model_validate(valid)
        invented = copy.deepcopy(valid)
        invented['structured_query']['criteria'] = [{'key': 'user_filter_1', 'conditions': []}]
        with self.assertRaises(ValidationError):
            fmt.model_validate(invented)

    def test_catalog_invented_condition_is_still_rejected(self):
        scope = self.scope({'statement': 'Facturas electrónicas procesadas por Atlas.', 'origin': 'user',
                            'evidence_quote': 'facturas de Atlas'})
        invented = {'kind': 'column', 'column': 'status', 'duration': None, 'operator': 'eq',
                    'values': ['PROCESSED'], 'value_quote': 'procesadas'}
        with self.assertRaisesRegex(ValueError, 'no está respaldada por el texto literal'):
            compile_structured_query(structured([{'key': 'population', 'conditions': [invented]}]),
                                     scope, salida.ATLAS_SCHEMA)

    def test_repairs_that_lose_filters_are_still_rejected(self):
        failed = structured([{'key': 'population', 'conditions': []},
                             {'key': 'status_exclusion', 'conditions': [ne_rejected()]}]).model_dump(mode='json')
        for repaired in [
            structured([{'key': 'population', 'conditions': []}, {'key': 'status_exclusion', 'conditions': []}]),
            structured([{'key': 'population', 'conditions': [ne_rejected()]}, {'key': 'status_exclusion', 'conditions': []}]),
        ]:
            with self.subTest(repaired=repaired.criteria), self.assertRaisesRegex(ValueError, 'eliminó una comparación'):
                assert_repair_preserves_conditions(failed, repaired.model_dump(mode='json'))

    def test_negated_value_message_keeps_the_condition_in_the_same_key(self):
        positive = {'kind': 'column', 'column': 'status', 'duration': None, 'operator': 'eq',
                    'values': ['REJECTED'], 'value_quote': 'rechazadas'}
        with self.assertRaises(ValueError) as caught:
            compile_structured_query(structured([{'key': 'population', 'conditions': [positive]}]),
                                     self.scope(), salida.ATLAS_SCHEMA)
        self.assertIn('Conserva la condición en la misma key', str(caught.exception))
        self.assertNotIn('key propia', str(caught.exception))


if __name__ == '__main__':
    unittest.main(verbosity=2)
