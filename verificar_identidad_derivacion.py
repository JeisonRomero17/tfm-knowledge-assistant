"""Regresión acumulada: identidad canónica de la entidad y constantes acreditadas.

Caso 3 de la ronda real: el intérprete propuso una entidad sin esquema.
Caso 2 de la ronda real: el modelo declaró literal una constante que la
statement no escribe, y la reparación quitó el operando.

Simulado: respuestas del LLM (copiadas del log real), revisión semántica del
SQL y cursor de PostgreSQL. Real: AnalysisStateService, orquestador,
TextToSQLService, SQLService, compilador, validador SQL y ejecutor.
"""
from verificar_orden_descendente import *
from backend.app.services import analysis_state_service as state_module
from backend.app.services.structured_sql_service import accredited_derivation
from backend.app.services.text_to_sql_service import build_sql_request_payload, build_sql_messages

BOREAL = {'boreal': {'sql': {'configured': True}}}
BOREAL_QUESTION = 'Lista todos los intentos de movimiento de Boreal.'


def boreal_change(entity, mode='new', scope_id='boreal.movement_attempts'):
    return AnalysisChange.model_validate({'mode': mode, 'message': None, 'execute_scope_ids': [scope_id], 'scopes': [{
        'scope_id': scope_id, 'domain': 'boreal', 'entity': entity, 'changes': [] if mode == 'follow_up' else [{
            'action': 'set', 'key': 'population', 'statement': 'Intentos de movimiento de Boreal.',
            'origin': 'user', 'evidence_quote': BOREAL_QUESTION, 'kind': 'membership'}]}]})


def merge(change, previous=None, question=BOREAL_QUESTION, catalog=BOREAL):
    with contextlib.redirect_stdout(io.StringIO()) as output:
        state = merge_analysis_change(previous, change, question, catalog)
    return state, output.getvalue()


