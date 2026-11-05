"""Regresión acumulada: síntesis de un listado filtrado de Monday (D19).

En la ronda real, un filtro literal con varias coincidencias se ejecutó bien,
pero la síntesis se rechazó:
- intento 1: la operación citó el step_id como evidencia y un valor apuntó a
  step_id.result_summary.total_count;
- intento 2: value_claims con cero o varios valores.

La validación no se relaja: step_id nunca es evidencia y cada value_claim
contiene exactamente un valor. Las pruebas comprueban que el contrato indica
cómo citar el resumen del paso y qué es un valor afirmable.

Simulado: tablero de Monday (get_board), catálogo, planner, historial y LLM.
Real: MondayService.search_by_column_filters, resolución de filtros,
orquestador, SynthesisService y /api/query. La referencia del tablero se
calcula aparte, desde el texto de las columnas y no desde los índices que usa
el filtro.
"""
from verificar_filtros_monday import *
from backend.app.services import monday_service as monday_module
from backend.app.services.monday_service import MondayService
from backend.app.services.synthesis_service import SYNTHESIS_SYSTEM_PROMPT

QUESTION = '¿Qué tareas del proyecto tienen prioridad Alta?'
PRIORITY = {'id': 'prio', 'name': 'Prioridad', 'type': 'status', 'labels': [
    {'id': '1', 'name': 'Alta'}, {'id': '2', 'name': 'Media'}, {'id': '3', 'name': 'Baja'}]}
STATE = {'id': 'estado', 'name': 'Estado', 'type': 'status', 'labels': [
    {'id': '0', 'name': 'En curso'}, {'id': '5', 'name': 'Listo'}]}
TASKS = [  # (id, nombre, prioridad, estado)
    ('901', 'Revisión de contratos', 'Alta', 'En curso'),
    ('902', 'Inventario de licencias', 'Media', 'Listo'),
    ('903', 'Plan de pruebas de carga', 'Alta', 'En curso'),
    ('904', 'Actualización de manuales', 'Baja', 'Listo'),
    ('905', 'Migración de usuarios', 'Alta', 'En curso'),
]


def raw_board():
    """Tablero con el formato del conector: settings_str y column_values."""
    def settings(column):
        return json.dumps({'labels': {label['id']: label['name'] for label in column['labels']}})

    def value(column, label_name):
        label = next(label for label in column['labels'] if label['name'] == label_name)
        return {'id': column['id'], 'type': 'status', 'text': label_name,
                'value': json.dumps({'index': int(label['id'])})}

    return {
        'id': '10', 'name': 'Tablero demo', 'description': 'project-domain: demo',
        'columns': [{'id': c['id'], 'title': c['name'], 'type': 'status', 'settings_str': settings(c)}
                    for c in (STATE, PRIORITY)],
        'items_page': {'items': [
            {'id': item_id, 'name': name, 'url': f'https://monday.invalid/pulses/{item_id}',
             'group': {'id': 'g1', 'title': 'Pendientes'},
             'column_values': [value(STATE, state), value(PRIORITY, priority)]}
            for item_id, name, priority, state in TASKS]},
    }


def reference_ids(label_name):
    """Lectura de referencia: texto visible de la columna, sin índices ni label_ids."""
    board = raw_board()
    return sorted(
        item['id'] for item in board['items_page']['items']
        if any(value['id'] == PRIORITY['id'] and value['text'] == label_name
               for value in item['column_values']))


