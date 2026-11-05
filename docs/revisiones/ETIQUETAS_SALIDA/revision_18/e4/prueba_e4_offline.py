"""Pruebas de E4 SIN red ni LLM: autorización, congelación, paradas previas, historial en memoria con el contrato
de producción, orden y dependencia de los casos, parada por límite y cada evaluador en positivo y negativo.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('comprobar_e4', HERE / 'comprobar_e4.py')
e4 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e4)
BASE = json.loads((e4.BASE_FROZEN / 'indice.json').read_text(encoding='utf-8'))
REFS = {'C1_sql_atlas': {'count': 12}, 'C2_sql_boreal': {'count': 101},
        'C3_monday_filtro': {'board_id': '1', 'board_item_count': 5, 'matching_item_ids': ['a', 'b', 'c']},
        'C4_rag_general': {'chunks': 3, 'chunks_domain_null': 3, 'versions': [2, 2]},
        'C5a_seguimiento_listado': {'rows': [[f'F-{i}', 'PROCESSED'] for i in range(1, 19)]},
        'C5b_seguimiento_total': {'count': 18}}


def fetch(versions=None):
    pages = {p['page_id']: p['version'] for p in BASE['pages']} | (versions or {})
    return lambda page_id: {'version': {'number': pages[page_id]}}


def case(case_id):
    return next(c for c in e4.CASES if c['id'] == case_id)


def guard(records=()):
    return SimpleNamespace(records=list(records))


def step(tool, domain, result, status='success'):
    return {'tool': tool, 'domain': domain, 'status': status, 'result': result}


def response(steps, answer, sources=(), status='success'):
    return {'status': status, 'answer': answer, 'error': None, 'sources': list(sources),
            'steps': {f's{i}': s for i, s in enumerate(steps, 1)}}


def result(resp, error=None, pending=()):
    return {'response': resp, 'error': error, 'pending': list(pending), 'log': ''}


class FakeOrchestrator:
    """Recorre el historial con las funciones de producción y responde según la pregunta, sin LLM."""
    answers = {}

    def ask(self, question, conversation_id=None):
        import backend.app.services.orchestrator_service as om
        context = om.load_conversation_context(conversation_id)
        resp = copy.deepcopy(self.answers.get(question)) or response([], '')
        resp['question'], resp['history_turns'] = question, len(context['turns'])
        om.save_conversation_turn(conversation_id, resp)
        return resp


def good_answers():
    sql = lambda rows: {'generated_sql': 'SELECT 1', 'rows': rows}
    listing = [{'invoice_number': f'F-{i}', 'status': 'PROCESSED'} for i in range(1, 6)]
    return {
        case('C1_sql_atlas')['question']: response([step('sql_query', 'atlas', sql([{'count': 12}]))], 'Hay 12 facturas.'),
        case('C2_sql_boreal')['question']: response([step('sql_query', 'boreal', sql([{'count': 101}]))], 'Hay 101.'),
        case('C3_monday_filtro')['question']: response(
            [step('monday_search', 'boreal', {'filters': [{'column_id': 'x'}], 'truncated': False, 'items': []})], 'Tres tareas.',
            [{'source': 'monday', 'metadata': {'item_id': i}} for i in 'abc']),
        case('C4_rag_general')['question']: response(
            [step('rag_search', None, [{'page_id': '589825', 'text': 'x'}])], 'Funcional, Técnica, Acceso y Datos.',
            [{'source': 'confluence', 'title': 'Procedimiento general de soporte'}]),
        case('C5a_seguimiento_listado')['question']: response(
            [step('sql_query', 'atlas', sql(listing))], ' '.join(f'F-{i} PROCESSED' for i in range(1, 6))),
        case('C5b_seguimiento_total')['question']: response([step('sql_query', 'atlas', sql([{'count': 18}]))], '18 en total.'),
    }


class E4FreezeAndStopTests(unittest.TestCase):

    def frozen(self, refs=REFS):
        out = Path(tempfile.mkdtemp()) / 'congelado'
        return out, e4.congelar(out, references=lambda: copy.deepcopy(refs))

    def test_freeze_pins_code_pages_cases_and_references(self):
        out, index = self.frozen()
        self.assertEqual(index['pages'], BASE['pages'])
        self.assertEqual([c['id'] for c in index['cases']], [c['id'] for c in e4.CASES])
        self.assertEqual(index['references'], REFS)
        self.assertEqual(index['limits'], {'max_calls_total': 60, 'max_calls_case': 15, 'budget_usd': 1.50})
        self.assertEqual(index['models_env'], e4.e3.ENV)
        self.assertIn('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/comprobar_e4.py', index['code'])

    def test_unusable_references_refuse_the_freeze(self):
        for change, message in (({'C4_rag_general': {'chunks': 3, 'chunks_domain_null': 1, 'versions': [2, 2]}}, 'general'),
                                ({'C3_monday_filtro': {**REFS['C3_monday_filtro'], 'matching_item_ids': []}}, 'Monday'),
                                ({'C5a_seguimiento_listado': {'rows': [['F-1', 'PROCESSED']]}}, 'menos de 5')):
            with self.subTest(message), self.assertRaisesRegex(SystemExit, message):
                self.frozen({**REFS, **change})

    def test_stops_before_any_call(self):
        frozen, _ = self.frozen()
        page = BASE['pages'][0]
        for kwargs, message in (({'fetch': fetch({page['page_id']: page['version'] + 1}), 'references': lambda: REFS}, 'Confluence'),
                                ({'fetch': fetch(), 'references': lambda: {**REFS, 'C1_sql_atlas': {'count': 13}}}, 'referencias cambiaron')):
            with self.subTest(message), self.assertRaisesRegex(SystemExit, message):
                e4.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, orchestrator_factory=FakeOrchestrator, **kwargs)
        original = e4.code_version
        try:
            e4.code_version = lambda: dict(original(), **{'backend/app/x.py': '0'})
            with self.assertRaisesRegex(SystemExit, 'código cambió'):
                e4.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, fetch=fetch(), references=lambda: REFS)
        finally:
            e4.code_version = original


class E4RunTests(unittest.TestCase):

    def run_all(self, answers):
        frozen = Path(tempfile.mkdtemp()) / 'congelado'
        e4.congelar(frozen, references=lambda: copy.deepcopy(REFS))
        FakeOrchestrator.answers = answers
        out = Path(tempfile.mkdtemp()) / 's'
        return out, e4.ejecutar(out, frozen, fetch=fetch(), references=lambda: copy.deepcopy(REFS),
                                orchestrator_factory=FakeOrchestrator)

    def test_all_cases_pass_with_correct_answers_and_history_stays_in_memory(self):
        out, summary = self.run_all(good_answers())
        failing = {c: d.get('checks') for c, d in summary['cases'].items() if not d.get('passes')}
        self.assertTrue(summary['passes'], failing)
        self.assertEqual(sorted(p.name for p in out.iterdir()), sorted([c['id'] for c in e4.CASES] + ['resumen.json']))
        # Historial: seis turnos guardados en memoria; el seguimiento cargó el turno anterior de su conversación.
        self.assertEqual(summary['history_rows_in_memory'], 6)
        self.assertEqual(summary['cases']['C5b_seguimiento_total']['history_loads'][-1]['turns'], 1)
        self.assertEqual(summary['cases']['C1_sql_atlas']['history_loads'][-1]['turns'], 0)

    def test_follow_up_is_skipped_when_its_first_turn_fails(self):
        answers = good_answers()
        answers[case('C5a_seguimiento_listado')['question']]['answer'] = ''
        _, summary = self.run_all(answers)
        self.assertFalse(summary['cases']['C5a_seguimiento_listado']['passes'])
        self.assertIn('no pasa', summary['cases']['C5b_seguimiento_total']['skipped'])
        self.assertTrue(summary['cases']['C4_rag_general']['passes'])  # los casos independientes se ejecutan

    def test_a_harness_limit_stops_the_remaining_cases(self):
        class Limited(FakeOrchestrator):
            def ask(self, question, conversation_id=None):
                if question == case('C2_sql_boreal')['question']:
                    raise e4.e3.E3Limit('presupuesto')
                return super().ask(question, conversation_id)
        frozen = Path(tempfile.mkdtemp()) / 'congelado'
        e4.congelar(frozen, references=lambda: copy.deepcopy(REFS))
        FakeOrchestrator.answers = good_answers()
        summary = e4.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, fetch=fetch(), references=lambda: copy.deepcopy(REFS),
                              orchestrator_factory=Limited)
        self.assertTrue(summary['cases']['C1_sql_atlas']['passes'])
        self.assertFalse(summary['cases']['C2_sql_boreal']['passes'])
        for later in ('C3_monday_filtro', 'C4_rag_general', 'C5a_seguimiento_listado', 'C5b_seguimiento_total'):
            self.assertIn('límite del arnés', summary['cases'][later]['skipped'])

    def test_one_execution_only(self):
        out, _ = self.run_all(good_answers())
        with self.assertRaisesRegex(SystemExit, 'una sola ejecución'):
            e4.ejecutar(out, out, fetch=fetch())


class E4EvaluationTests(unittest.TestCase):

    def check(self, case_id, resp, records=(), pending=(), error=None):
        return e4.evaluate(case(case_id), result(resp, error, pending), REFS[case_id], guard(records))

    def test_each_evaluator_accepts_the_expected_result(self):
        for case_id, resp in zip([c['id'] for c in e4.CASES], good_answers().values()):
            with self.subTest(case_id):
                checks = self.check(case_id, resp)
                self.assertTrue(all(checks.values()), checks)

    def test_each_evaluator_rejects_a_wrong_result(self):
        answers = list(good_answers().values())
        wrong = {
            'C1_sql_atlas': lambda r: r['steps']['s1']['result'].update(rows=[{'count': 11}]),
            'C2_sql_boreal': lambda r: r['steps']['s1'].update(domain='atlas'),
            'C3_monday_filtro': lambda r: r['sources'].pop(),
            'C4_rag_general': lambda r: r.update(answer='Funcional y Técnica.'),
            'C5a_seguimiento_listado': lambda r: r['steps']['s1']['result']['rows'][0].update(status='REJECTED'),
            'C5b_seguimiento_total': lambda r: r.update(answer='Hay muchas.'),
        }
        for (case_id, mutate), resp in zip(wrong.items(), answers):
            with self.subTest(case_id):
                resp = copy.deepcopy(resp)
                mutate(resp)
                self.assertFalse(all(self.check(case_id, resp).values()))

    def test_common_criteria(self):
        resp = good_answers()[case('C1_sql_atlas')['question']]
        for kwargs, key in (({'records': [{'format': 'DocumentaryRuleReview'}]}, 'sin_llamadas_documentales'),
                            ({'pending': [['plan']]}, 'sin_consulta_pendiente'),
                            ({'error': 'E3Limit: x'}, 'sin_error')):
            with self.subTest(key):
                self.assertFalse(self.check('C1_sql_atlas', resp, **kwargs)[key])
        failed = copy.deepcopy(resp)
        failed['steps']['s1']['status'] = 'failed'
        self.assertFalse(self.check('C1_sql_atlas', failed)['sin_paso_fallido'])
        lexical = copy.deepcopy(good_answers()[case('C3_monday_filtro')['question']])
        lexical['steps']['s1']['result'] = {'filters': {'project': 'boreal'}, 'text_search': 'alta', 'truncated': False}
        self.assertFalse(self.check('C3_monday_filtro', lexical)['filtro_por_columna'])


class E4AuthorizationTests(unittest.TestCase):

    def test_refuses_without_authorization(self):
        for args in (['congelar', 'x'], ['ejecutar', 'x', 'y'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'comprobar_e4.py'), *args],
                                  capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