class EntityIdentityTests(unittest.TestCase):
    def test_full_canonical_name_is_kept(self):
        state, log = merge(boreal_change('public.movement_attempts'))
        self.assertEqual(state['scopes'][0]['entity'], 'public.movement_attempts')
        self.assertNotIn('Entidad canónica', log)

    def test_unique_name_without_schema_resolves_to_canonical(self):
        for proposed in ('movement_attempts', 'Movement_Attempts', 'PUBLIC.movement_attempts'):
            with self.subTest(proposed=proposed):
                state, log = merge(boreal_change(proposed))
                self.assertEqual(state['scopes'][0]['entity'], 'public.movement_attempts')
                self.assertIn('"canonical": "public.movement_attempts"', log)

    def test_ambiguous_name_is_rejected_without_choosing(self):
        registry = {'demo': {'tables': {'sales.items': {}, 'archive.items': {}, 'sales.orders': {}}}}
        change = AnalysisChange.model_validate({'mode': 'new', 'message': None, 'execute_scope_ids': ['s'],
            'scopes': [{'scope_id': 's', 'domain': 'demo', 'entity': 'items', 'changes': [{
                'action': 'set', 'key': 'population', 'statement': 'Elementos.', 'origin': 'user',
                'evidence_quote': 'Lista los elementos.', 'kind': 'membership'}]}]})
        with patch.dict(state_module.SCHEMA_REGISTRY, registry, clear=False):
            with self.assertRaisesRegex(ValueError, 'no identifica una única tabla') as caught:
                merge(change, question='Lista los elementos.', catalog={'demo': {'sql': {'configured': True}}})
        self.assertIn('archive.items, sales.items, sales.orders', str(caught.exception))

    def test_unauthorized_or_foreign_tables_are_rejected(self):
        for proposed in ('private.secret', 'support.cases', 'cases', 'public.movement_attempts_archive',
                         'public.movement_attempts; DROP TABLE x'):
            with self.subTest(proposed=proposed):
                with self.assertRaisesRegex(ValueError, 'no identifica una única tabla'):
                    merge(boreal_change(proposed))

    def test_follow_up_accepts_stored_name_only_if_it_resolves_to_the_same_table(self):
        previous = {'request_mode': 'new', 'execute_scope_ids': ['boreal.movement_attempts'], 'scopes': [{
            'scope_id': 'boreal.movement_attempts', 'domain': 'boreal', 'entity': 'movement_attempts',
            'criteria': {'population': {'statement': 'Intentos de movimiento de Boreal.', 'origin': 'user',
                                        'evidence_quote': BOREAL_QUESTION}}}]}
        state, _ = merge(boreal_change('public.movement_attempts', mode='follow_up'), previous, '¿Y cuántos hay?')
        self.assertEqual(state['scopes'][0]['entity'], 'public.movement_attempts')
        previous['scopes'][0]['entity'] = 'movements'
        with self.assertRaisesRegex(ValueError, 'cambió de proyecto o entidad'):
            merge(boreal_change('public.movement_attempts', mode='follow_up'), previous, '¿Y cuántos hay?')

    def test_logged_decision_reaches_generation_with_canonical_entity(self):
        # Decisión real de la ronda 1 (entity sin esquema) a través del orquestador.
        decision = boreal_change('movement_attempts')
        proposed = plan(steps=[{'step_id': 'step_1', 'tool': 'sql_query', 'domain': 'boreal',
                                'user_fragment': BOREAL_QUESTION}])
        obj = O['OrchestratorService'].__new__(O['OrchestratorService'])
        obj.analysis_state_service, calls = service([decision])
        with patch.dict(O, {'normalize_user_fragment': NORMALIZE, 'build_documentary_context': build_documentary_context,
                            'bind_analysis_criteria': bind_analysis_criteria}), contextlib.redirect_stdout(io.StringIO()):
            state = obj._prepare_sql_steps(BOREAL_QUESTION, proposed, {'turns': []}, BOREAL)
        step = proposed.steps[0]
        self.assertIsNone(step.preparation_error)
        self.assertEqual(state['scopes'][0]['entity'], 'public.movement_attempts')
        self.assertEqual(sum(c['text_format'] is AnalysisChange for c in calls), 1)
        payload = build_sql_request_payload(step.query, 'boreal', None, None)
        schema = {'domain': 'boreal', 'tables': [{'qualified_name': 'public.movement_attempts',
                                                  'columns': [{'name': 'attempt_id', 'type': 'integer'}]}]}
        fmt = initial_generation_format(payload, schema)
        self.assertEqual(fmt.__name__, 'EntitySQLGenerationResult')

    def test_unresolvable_entity_gets_one_correction(self):
        proposed = plan(steps=[{'step_id': 'step_1', 'tool': 'sql_query', 'domain': 'boreal',
                                'user_fragment': BOREAL_QUESTION}])
        obj = O['OrchestratorService'].__new__(O['OrchestratorService'])
        obj.analysis_state_service, calls = service([boreal_change('attempts'), boreal_change('public.movement_attempts')])
        with patch.dict(O, {'normalize_user_fragment': NORMALIZE, 'build_documentary_context': build_documentary_context,
                            'bind_analysis_criteria': bind_analysis_criteria}), contextlib.redirect_stdout(io.StringIO()):
            state = obj._prepare_sql_steps(BOREAL_QUESTION, proposed, {'turns': []}, BOREAL)
        self.assertEqual(state['scopes'][0]['entity'], 'public.movement_attempts')
        correction = [c for c in calls if c['text_format'] is AnalysisChange][1]['input'][-1]['content']
        self.assertIn('public.movement_attempts', correction)


NEGATIVE_Q = 'Muéstrame las facturas de Atlas cuyo importe total sea negativo.'
NEGATIVE_SCOPE = {'scope_id': 'atlas.invoices', 'domain': 'atlas', 'entity': 'public.invoices', 'criteria': {
    'population': {'statement': 'Facturas electrónicas de Atlas.', 'origin': 'user', 'evidence_quote': 'facturas de Atlas'},
    'total_amount_negative': {'statement': 'Importe total negativo.', 'origin': 'user',
                              'evidence_quote': 'cuyo importe total sea negativo'}}}
