"""Pruebas de la secuencia C5a → C5b SIN red ni LLM: congelación offline desde la de E4, paradas previas, una sola
conversación con el historial en memoria, C5b solo si C5a pasa, una sola ejecución y autorización.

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

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


c5 = load('repetir_c5', HERE / 'repetir_c5.py')
e4tests = load('prueba_e4_offline', HERE.parent / 'prueba_e4_offline.py')
E4_INDEX = json.loads((c5.BASE_FROZEN / 'indice.json').read_text(encoding='utf-8'))
REFS = {k: E4_INDEX['references'][k] for k in c5.SEQUENCE}


def fetch(versions=None):
    pages = {p['page_id']: p['version'] for p in E4_INDEX['pages']} | (versions or {})
    return lambda page_id: {'version': {'number': pages[page_id]}}


class SequenceOrchestrator(e4tests.FakeOrchestrator):
    seen = []
    environments = []

    def ask(self, question, conversation_id=None):
        SequenceOrchestrator.seen.append(conversation_id)
        SequenceOrchestrator.environments.append({k: os.environ.get(k) for k in (
            'SYNTHESIS_MODEL', 'SYNTHESIS_EFFORT', 'SQL_GENERATION_MODEL', 'SQL_GENERATION_EFFORT')})
        return super().ask(question, conversation_id)


def answers(fail_first=False):
    rows = REFS['C5a_seguimiento_listado']['rows'][:5]
    sql = lambda r: {'generated_sql': 'SELECT 1', 'rows': r}
    first = e4tests.response([e4tests.step('sql_query', 'atlas', sql([{'invoice_number': n, 'status': s} for n, s in rows]))],
                             '' if fail_first else ' '.join(f'{n} {s}' for n, s in rows))
    total = REFS['C5b_seguimiento_total']['count']
    second = e4tests.response([e4tests.step('sql_query', 'atlas', sql([{'count': total}]))], f'{total} en total.')
    return {c5.CASES[0]['question']: first, c5.CASES[1]['question']: second}


class C5SequenceTests(unittest.TestCase):

    def frozen(self):
        out = Path(tempfile.mkdtemp()) / 'congelado'
        return out, c5.congelar(out)

    def run_sequence(self, fail_first=False):
        frozen, _ = self.frozen()
        e4tests.FakeOrchestrator.answers = answers(fail_first)
        SequenceOrchestrator.seen, SequenceOrchestrator.environments = [], []
        out = Path(tempfile.mkdtemp()) / 's'
        return out, c5.ejecutar(out, frozen, fetch=fetch(), references=lambda: copy.deepcopy(REFS),
                                orchestrator_factory=SequenceOrchestrator)

    def test_freeze_is_offline_and_keeps_the_e4_references(self):
        _, index = self.frozen()
        self.assertEqual([c['id'] for c in index['cases']], c5.SEQUENCE)
        self.assertEqual(index['references'], REFS)
        self.assertEqual(REFS['C5b_seguimiento_total'], {'count': 18})
        self.assertEqual(index['limits'], {'max_calls_total': 30, 'max_calls_case': 15, 'budget_usd': 1.00})
        # Ajuste justificado (síntesis configurable): el entorno de modelos es el de E3 más Sol medium en la síntesis.
        self.assertEqual(index['models_env'], {**c5.e4.e3.ENV, 'SYNTHESIS_MODEL': 'gpt-6.1-sol',
                                               'SYNTHESIS_EFFORT': 'medium'})
        self.assertIn('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/seguimiento_c5b/repetir_c5.py', index['code'])

    def test_both_turns_share_one_conversation_and_only_these_cases_run(self):
        out, summary = self.run_sequence()
        self.assertTrue(summary['passes'], {k: v.get('checks') for k, v in summary['cases'].items()})
        self.assertEqual(sorted(p.name for p in out.iterdir()), sorted(c5.SEQUENCE + ['resumen.json']))
        self.assertEqual(len(set(SequenceOrchestrator.seen)), 1)
        self.assertEqual(SequenceOrchestrator.seen[0], summary['conversation_id'])
        self.assertEqual(summary['cases']['C5b_seguimiento_total']['history_loads'][-1]['turns'], 1)
        self.assertEqual(summary['history_rows_in_memory'], 2)
        # Cada turno ve Sol medium en la síntesis y la generación SQL de E3; fuera de la secuencia no queda nada.
        self.assertEqual(SequenceOrchestrator.environments, [{'SYNTHESIS_MODEL': 'gpt-6.1-sol', 'SYNTHESIS_EFFORT': 'medium',
                                                              'SQL_GENERATION_MODEL': 'gpt-6.1-sol',
                                                              'SQL_GENERATION_EFFORT': 'medium'}] * 2)
        self.assertIsNone(os.environ.get('SYNTHESIS_MODEL'))

    def test_follow_up_only_if_listing_passes(self):
        _, summary = self.run_sequence(fail_first=True)
        self.assertFalse(summary['cases']['C5a_seguimiento_listado']['passes'])
        self.assertIn('no pasa', summary['cases']['C5b_seguimiento_total']['skipped'])
        self.assertEqual(len(SequenceOrchestrator.seen), 1)

    def test_stops_before_any_call(self):
        frozen, _ = self.frozen()
        page = E4_INDEX['pages'][0]
        for kwargs, message in (({'fetch': fetch({page['page_id']: page['version'] + 1}), 'references': lambda: REFS}, 'Confluence'),
                                ({'fetch': fetch(), 'references': lambda: {**REFS, 'C5b_seguimiento_total': {'count': 19}}},
                                 'referencias cambiaron')):
            with self.subTest(message), self.assertRaisesRegex(SystemExit, message):
                c5.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, orchestrator_factory=SequenceOrchestrator, **kwargs)
        original = c5.code_version
        try:
            c5.code_version = lambda: dict(original(), **{'backend/app/x.py': '0'})
            with self.assertRaisesRegex(SystemExit, 'código cambió'):
                c5.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, fetch=fetch(), references=lambda: REFS)
        finally:
            c5.code_version = original

    def test_one_execution_and_authorization(self):
        out, _ = self.run_sequence()
        with self.assertRaisesRegex(SystemExit, 'una sola ejecución'):
            c5.ejecutar(out, out, fetch=fetch())
        for args in (['ejecutar', 'x', 'y'], ['ejecutar', '--autorizado', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'repetir_c5.py'), *args],
                                  capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