def listing_api(*generations, question=QUESTION):
    """Plan con filtro literal → orquestador → MondayService real → síntesis → API."""
    obj = OrchestratorService.__new__(OrchestratorService)
    plan = plan_with(PlanStep(step_id='step_1', tool='monday_search', domain='demo', query=None,
                              filters=[flt('Prioridad', 'Alta')]))
    ctx = context(columns=(STATE, PRIORITY))
    obj.project_catalog_service = SimpleNamespace(get_catalog=lambda: {'demo': {
        'monday': {'detected': True, 'board_id': '10'}, 'sql': {'configured': False},
        'confluence': {'detected': False}}})
    obj.planner = SimpleNamespace(plan_with_metadata=lambda *a, **k: (plan, {'demo': ctx['technical_metadata']}))
    obj.plan_validator = SimpleNamespace(validate=lambda *a, **k: {'valid': True})
    obj._remember_turn = Mock()
    obj.monday_service = MondayService()
    obj.synthesis_service = synth(*generations)
    semantic = Mock()
    semantic.return_value.get_project_context = Mock(return_value=ctx)
    app = FastAPI()
    app.include_router(router)
    app.state.orchestrator = obj
    output = io.StringIO()
    with patch.object(orch_module, 'load_conversation_context', return_value={'status': 'available', 'turns': []}), \
         patch.object(orch_module, 'MondaySemanticContextService', semantic), \
         patch.object(orch_module, 'create_pending_query', Mock()), \
         patch.object(monday_module, 'get_board', Mock(return_value=raw_board())), \
         contextlib.redirect_stdout(output), \
         TestClient(app, raise_server_exceptions=False) as client:
        response = client.post('/api/query', json={'question': question, 'conversation_id': 'conv-1'})
    return response, obj, output.getvalue()


ALTA_NAMES = [name for _, name, priority, _ in TASKS if priority == 'Alta']
LISTING_IDS = ['step_1_monday_1', 'step_1_monday_2', 'step_1_monday_3']
LISTING_ANSWER = 'Hay 3 tareas con prioridad Alta:\n' + '\n'.join(f'- {name}' for name in ALTA_NAMES)


def listing_generation():
    """Listado válido: los nombres no son valores; el conteo cita el resumen
    del paso a través de una evidencia de ese paso."""
    return gen(LISTING_ANSWER, LISTING_IDS,
               [op('tareas del proyecto tienen prioridad Alta', LISTING_IDS, True)],
               claims=[ev('3', 'step_1_monday_1', 'result_summary.total_count')])


def case3_attempt1():
    """Forma del intento 1 de la ronda real: step_id como evidencia."""
    return gen(LISTING_ANSWER, LISTING_IDS,
               [op('tareas del proyecto tienen prioridad Alta', ['step_1'], True)],
               claims=[ev('3', 'step_1', 'result_summary.total_count')])


def names_as_claims():
    """Patrón del intento 2 de la ronda real: tres claims sin un único valor en
    las posiciones 0-2 y ningún valor de answer sin declarar (el conteo, válido,
    va al final). Los textos reales no se registraron; aquí son nombres.

    Ajuste (D20, declaraciones de palabras): antes eran evidence_value con el
    nombre exacto de su campo, que ahora se admite sin respaldar ningún valor.
    Como los textos reales se desconocen, la reproducción usa la forma que se
    sigue rechazando y que la repetición diagnóstica sí observó
    (question_parameter)."""
    return gen(LISTING_ANSWER, LISTING_IDS,
               [op('tareas del proyecto tienen prioridad Alta', LISTING_IDS, True)],
               claims=[asked(name) for name in ALTA_NAMES]
               + [ev('3', 'step_1_monday_1', 'result_summary.total_count')])


LABEL_ANSWER = 'Las tareas con prioridad Alta son:\n' + '\n'.join(f'- {name}' for name in ALTA_NAMES)


def label_as_parameter(evidence_ids):
    """Patrón confirmado en la repetición diagnóstica: listado sin cifras y la
    etiqueta del filtro declarada como question_parameter (cero valores)."""
    return gen(LABEL_ANSWER, LISTING_IDS,
               [op('tareas del proyecto tienen prioridad Alta', evidence_ids, True)],
               claims=[asked('Alta')])


def corrections(log):
    return [json.loads(line.split(' ', 2)[2]) for line in log.splitlines()
            if line.startswith('[SYNTHESIS CORRECTION]')]


def monday_steps(items=None):
    items = items if items is not None else [
        {'id': item_id, 'name': name, 'status': state, 'url': f'https://monday.invalid/pulses/{item_id}'}
        for item_id, name, priority, state in TASKS if priority == 'Alta']
    return {'step_1': {'step_id': 'step_1', 'tool': 'monday_search', 'domain': 'demo', 'query': None,
                       'status': 'success', 'result': {
                           'board_id': '10', 'project': 'demo', 'count': len(items),
                           'returned_count': len(items), 'truncated': False, 'items': items,
                           'applied_criteria': [{'column': 'Prioridad', 'operator': 'in', 'values': ['Alta']}]}}}


