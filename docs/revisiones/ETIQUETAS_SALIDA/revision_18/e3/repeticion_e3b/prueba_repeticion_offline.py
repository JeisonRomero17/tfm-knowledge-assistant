"""Pruebas de la repetición de E3b SIN red ni LLM: congelación desde congelado_2, paradas previas (código,
Confluence, referencia), solo E3b, aislamiento de escrituras, límites y autorización.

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

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('repetir_e3b', HERE / 'repetir_e3b.py')
rep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rep)
BASE = json.loads((rep.BASE_FROZEN / 'indice.json').read_text(encoding='utf-8'))
ROWS = BASE['reference_e3b']['rows']


def fetch(versions=None):
    pages = {p['page_id']: p['version'] for p in BASE['pages']} | (versions or {})
    return lambda page_id: {'version': {'number': pages[page_id]}}


class FakeOrchestrator:
    def ask(self, question, conversation_id=None):
        import backend.app.services.orchestrator_service as om
        FakeOrchestrator.question = question
        om.save_conversation_turn(conversation_id, {'x': 1})
        raise RuntimeError('sin LLM en la prueba')


class RepeticionE3bTests(unittest.TestCase):

    def frozen(self):
        out = Path(tempfile.mkdtemp()) / 'congelado'
        return out, rep.congelar(out)

    def test_freeze_keeps_pages_question_and_reference_of_congelado_2(self):
        out, index = self.frozen()
        self.assertEqual(index['pages'], BASE['pages'])
        self.assertEqual(index['question'], rep.e3.QUESTION_PLAIN)
        self.assertEqual(index['reference_e3b'], BASE['reference_e3b'])
        self.assertEqual(len(rep.e3.frozen_structures(out, index)), len(BASE['pages']))
        self.assertEqual(index['limits'], {'max_calls': 15, 'budget_usd': 1.00})
        self.assertEqual(index['models_env'], rep.e3.ENV)
        self.assertIn('docs/revisiones/ETIQUETAS_SALIDA/revision_18/e3/repeticion_e3b/repetir_e3b.py', index['code'])
        with self.assertRaisesRegex(SystemExit, 'ya tiene contenido'):
            rep.congelar(out)

    def test_stops_before_any_call_if_something_changed(self):
        frozen, _ = self.frozen()
        page = BASE['pages'][0]
        for kwargs, message in (({'fetch': fetch({page['page_id']: page['version'] + 1})}, 'Confluence'),
                                ({'fetch': fetch(), 'reference': lambda: [['OPEN', 99]]}, 'referencia cambió')):
            with self.subTest(message):
                with self.assertRaisesRegex(SystemExit, message):
                    rep.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, orchestrator_factory=FakeOrchestrator, **kwargs)
        original = rep.code_version
        try:
            rep.code_version = lambda: dict(original(), **{'backend/app/x.py': '0'})
            with self.assertRaisesRegex(SystemExit, 'código cambió'):
                rep.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, fetch=fetch(), reference=lambda: ROWS)
        finally:
            rep.code_version = original

    def test_runs_only_e3b_isolated(self):
        frozen, _ = self.frozen()
        out = Path(tempfile.mkdtemp()) / 's'
        summary = rep.ejecutar(out, frozen, fetch=fetch(), reference=lambda: list(reversed(ROWS)),
                               orchestrator_factory=FakeOrchestrator)
        self.assertEqual(FakeOrchestrator.question, rep.e3.QUESTION_PLAIN)
        self.assertFalse(summary['passes'])
        self.assertEqual(len(summary['captured_in_memory']['turns']), 1)
        self.assertEqual(sorted(p.name for p in out.iterdir()), ['e3b', 'resumen.json'])  # sin e3a
        with self.assertRaisesRegex(SystemExit, 'una sola ejecución'):
            rep.ejecutar(out, frozen, fetch=fetch(), reference=lambda: ROWS, orchestrator_factory=FakeOrchestrator)

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x', 'y'], ['ejecutar', '--autorizado', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'repetir_e3b.py'), *args],
                                  capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