AMOUNT_SCHEMA = {'domain': 'atlas', 'tables': [{'qualified_name': 'public.invoices', 'columns': [
    {'name': 'invoice_id', 'type': 'integer'}, {'name': 'total_amount', 'type': 'numeric'}]}]}
NEGATIVE_PLAN = {'count_target': 'none', 'operation': 'list', 'fields': [
    {'request_quote': 'facturas de Atlas', 'columns': ['public.invoices.invoice_id'], 'resolved': True, 'derivation': 'none'},
    {'request_quote': 'cuyo importe total sea negativo', 'columns': ['public.invoices.total_amount'],
     'resolved': True, 'derivation': 'none'}], 'unsupported_features': [], 'explanation': 'Listado.'}


def amount_condition(values=('0',), source='literal', derivation=None, operator='lt'):
    return {'kind': 'column', 'column': 'total_amount', 'duration': None, 'operator': operator,
            'values': list(values), 'value_quote': '', 'value_source': source, 'derivation': derivation}


def amount_query(*conditions):
    return {'answerable': True, 'sql': '', 'tables_used': [], 'explanation': 'Listado.', 'structured_query': {
        'operation': 'list', 'columns': ['invoice_id', 'total_amount'], 'order_by': [], 'limit': None,
        'criteria': [{'key': 'population', 'conditions': []},
                     {'key': 'total_amount_negative', 'conditions': list(conditions)}]}}


LOGGED_LITERAL = amount_query(amount_condition())
ACCREDITED_REPAIR = amount_query(amount_condition(source='derived', derivation={
    'meaning': 'negative', 'expression_quote': 'negativo'}))


def amount_pipeline(first, repair):
    generator = TextToSQLService.__new__(TextToSQLService)
    generator.model = 'mock'
    generator.client, formats = llm(NEGATIVE_PLAN, first, repair)
    sql = SQLService.__new__(SQLService)
    sql.text_to_sql = generator
    executor = Mock(side_effect=lambda sql, domain, max_rows=100: run_sql(
        [], max_rows=max_rows, columns=('invoice_id', 'total_amount'), sql=sql))
    patches = [
        patch.object(tts_module, 'build_sql_context', return_value='esquema autorizado'),
        patch.object(tts_module, 'get_domain_schema', return_value=copy.deepcopy(AMOUNT_SCHEMA)),
        patch.object(sql_service_module, 'get_domain_schema', return_value=copy.deepcopy(AMOUNT_SCHEMA)),
        patch.object(sql_service_module, 'validate_sql_operation', return_value=None),
        patch.object(sql_service_module, 'execute_read_only_sql', executor),
    ]
    return sql, generator, executor, patches


def ask_amount(first, repair):
    sql, generator, executor, patches = amount_pipeline(first, repair)
    question = NEGATIVE_Q + '\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\n' + json.dumps(NEGATIVE_SCOPE, ensure_ascii=False)
    result, log = ask(sql, patches, question)
    return result, log, generator, executor