class ListingReproductionTests(unittest.TestCase):
    """Reproducción de los defectos registrados; la validación no se relaja."""

    def test_reproduces_the_logged_rejection_sequence(self):
        service = synth(case3_attempt1(), names_as_claims())
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SynthesisEvidenceError):
            service.synthesize(question=QUESTION, step_results=monday_steps())
        first, second = corrections(output.getvalue())
        self.assertIn({'code': 'operation_unknown_evidence', 'refs': ['operations[0]', 'step_1']},
                      first['defects'])
        self.assertIn({'code': 'reference_invalid',
                       'refs': ['value_claims[0]', 'step_1.result_summary.total_count']}, first['defects'])
        self.assertEqual(second['outcome'], 'rejected')
        self.assertEqual([d['code'] for d in second['defects']], ['claim_not_single_value'] * 3)

    def test_reproduces_the_diagnostic_rejection_sequence(self):
        service = synth(label_as_parameter(['step_1']), label_as_parameter(LISTING_IDS))
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SynthesisEvidenceError):
            service.synthesize(question=QUESTION, step_results=monday_steps())
        first, second = corrections(output.getvalue())
        self.assertEqual(first['defects'], [
            {'code': 'operation_unknown_evidence', 'refs': ['operations[0]', 'step_1']},
            {'code': 'uncovered_step', 'refs': ['step_1']},
            {'code': 'claim_not_single_value', 'refs': ['value_claims[0]']}])
        self.assertEqual((second['outcome'], second['defects']),
                         ('rejected', [{'code': 'claim_not_single_value', 'refs': ['value_claims[0]']}]))

    def test_step_id_is_never_accepted_as_evidence(self):
        service = synth(case3_attempt1(), case3_attempt1())
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SynthesisEvidenceError):
            service.synthesize(question=QUESTION, step_results=monday_steps())

    def test_claims_without_exactly_one_value_are_still_rejected(self):
        # Ajuste (D20): el nombre cita otro elemento (no coincide con su campo);
        # el nombre exacto de su propio campo ya no se rechaza.
        for text in ('Revisión de contratos', '3 de 5'):
            bad = gen(LISTING_ANSWER, LISTING_IDS,
                      [op('tareas del proyecto tienen prioridad Alta', LISTING_IDS, True)],
                      claims=[ev('3', 'step_1_monday_1', 'result_summary.total_count'),
                              ev(text, 'step_1_monday_2', 'name')])
            service = synth(bad, bad)
            with self.subTest(text=text), contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaises(SynthesisEvidenceError):
                service.synthesize(question=QUESTION, step_results=monday_steps())


