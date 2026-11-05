"""Pruebas de E3 SIN red ni LLM: guarda de llamadas (dos modelos), almacén documental en memoria con el contrato
de producción, congelación, aislamiento de escrituras, parada de E3b y evaluación de E3b. El recorrido completo
real no se puede simular sin LLM: su comportamiento ante un rechazo está en reproducir_rechazo_13.py.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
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

import backend.app.services.documentary_rule_service as drs  # noqa: E402
from backend.app.services.confluence_structure_service import structure_from_storage  # noqa: E402

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('comprobar_e3', HERE / 'comprobar_e3.py')
e3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e3)
V6_HTML = (HERE.parent / 'e1' / 'repeticion_1' / 'congelado' / 'v6.html').read_text(encoding='utf-8')
PAGES = [{'page_id': '524330', 'version': 6, 'title': 'Cobalto - Gestión de SLA'},
         {'page_id': '900', 'version': 2, 'title': 'Otra'}]


def fake_fetch(versions=None):
    html = {'524330': V6_HTML, '900': '<p>Texto de otra página.</p>'}
    return lambda page_id: {'version': {'number': (versions or {}).get(page_id, {'524330': 6, '900': 2}[page_id])},
                            'body': {'storage': {'value': html[page_id]}}}


class FakeResponses:
    """Sustituye a openai.resources.responses.Responses.parse original: devuelve uso fijo."""

    def __init__(self):
        self.sent = []

    def __call__(self, client_self, *args, **kwargs):
        self.sent.append(kwargs)
        usage = SimpleNamespace(input_tokens=1000, output_tokens=500, input_tokens_details=SimpleNamespace(cached_tokens=0),
                                output_tokens_details=SimpleNamespace(reasoning_tokens=0))
        return SimpleNamespace(output_parsed=None, usage=usage, model=kwargs.get('model'), status='completed',
                               incomplete_details=None)


def client():
    return SimpleNamespace(_client=SimpleNamespace(max_retries=2, base_url='https://api.openai.com/v1/'))


class E3GuardTests(unittest.TestCase):

    def guard(self, **limits):
        out = Path(tempfile.mkdtemp())
        return e3.Guard(out, **({'max_calls': 3, 'budget_usd': 2.00} | limits)), FakeResponses()

    def test_prices_limits_and_output_cap_per_model(self):
        guard, original = self.guard()
        c = client()
        guard.parse(original, c, model='gpt-5.4-mini', input=[{'role': 'user', 'content': 'x'}])
        guard.parse(original, c, model='gpt-6.1-sol', reasoning={'effort': 'medium'}, input=[])
        self.assertNotIn('max_output_tokens', original.sent[0])  # producción no limita mini
        self.assertEqual(original.sent[1]['max_output_tokens'], 32_000)
        self.assertEqual(c._client.max_retries, 0)
        self.assertAlmostEqual(guard.cost, (1000 * 0.75 + 500 * 4.50) / 1e6 + (1000 * 5.00 + 500 * 10.00) / 1e6, places=9)
        for kwargs, message in (({'model': 'gpt-6.1-sol', 'reasoning': {'effort': 'low'}}, 'esfuerzo'),
                                ({'model': 'otro-modelo'}, 'sin tarifa')):
            with self.subTest(message), self.assertRaisesRegex(e3.E3Limit, message):
                guard.parse(original, c, input=[], **kwargs)
        guard.parse(original, c, model='gpt-5.4-mini', input=[])
        with self.assertRaisesRegex(e3.E3Limit, 'límite de llamadas'):
            guard.parse(original, c, model='gpt-5.4-mini', input=[])

    def test_budget_uses_the_worst_case_before_calling(self):
        guard, original = self.guard(budget_usd=0.30)
        with self.assertRaisesRegex(e3.E3Limit, 'presupuesto'):  # mini: 128 000 de salida a 4,50 = 0,576
            guard.parse(original, client(), model='gpt-5.4-mini', input=[])
        self.assertEqual(original.sent, [])

    def test_installed_guard_covers_every_parse_and_blocks_create(self):
        from openai.resources.responses import Responses
        guard, _ = self.guard()
        before = Responses.parse
        with guard.installed():
            self.assertIsNot(Responses.parse, before)
            with self.assertRaisesRegex(e3.E3Limit, 'responses.create'):
                Responses.create(SimpleNamespace(), model='gpt-5.4-mini', input=[])
        self.assertIs(Responses.parse, before)


class E3StoreAndFreezeTests(unittest.TestCase):

    def test_memory_store_has_the_production_contract(self):
        v6 = structure_from_storage(V6_HTML, '524330', 6)
        store = e3.MemoryStore([v6])
        found = drs.structures_for_fragments([{'page_id': '524330', 'version': 6}], store)
        self.assertEqual(found, [v6])
        with self.assertRaises(drs.DocumentaryVersionMismatch):
            drs.structures_for_fragments([{'page_id': '524330', 'version': 5}], store)
        key = drs.rules_key(v6, 'gpt-6.1-sol')
        self.assertIsNone(store.get(key))  # sin reglas preparadas: producción extrae
        store.save(key, {'rules': []})
        self.assertEqual(store.get(key), {'rules': []})

    def test_freeze_pins_pages_and_refuses_a_changed_version(self):
        out = Path(tempfile.mkdtemp()) / 'congelado'
        index = e3.congelar(out, fetch=fake_fetch(), pages=PAGES, plain=[['OPEN', 2]])
        self.assertEqual([p['page_id'] for p in index['pages']], ['524330', '900'])
        self.assertEqual(len(e3.frozen_structures(out, index)), 2)
        self.assertEqual(index['questions']['e3b'], e3.QUESTION_PLAIN)
        with self.assertRaisesRegex(SystemExit, 'versión 7'):
            e3.congelar(Path(tempfile.mkdtemp()) / 'c', fetch=fake_fetch({'524330': 7}), pages=PAGES, plain=[])

    def test_run_refuses_changed_confluence_or_code_and_isolates_writes(self):
        frozen = Path(tempfile.mkdtemp()) / 'congelado'
        e3.congelar(frozen, fetch=fake_fetch(), pages=PAGES, plain=[['OPEN', 2]])
        with self.assertRaisesRegex(SystemExit, 'versión 3'):
            e3.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, fetch=fake_fetch({'900': 3}))
        import backend.app.services.orchestrator_service as om

        class FakeOrchestrator:
            def ask(self, question, conversation_id=None):
                om.save_conversation_turn(conversation_id, {'x': 1})
                om.create_pending_query(plan={}, question=question)
                raise RuntimeError('sin LLM en la prueba')
        summary = e3.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, fetch=fake_fetch(),
                              orchestrator_factory=FakeOrchestrator)
        self.assertFalse(summary['e3a']['passes'])
        self.assertEqual(len(summary['e3a']['captured_in_memory']['turns']), 1)
        self.assertEqual(len(summary['e3a']['captured_in_memory']['pending']), 1)
        self.assertIn('no ejecutada', summary['e3b']['skipped'])
        self.assertIsNot(om.save_conversation_turn.__module__, __name__)  # restaurado tras la ejecución
        changed = dict(e3.code_version(), **{'backend/app/x.py': '0'})
        original = e3.code_version
        try:
            e3.code_version = lambda: changed
            with self.assertRaisesRegex(SystemExit, 'código cambió'):
                e3.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, fetch=fake_fetch())
        finally:
            e3.code_version = original


class E3EvaluationTests(unittest.TestCase):

    def response(self, rows, answer):
        return {'status': 'success', 'answer': answer,
                'steps': {'s1': {'tool': 'sql_query', 'status': 'success', 'result': {'generated_sql': 'SELECT 1', 'rows': rows}}}}

    def test_plain_question_needs_the_reference_rows_and_no_documentary_call(self):
        guard = SimpleNamespace(records=[{'model': 'gpt-5.4-mini', 'format': 'QueryPlan'},
                                         {'model': 'gpt-6.1-sol', 'format': 'RelatedSQLGenerationResult'}])  # Sol genera SQL
        rows = [{'status': 'CLOSED', 'casos': 5}, {'status': 'OPEN', 'casos': 2}]
        result = {'response': self.response(rows, 'CLOSED: 5 casos; OPEN: 2 casos.'), 'error': None}
        checks, _ = e3.evaluate_e3b(result, [['CLOSED', 5], ['OPEN', 2]], guard)
        self.assertTrue(all(checks.values()), checks)
        checks, _ = e3.evaluate_e3b(result, [['CLOSED', 5], ['OPEN', 3]], guard)
        self.assertFalse(checks['resultado_igual_referencia'])
        checks, _ = e3.evaluate_e3b(result, [['CLOSED', 5], ['OPEN', 2]],
                                    SimpleNamespace(records=[{'model': 'gpt-6.1-sol', 'format': 'DocumentaryRuleReview'}]))
        self.assertFalse(checks['sin_llamadas_documentales'])

    def test_sol_generates_sql_and_documentary_stages_are_configured(self):
        self.assertEqual((e3.ENV['SQL_GENERATION_MODEL'], e3.ENV['SQL_GENERATION_EFFORT']), ('gpt-6.1-sol', 'medium'))
        self.assertEqual((e3.ENV['DOCUMENTARY_CHECK_MODEL'], e3.ENV['DOCUMENTARY_EXTRACTION_MODEL']), ('gpt-6.1-sol',) * 2)

    def test_refuses_without_authorization(self):
        for args in (['congelar', 'x'], ['ejecutar', 'x', 'y'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'comprobar_e3.py'), *args],
                                  capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