class AccreditedDerivationTests(unittest.TestCase):
    def test_backend_accredits_only_unambiguous_meanings(self):
        cases = {
            'Importe total negativo.': ('negative', 'negativo', ['lt']),
            'Facturas cuyo importe no es negativo.': ('non_negative', 'no es negativo', ['ge']),
            'Importe positivo.': ('positive', 'positivo', ['gt']),
        }
        for statement, (meaning, quote, operators) in cases.items():
            with self.subTest(statement=statement):
                derived = accredited_derivation(statement)
                self.assertEqual(derived['derivation'], {'meaning': meaning, 'expression_quote': quote})
                self.assertEqual((derived['operators'], derived['values']), (operators, ['0']))
        for statement in ('Facturas sin importe negativo.', 'Importe positivo o negativo.',
                          'Importe mayor que 100.', 'Facturas de Atlas.'):
            with self.subTest(statement=statement):
                self.assertIsNone(accredited_derivation(statement))

    def test_generation_and_repair_receive_the_accredited_derivation(self):
        question = NEGATIVE_Q + '\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\n' + json.dumps(NEGATIVE_SCOPE, ensure_ascii=False)
        payload = build_sql_request_payload(question, 'atlas', None, None)
        self.assertEqual(set(payload['accredited_derivations']), {'total_amount_negative'})
        _, log, generator, _ = ask_amount(LOGGED_LITERAL, ACCREDITED_REPAIR)
        generation_call, repair_call = generator.client.responses.parse.call_args_list[1:3]
        for call in (generation_call, repair_call):
            sent = json.loads(call.kwargs['input'][-1]['content'])
            self.assertEqual(sent['accredited_derivations']['total_amount_negative']['derivation'],
                             {'meaning': 'negative', 'expression_quote': 'negativo'})
            self.assertIn('DERIVACIONES ACREDITADAS', call.kwargs['input'][0]['content'])

    def test_documentary_criteria_get_no_backend_derivation(self):
        scope = copy.deepcopy(NEGATIVE_SCOPE)
        scope['criteria']['total_amount_negative']['origin'] = 'documentation'
        question = NEGATIVE_Q + '\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\n' + json.dumps(scope, ensure_ascii=False)
        self.assertNotIn('accredited_derivations', build_sql_request_payload(question, 'atlas', None, None))

    def test_logged_literal_is_rejected_with_the_accredited_correction(self):
        result, log, generator, executor = ask_amount(LOGGED_LITERAL, ACCREDITED_REPAIR)
        self.assertNotIsInstance(result, Exception, log)
        repair_error = json.loads(generator.client.responses.parse.call_args_list[2].kwargs['input'][-1]['content'])['validation_error']
        self.assertIn('Derivación acreditada por el backend para esta clave', repair_error)
        self.assertIn('"meaning": "negative"', repair_error)
        self.assertIn('[SQL REPAIR CANDIDATE]', log)
        self.assertIn('("total_amount" < \'0\')', result['generated_sql'])
        executor.assert_called_once()

    def test_model_claimed_derivation_is_not_accepted_without_backend_accreditation(self):
        for name, condition in {
            'significado distinto': amount_condition(source='derived', operator='gt', derivation={
                'meaning': 'positive', 'expression_quote': 'negativo'}),
            'cita ausente': amount_condition(source='derived', derivation={
                'meaning': 'negative', 'expression_quote': 'importe bajo'}),
            'constante distinta': amount_condition(values=('-1',), source='derived', derivation={
                'meaning': 'negative', 'expression_quote': 'negativo'}),
        }.items():
            with self.subTest(name=name):
                result, log, _, executor = ask_amount(LOGGED_LITERAL, amount_query(condition))
                self.assertIsInstance(result, ValueError)
                self.assertIn('[SQL REPAIR CANDIDATE]', log)
                executor.assert_not_called()

    def test_dropped_operand_is_logged_then_rejected(self):
        result, log, _, executor = ask_amount(LOGGED_LITERAL, amount_query(amount_condition(values=())))
        self.assertIsInstance(result, SQLCompilationError)
        candidate = log.index('[SQL REPAIR CANDIDATE]')
        rejected = log.index('[SQL REPAIR REJECTED]')
        self.assertLess(candidate, rejected)
        line = log[candidate:].splitlines()[0]
        self.assertIn('"values": []', line)
        executor.assert_not_called()

    def test_candidate_log_has_no_secret_like_content(self):
        _, log, _, _ = ask_amount(LOGGED_LITERAL, ACCREDITED_REPAIR)
        line = next(l for l in log.splitlines() if l.startswith('[SQL REPAIR CANDIDATE]'))
        self.assertEqual(set(json.loads(line.split(' ', 3)[3])), {'domain', 'answerable', 'query'})

    def test_rule_is_general(self):
        from backend.app.services.text_to_sql_service import SYSTEM_PROMPT
        block = SYSTEM_PROMPT.split('DERIVACIONES ACREDITADAS', 1)[1]
        for specific in ('negativ', 'factura', 'importe', 'Atlas', 'total_amount'):
            self.assertNotIn(specific, block)


if __name__ == '__main__':
    unittest.main(verbosity=2)
