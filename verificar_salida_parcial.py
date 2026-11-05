"""Regresión acumulada: salida parcial verificada cuando se rechaza el cuerpo.

Se activa solo si, tras la corrección, todos los defectos restantes son
retrieval_assertion_in_body. Publica únicamente contenido del backend; no usa
el cuerpo rechazado, sus citas ni sus operaciones. Simulado: LLM y cursor.
"""
from verificar_diagnostico_local import *
from backend.app.services.execution_scope_service import PARTIAL_SYNTHESIS_OPENING, partial_answer

# Cuerpos reales rechazados en la ronda 5 (trace e5b523c36960); solo datos de prueba.
R5_BODY_1 = ('No puedo listar todos los registros con la evidencia disponible, porque el resultado '
             'recuperado está truncado y solo muestra los registros 1 al 100. Falta la evidencia completa '
             'de los registros restantes.')
R5_ASSERTIONS_1 = [
    {'quote': 'No puedo listar todos los registros con la evidencia disponible, porque el resultado '
              'recuperado está truncado y solo muestra los registros 1 al 100.', 'kind': 'retrieval_insufficiency'},
    {'quote': 'el resultado recuperado está truncado', 'kind': 'partial'},
    {'quote': 'solo muestra los registros 1 al 100', 'kind': 'retrieved_count'},
]
R5_BODY_2 = ('No puedo listar todos los registros con la evidencia disponible, porque falta el listado '
             'completo de registros. La evidencia recuperada solo muestra los registros con ID del 1 al 100, '
             'pero no acredita que sea exhaustiva.')
R5_ASSERTIONS_2 = [
    {'quote': 'No puedo listar todos los registros con la evidencia disponible, porque falta el listado '
              'completo de registros.', 'kind': 'retrieval_insufficiency'},
    {'quote': 'La evidencia recuperada solo muestra los registros con ID del 1 al 100, pero no acredita '
              'que sea exhaustiva.', 'kind': 'more_unknown'},
]
REJECTED_FRAGMENTS = ('No puedo listar', 'truncado', 'falta el listado', 'exhaustiva', '1 al 100',
                      'se listaron', 'estos son', 'Registros:')


def withheld(steps=None, first=None, second=None, reviews=None, question=LIST_ALL_Q):
    return run_review(steps or listing_steps(),
                      [first or listing_gen(R5_BODY_1), second or listing_gen(R5_BODY_2)],
                      reviews or [review(*R5_ASSERTIONS_1), review(*R5_ASSERTIONS_2)], question=question)


class PartialOutputTests(unittest.TestCase):
    def test_backend_only_partial_output(self):
        result, log, reviewer_calls, generations = withheld()
        self.assertTrue(result.partial_synthesis)
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.insufficiency_causes, ['retrieval_limit', 'synthesis_withheld'])
        self.assertEqual(result.answer, partial_answer(listing_steps(), result.insufficiency_causes))
        self.assertTrue(result.answer.startswith(PARTIAL_SYNTHESIS_OPENING))
        self.assertEqual(result.answer.count('Resultados limitados o no confirmados'), 1)
        self.assertIn(VERIFIED_CAUSE_NOTES['retrieval_limit'], result.answer)
        for fragment in REJECTED_FRAGMENTS:
            self.assertNotIn(fragment, result.answer)
        self.assertEqual((len(reviewer_calls), len(generations)), (2, 2))
        self.assertEqual([c['outcome'] for c in corrections(log)], ['retry', 'partial_synthesis'])

    def test_causes_are_conservative_and_ignore_rejected_operations(self):
        optimistic = gen(R5_BODY_2, ['list_sql'], [op(LIST_ALL_Q, ['list_sql'], False, resolved=True)],
                         sufficient=True, claims=ID_CLAIMS)
        result, _, _, _ = withheld(second=optimistic)
        self.assertTrue(result.partial_synthesis)
        self.assertFalse(result.evidence_sufficient)
        self.assertEqual(result.insufficiency_causes, ['retrieval_limit', 'synthesis_withheld'])

    def test_sources_follow_published_facts_only(self):
        # Resultados con las tablas validadas que añade SQLService.ask.
        listing, count = truncated_listing(), count_result(101)
        listing['validated_tables'] = ['ops.records']
        count['validated_tables'] = ['ops.counts']
        steps = {'list': step('list', 'sql_query', listing, domain='demo'),
                 'count': step('count', 'sql_query', count, domain='demo'),
                 'doc': rag_step()}
        operations = [op('Lista todos los registros', ['list_sql'], True, resolved=False),
                      op('cuántos', ['count_sql'], False), op('umbral', ['doc_rag_1'], False)]
        first = gen(R5_BODY_1, ['list_sql', 'count_sql', 'doc_rag_1'], operations, sufficient=False, claims=ID_CLAIMS)
        second = gen(R5_BODY_2, ['list_sql', 'count_sql', 'doc_rag_1'], operations, sufficient=False, claims=ID_CLAIMS)
        result, log, _, _ = withheld(steps, first, second,
                                     question='Lista todos los registros, cuántos y qué umbral.')
        self.assertTrue(result.partial_synthesis, log)
        # Solo la consulta cuyos hechos se publican; ni el conteo completo ni RAG.
        self.assertEqual([(s.source, s.reference) for s in result.sources], [('postgresql', 'ops.records')])
        fallback = next(json.loads(line.split(' ', 2)[2]) for line in log.splitlines()
                        if line.startswith('[SYNTHESIS FALLBACK]'))
        self.assertEqual(fallback['source_steps'], ['list'])


