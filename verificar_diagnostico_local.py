"""Regresión acumulada: diagnóstico local opcional de la síntesis.

Desactivado salvo SYNTHESIS_DEBUG_DIR. Activado, guarda por intento solo el
cuerpo candidato y las citas y clases del revisor; nunca prompts, evidencia,
filas adicionales, credenciales ni cabeceras. Contenido sintético.
"""
import os
import tempfile
from pathlib import Path
from verificar_coherencia_suficiencia import *


def flagged():
    return review({'quote': 'No puedo listar todos porque el resultado está truncado',
                   'kind': 'retrieval_insufficiency'})


class LocalDiagnosticTests(unittest.TestCase):
    def test_disabled_by_default_writes_nothing(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, {}, clear=False):
            os.environ.pop('SYNTHESIS_DEBUG_DIR', None)
            _, log, _, _ = run_review(listing_steps(), [listing_gen(LISTING_BODY)], [review()])
            self.assertEqual(list(Path(directory).iterdir()), [])
            self.assertNotIn('[SYNTHESIS DEBUG]', log)

    def test_enabled_keeps_only_body_and_reviewer_output(self):
        first = RETRIEVAL_PHRASE + ' ' + LISTING_BODY
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, {'SYNTHESIS_DEBUG_DIR': directory}):
            _, log, _, _ = run_review(listing_steps(), [listing_gen(first), listing_gen(LISTING_BODY)],
                                      [flagged(), review()])
            lines = (Path(directory) / 'synthesis_debug.jsonl').read_text(encoding='utf-8').splitlines()
        entries = [json.loads(line) for line in lines]
        self.assertEqual([e['attempt'] for e in entries], [1, 2])
        for entry in entries:
            self.assertEqual(set(entry), {'recorded_at', 'attempt', 'review_outcome', 'body', 'assertions'})
        self.assertEqual(entries[0]['body'], first)
        self.assertEqual(entries[0]['assertions'], [{'quote': 'No puedo listar todos porque el resultado está truncado',
                                                     'kind': 'retrieval_insufficiency'}])
        self.assertEqual((entries[1]['body'], entries[1]['assertions']), (LISTING_BODY, []))
        raw = '\n'.join(lines)
        for forbidden in ('EVIDENCIA RECUPERADA', 'instructions', '"rows"', 'Eres el módulo', 'Authorization'):
            self.assertNotIn(forbidden, raw)
        self.assertIn('[SYNTHESIS DEBUG] Registro local:', log)

    def test_failed_review_is_recorded_without_extra_content(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, {'SYNTHESIS_DEBUG_DIR': directory}):
            result, _, _, _ = run_review(listing_steps(), [listing_gen(LISTING_BODY)],
                                         [review({'quote': 'no aparece', 'kind': 'partial'})])
            entry = json.loads((Path(directory) / 'synthesis_debug.jsonl').read_text(encoding='utf-8'))
        self.assertIsInstance(result, SynthesisEvidenceError)
        self.assertEqual((entry['review_outcome'], entry['assertions']), ('failed', []))


if __name__ == '__main__':
    unittest.main(verbosity=2)