class ListingContractTests(unittest.TestCase):
    """El formato distingue el resumen del paso de las evidencias citables."""

    def test_monday_summary_lists_the_evidence_that_cites_it(self):
        service = SynthesisService.__new__(SynthesisService)
        with contextlib.redirect_stdout(io.StringIO()):
            serialized, index = service._build_evidence(monday_steps())
        public = json.loads(serialized)
        summaries = [item for item in public if 'result_summary' in item and 'evidence_id' not in item]
        self.assertEqual(len(summaries), 1)
        summary = summaries[0]
        # El resumen del paso no es citable por sí mismo: declara con qué
        # evidence_id se citan sus campos.
        self.assertEqual(summary['evidencias_citables'], LISTING_IDS)
        self.assertNotIn('evidence_id', summary)
        self.assertEqual(sorted(index), LISTING_IDS)

    def test_empty_monday_summary_points_to_the_empty_evidence(self):
        service = SynthesisService.__new__(SynthesisService)
        with contextlib.redirect_stdout(io.StringIO()):
            serialized, _ = service._build_evidence(monday_steps(items=[]))
        summary = next(item for item in json.loads(serialized)
                       if 'result_summary' in item and 'evidence_id' not in item)
        self.assertEqual(summary['evidencias_citables'], ['step_1_monday_empty'])

    def test_summary_is_cited_through_any_evidence_of_its_step(self):
        for evidence_id in LISTING_IDS:
            generation = gen(LISTING_ANSWER, LISTING_IDS,
                             [op('tareas del proyecto tienen prioridad Alta', LISTING_IDS, True)],
                             claims=[ev('3', evidence_id, 'result_summary.total_count')])
            with self.subTest(evidence_id=evidence_id):
                result, service, _ = run(QUESTION, monday_steps(), generation)
                self.assertEqual(len(generation_calls(service)), 1)
                self.assertTrue(result.evidence_sufficient)

    def test_correction_maps_each_step_to_its_citable_evidence(self):
        result, service, _ = run(QUESTION, monday_steps(), case3_attempt1(), listing_generation())
        correction = generation_calls(service)[1]['input'].split('CORRECCIÓN DE REFERENCIAS:\n', 1)[1]
        payload = json.loads(correction.split('\n', 1)[0])
        self.assertEqual(payload['step_evidence_ids'], {'step_1': LISTING_IDS})
        self.assertTrue(result.evidence_sufficient)

    def test_claim_granularity_issue_reports_how_many_values_were_found(self):
        bad = gen(LISTING_ANSWER, LISTING_IDS,
                  [op('tareas del proyecto tienen prioridad Alta', LISTING_IDS, True)],
                  # Ajuste (D20): el nombre cita otro elemento, así que no coincide.
                  claims=[ev('3', 'step_1_monday_1', 'result_summary.total_count'),
                          ev('Revisión de contratos', 'step_1_monday_2', 'name'),
                          ev('3 de 5', 'step_1_monday_1', 'name')])
        _, service, _ = run(QUESTION, monday_steps(), bad, listing_generation())
        correction = generation_calls(service)[1]['input'].split('CORRECCIÓN DE REFERENCIAS:\n', 1)[1]
        payload = json.loads(correction.split('\n', 1)[0])
        # Granularidad calculada con el mismo extractor que valida; el claim
        # válido no aparece.
        self.assertEqual(payload['value_claim_granularity'], [
            {'claim': 'value_claims[1]', 'text': 'Revisión de contratos', 'values_found': 0},
            {'claim': 'value_claims[2]', 'text': '3 de 5', 'values_found': 2}])
        self.assertIn('values_found=0', correction)
        self.assertEqual(len(payload['value_claim_issues']), 2)

    def test_correction_without_granularity_defects_omits_the_key(self):
        _, service, _ = run(QUESTION, monday_steps(), case3_attempt1(), listing_generation())
        correction = generation_calls(service)[1]['input'].split('CORRECCIÓN DE REFERENCIAS:\n', 1)[1]
        self.assertNotIn('value_claim_granularity', json.loads(correction.split('\n', 1)[0]))

    def test_prompt_defines_claimable_values_like_the_backend(self):
        prompt = SYNTHESIS_SYSTEM_PROMPT
        # Un nombre, estado o etiqueta no es un valor afirmable; el resumen del
        # paso se cita mediante sus evidencias.
        self.assertIn('evidencias_citables', prompt)
        self.assertRegex(prompt, r'(?s)value_claims.*nombres.*no se declaran')