class NotEligibleTests(unittest.TestCase):
    def test_other_defects_keep_the_validation_error(self):
        cases = {
            'valor sin procedencia': listing_gen(R5_BODY_2, claims=[]),
            'referencia inválida': gen(R5_BODY_2, ['list_sql', 'inventado'],
                                       [op(LIST_ALL_Q, ['list_sql'], True, resolved=False)],
                                       sufficient=False, claims=ID_CLAIMS),
        }
        for name, second in cases.items():
            with self.subTest(name=name):
                result, log, _, _ = withheld(second=second)
                self.assertIsInstance(result, SynthesisEvidenceError)
                self.assertEqual(corrections(log)[-1]['outcome'], 'rejected')
                self.assertNotIn('[SYNTHESIS FALLBACK]', log)

    def test_unlinked_step_is_not_hidden_by_partial_output(self):
        steps = listing_steps()
        steps['extra'] = step('extra', 'sql_query', count_result(2), domain='demo')
        result, log, _, _ = withheld(steps)
        self.assertIsInstance(result, SynthesisEvidenceError)
        self.assertNotIn('[SYNTHESIS FALLBACK]', log)

    def test_reviewer_failure_and_provider_error_are_not_masked(self):
        result, log, _, _ = withheld(reviews=[review(*R5_ASSERTIONS_1), RuntimeError('fallo del revisor')])
        self.assertIsInstance(result, SynthesisEvidenceError)
        self.assertNotIn('[SYNTHESIS FALLBACK]', log)
        error = APIError('fallo del proveedor', httpx.Request('POST', 'https://example.invalid'), body=None)
        service = synth(listing_gen(R5_BODY_1), listing_gen(R5_BODY_2), reviews=[review(*R5_ASSERTIONS_1), error])
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(APIError):
            service.synthesize(question=LIST_ALL_Q, step_results=listing_steps())


class OrchestratorPartialTests(unittest.TestCase):
    def orchestrate(self, scope_id='scope', monday_fails=False):
        orchestrator = OrchestratorService.__new__(OrchestratorService)
        sql = SQLService.__new__(SQLService)
        sql.text_to_sql = Mock(generate=Mock(return_value=SimpleNamespace(
            answerable=True, sql=LISTING_SQL, structured_query=None,
            tables_used=['ops.records'], explanation='Listado.')))
        sql._execute_checked = lambda **kwargs: run_sql([(i,) for i in range(1, 102)], max_rows=100)
        orchestrator.sql_service = sql
        steps = [PlanStep(step_id='step_1', tool='sql_query', domain='demo', query=LIST_ALL_Q,
                          analysis_scope_id=scope_id)]
        catalog = {'demo': {}}
        if monday_fails:
            monday = MondayService.__new__(MondayService)
            monday.get_all_items = Mock(side_effect=RuntimeError('fallo simulado'))
            orchestrator.monday_service = monday
            steps.append(PlanStep(step_id='step_2', tool='monday_search', domain='demo', query='tareas'))
            catalog = {'demo': {'monday': {'board_id': '10'}}}
        ids = [ev('1', 'step_1_sql', 'record_id'), ev('100', 'step_1_sql', 'record_id')]
        operations = [op(LIST_ALL_Q, ['step_1_sql'], True, resolved=False)]
        orchestrator.synthesis_service = synth(
            gen(R5_BODY_1, ['step_1_sql'], operations, sufficient=False, claims=ids),
            gen(R5_BODY_2, ['step_1_sql'], operations, sufficient=False, claims=ids),
            reviews=[review(*R5_ASSERTIONS_1), review(*R5_ASSERTIONS_2)])
        plan = QueryPlan(reasoning='prueba', status='ready', steps=steps)
        with contextlib.redirect_stdout(io.StringIO()):
            return orchestrator._execute_validated_plan(
                question=LIST_ALL_Q, plan=plan, catalog=catalog, validation={'valid': True},
                monday_contexts={}, start_time=time.perf_counter())

    def test_status_error_and_public_contract(self):
        result = self.orchestrate()
        self.assertEqual(result['status'], 'success')
        self.assertFalse(result['evidence_sufficient'])
        self.assertEqual(result['error']['type'], 'partial_synthesis')
        self.assertEqual(result['error']['details'], [{'code': 'retrieval_assertion_in_body'}])
        self.assertTrue(result['answer'].startswith(PARTIAL_SYNTHESIS_OPENING))
        public = QueryResponse.model_validate(result).model_dump()
        self.assertEqual(set(public), set(QueryResponse.model_fields))
        self.assertEqual([s['source'] for s in public['sources']], ['postgresql'])

    def test_tool_failure_is_kept_with_its_details(self):
        result = self.orchestrate(monday_fails=True)
        self.assertEqual(result['error']['type'], 'partial_tool_failure')
        types = [detail.get('type') for detail in result['error']['details']]
        self.assertIn('partial_synthesis', types)
        self.assertGreaterEqual(len(types), 2)
        self.assertIn('Información pendiente', result['answer'])
        self.assertIn('failed_step', result['insufficiency_causes'])
        self.assertFalse(result['context_reliable'])

    def test_continuity_requires_valid_scope_and_verified_sources(self):
        self.assertTrue(self.orchestrate()['context_reliable'])
        self.assertFalse(self.orchestrate(scope_id=None)['context_reliable'])

    def test_rejected_body_never_feeds_the_conversation_summary(self):
        result = self.orchestrate()
        result['analysis_state'] = {'execute_scope_ids': ['scope'], 'scopes': [{
            'scope_id': 'scope', 'domain': 'demo', 'entity': 'ops.records', 'criteria': {
                'population': {'statement': 'Registros.', 'origin': 'user', 'evidence_quote': 'registros'}}}]}
        result['plan']['steps'][0]['analysis_scope_id'] = 'scope'
        captured = []
        cursor = Mock(); cursor.__enter__ = Mock(return_value=cursor); cursor.__exit__ = Mock(return_value=False)
        cursor.execute = Mock(side_effect=lambda sql, params: captured.append(params[1]))
        connection = Mock(); connection.__enter__ = Mock(return_value=connection)
        connection.__exit__ = Mock(return_value=False); connection.cursor = Mock(return_value=cursor)
        with patch.object(context_module, 'get_connection', return_value=connection), \
             patch.object(context_module, 'Jsonb', side_effect=lambda value: value):
            context_module.save_conversation_turn('conv', result)
        payload = captured[0]
        for fragment in REJECTED_FRAGMENTS:
            self.assertNotIn(fragment, json.dumps(payload, ensure_ascii=False))
        self.assertTrue(payload['context_reliable'])
        # La selección continúa, pero las filas recuperadas siguen marcadas como incompletas.
        focus = build_recent_successful_focus([payload])
        population = focus['result_populations'][0]
        self.assertEqual(set(population['criteria']), {'population'})
        self.assertFalse(population['retrieved_rows_complete'])


class PresentationTests(unittest.TestCase):
    def test_frontend_does_not_present_it_as_complete(self):
        # Verificación estática: el frontend muestra answer (que empieza con la
        # apertura fija) y el aviso de evidence_sufficient=false; no muestra
        # error.message en respuestas success.
        app = Path('frontend/src/App.tsx').read_text(encoding='utf-8')
        self.assertIn('message.response.evidence_sufficient === false', app)
        self.assertIn('La evidencia disponible podría ser insuficiente.', app)
        self.assertIn('No se pudo completar la respuesta solicitada', PARTIAL_SYNTHESIS_OPENING)

    def test_fixed_texts_are_general(self):
        for text in (PARTIAL_SYNTHESIS_OPENING, *VERIFIED_CAUSE_NOTES.values()):
            for specific in ('Boreal', 'Atlas', 'factura', 'intento', '100'):
                self.assertNotIn(specific, text)

    def test_fallback_log_has_no_body(self):
        _, log, _, _ = withheld()
        line = next(l for l in log.splitlines() if l.startswith('[SYNTHESIS FALLBACK]'))
        for fragment in REJECTED_FRAGMENTS:
            self.assertNotIn(fragment, line)


if __name__ == '__main__':
    unittest.main(verbosity=2)