class MondayListingApiTests(unittest.TestCase):
    """Plan → filtro literal real → síntesis → /api/query."""

    def test_literal_filter_with_several_matches_returns_the_listing(self):
        response, obj, _ = listing_api(listing_generation())
        body = response.json()
        self.assertEqual((response.status_code, body['status']), (200, 'success'), response.text)
        returned = sorted(source['metadata']['item_id'] for source in body['sources'])
        # Mismas tareas que la lectura de referencia, no solo el mismo número.
        self.assertEqual(returned, reference_ids('Alta'))
        self.assertEqual(returned, ['901', '903', '905'])
        self.assertTrue(set(returned).isdisjoint(reference_ids('Media') + reference_ids('Baja')))
        for name in ALTA_NAMES:
            self.assertIn(name, body['answer'])
        self.assertEqual(len(generation_calls(obj.synthesis_service)), 1)
        self.assertTrue(body['evidence_sufficient'])

    def test_wrong_reference_is_corrected_with_real_evidence(self):
        response, obj, log = listing_api(case3_attempt1(), listing_generation())
        body = response.json()
        self.assertEqual(body['status'], 'success', response.text)
        first, second = corrections(log)
        self.assertEqual((first['outcome'], second['outcome']), ('retry', 'corrected'))
        correction = generation_calls(obj.synthesis_service)[1]['input']
        self.assertIn('"step_evidence_ids": {"step_1": ["step_1_monday_1", "step_1_monday_2", "step_1_monday_3"]}',
                      correction)
        self.assertEqual(sorted(s['metadata']['item_id'] for s in body['sources']), reference_ids('Alta'))

    def test_valid_claim_granularity_needs_no_correction(self):
        # Solo el conteo es un valor; los nombres se respaldan con
        # used_evidence_ids y no se declaran como valores.
        response, obj, log = listing_api(listing_generation())
        self.assertEqual(response.json()['status'], 'success', response.text)
        self.assertEqual(corrections(log), [])

    def test_diagnosed_label_claim_is_corrected_by_removing_it(self):
        corrected = gen(LABEL_ANSWER, LISTING_IDS,
                        [op('tareas del proyecto tienen prioridad Alta', LISTING_IDS, True)])
        response, obj, log = listing_api(label_as_parameter(['step_1']), corrected)
        body = response.json()
        self.assertEqual(body['status'], 'success', response.text)
        self.assertEqual([c['outcome'] for c in corrections(log)], ['retry', 'corrected'])
        correction = generation_calls(obj.synthesis_service)[1]['input'].split('CORRECCIÓN DE REFERENCIAS:\n', 1)[1]
        payload = json.loads(correction.split('\n', 1)[0])
        self.assertEqual(payload['value_claim_granularity'],
                         [{'claim': 'value_claims[0]', 'text': 'Alta', 'values_found': 0}])
        self.assertEqual(payload['step_evidence_ids'], {'step_1': LISTING_IDS})
        for name in ALTA_NAMES:
            self.assertIn(name, body['answer'])
        self.assertEqual(sorted(s['metadata']['item_id'] for s in body['sources']), reference_ids('Alta'))

    def test_names_as_claims_still_fail_after_the_single_correction(self):
        response, _, _ = listing_api(case3_attempt1(), names_as_claims())
        body = response.json()
        self.assertEqual((body['status'], body['error']['type']), ('failed', 'synthesis_validation_error'))


class BackedValuePreservationTests(unittest.TestCase):
    """Nombres, fechas, identificadores y conteos respaldados llegan intactos.

    Recorrido de SynthesisService.synthesize con append_scope (sin el
    orquestador): la evidencia pública de Monday no expone fechas ni
    identificadores, así que esos valores proceden de un paso SQL.
    """

    def test_backed_values_are_published_unchanged(self):
        steps = monday_steps()
        steps['step_2'] = {'step_id': 'step_2', 'tool': 'sql_query', 'domain': 'demo', 'status': 'success',
                           'result': {'generated_sql': 'SELECT code, due_date FROM demo.contracts',
                                      'rows': [{'code': 'CT-2041', 'due_date': '2026-11-30'}],
                                      'row_count': 1, 'returned_row_count': 1, 'total_row_count': 1,
                                      'truncated': False}}
        question = QUESTION + ' ¿Qué contrato vence y cuándo?'
        answer = (LISTING_ANSWER + '\n\nEl contrato CT-2041 vence el 2026-11-30.')
        generation = gen(answer, LISTING_IDS + ['step_2_sql'],
                         [op('tareas del proyecto tienen prioridad Alta', LISTING_IDS, True),
                          op('¿Qué contrato vence y cuándo?', ['step_2_sql'], False)],
                         claims=[ev('3', 'step_1_monday_2', 'result_summary.total_count'),
                                 ev('CT-2041', 'step_2_sql', 'code'),
                                 ev('2026-11-30', 'step_2_sql', 'due_date')])
        result, service, _ = run(question, steps, generation)
        self.assertEqual(len(generation_calls(service)), 1)
        for value in ALTA_NAMES + ['3 tareas', 'CT-2041', '2026-11-30']:
            self.assertIn(value, result.answer)
        self.assertTrue(result.answer.startswith(answer))
        self.assertEqual({s.metadata.get('item_id') for s in result.sources if s.source == 'monday'},
                         {'901', '903', '905'})

    def test_count_backed_by_an_unrelated_field_is_still_rejected(self):
        steps = monday_steps()
        bad = gen(LISTING_ANSWER, LISTING_IDS,
                  [op('tareas del proyecto tienen prioridad Alta', LISTING_IDS, True)],
                  claims=[ev('3', 'step_1_monday_1', 'id')])
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SynthesisEvidenceError):
            synth(bad, bad).synthesize(question=QUESTION, step_results=steps)


if __name__ == '__main__':
    unittest.main(verbosity=2)
