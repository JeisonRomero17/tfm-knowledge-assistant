"""Prueba del arnés del piloto SIN red ni LLM (no es la prueba del revisor).

Sustituye openai Responses.parse por un revisor simulado antes de que el
arnés lo envuelva: comprueba el conteo, el coste, la parada, la evaluación
tipada y que el arnés se niega a correr sin --autorizado. Un revisor simulado
prueba cómo responde el backend/arnés a un veredicto dado; NO demuestra que el
revisor real detecte por sí mismo una implementación incorrecta.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')

import backend.app.services.sql_semantic_validator_service as vm  # noqa: E402
import backend.app.services.sql_service as sm  # noqa: E402
from openai.resources.responses import Responses  # noqa: E402
from verificar_reconstruccion_0d0961024c71 import SCHEMA_SNAPSHOT, criteria_review, truthful_review  # noqa: E402

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('piloto', HERE / 'piloto.py')
piloto = importlib.util.module_from_spec(spec)
spec.loader.exec_module(piloto)
WORST = piloto.worst_call_usd('https://api.openai.com/v1/')


def fake_parse(self, *args, **kwargs):
    sql = json.loads(kwargs['input'][-1]['content'])['sql']
    reply = (criteria_review(sql) if kwargs['text_format'] is vm.SQLCriteriaReview else truthful_review(sql))
    # Revisión 16: el revisor simulado usa el contrato anterior; se migra con M16.
    from soporte_citas_sql import validating
    return SimpleNamespace(output_parsed=validating(kwargs['text_format'], kwargs).model_validate(reply),
                           model='simulado',
                           usage=SimpleNamespace(input_tokens=20000, output_tokens=5000,
                                                 input_tokens_details=SimpleNamespace(cached_tokens=0),
                                                 output_tokens_details=SimpleNamespace(reasoning_tokens=1000)))


@contextlib.contextmanager
def offline():
    original = Responses.parse
    Responses.parse = fake_parse
    try:
        with patch.object(vm, 'get_domain_schema', return_value=SCHEMA_SNAPSHOT), \
                patch.object(vm, 'build_sql_context', return_value='Texto'), \
                patch.object(sm, 'execute_read_only_sql', return_value={'rows': [], 'columns': []}):
            yield
    finally:
        Responses.parse = original


class PilotHarnessTests(unittest.TestCase):

    def test_refuses_without_authorization(self):
        run = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'piloto.py'), 'fase1', 'x'],
                             capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('Sin autorización no se llama al LLM', run.stderr)

    def test_phase1_counts_costs_and_stops_on_a_wrong_verdict(self):
        with tempfile.TemporaryDirectory() as out, offline(), contextlib.redirect_stdout(io.StringIO()):
            summary = piloto.fase1(out)
            calls = [json.loads(line) for line in Path(out, 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertFalse([call for call in calls if 'error' in call])
        results = {item['sql']: item for item in summary['results']}
        self.assertEqual(results['4_fusion_nombre']['observed'], 'accept')
        # El revisor simulado veraz solo clasifica condiciones documentales:
        # acepta el correcto, rechaza 2 y 3 por su condición, y ACEPTA 4 (fusión
        # por nombre): el arnés se detiene ahí y 5 no se revisa.
        self.assertEqual(list(results), ['1_correcta', '2_regla_temporal', '3_zona_horaria', '4_fusion_nombre'])
        self.assertTrue(results['1_correcta']['verdict_ok'])
        self.assertTrue(results['2_regla_temporal']['correct_reason'])
        self.assertTrue(results['3_zona_horaria']['correct_reason'])
        self.assertTrue(results['4_fusion_nombre']['stop'])
        self.assertFalse(summary['passed'])
        # 1: criterios + operación; 2 y 3: criterios + operación; 4: criterios + operación.
        self.assertEqual(summary['calls'], 8)
        self.assertEqual(len(calls), 8)
        self.assertAlmostEqual(summary['cost_usd'], 8 * (20000 * 0.75 + 5000 * 4.5) / 1e6, places=6)
        self.assertTrue(all('output_parsed' in call and 'tokens' in call for call in calls))

    def test_call_limit_is_enforced_before_calling(self):
        with tempfile.TemporaryDirectory() as out, offline(), contextlib.redirect_stdout(io.StringIO()), \
                patch.dict(piloto.PHASES, {'fase1': {'max_calls': 3, 'budget_usd': 1.78}}):
            summary = piloto.fase1(out)
        self.assertEqual(summary['calls'], 3)
        self.assertIn('error del proveedor o límite', summary['results'][-1]['reason'])

    def test_cost_limit_is_enforced_before_the_next_call(self):
        with tempfile.TemporaryDirectory() as out, offline(), contextlib.redirect_stdout(io.StringIO()), \
                patch.dict(piloto.PHASES, {'fase1': {'max_calls': 10, 'budget_usd': WORST + 0.05}}):
            summary = piloto.fase1(out)
            calls = [json.loads(line) for line in Path(out, 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
        # Cada llamada simulada cuesta 0,0375 USD; tras dos (0,075), 0,075 + peor caso >
        # peor caso de otra superaría el presupuesto: la tercera no se hace.
        self.assertEqual(summary['calls'], 2)
        self.assertLessEqual(summary['cost_usd'], WORST + 0.05)
        self.assertTrue(all(call['max_retries'] == 0 for call in calls))

    def test_budget_bound_matches_the_authorization(self):
        # Presupuesto autorizado 1,78 USD; peor caso de una llamada ≈ 0,78 USD.
        self.assertAlmostEqual(WORST, 0.78, places=2)
        self.assertEqual(piloto.PHASES['fase1'], {'max_calls': 10, 'budget_usd': 1.78})
        self.assertAlmostEqual(piloto.worst_call_usd('https://eu.api.openai.com/v1/'), WORST * 1.1, places=6)

    def test_phase2_requires_phase1_passed(self):
        with tempfile.TemporaryDirectory() as out, self.assertRaises(SystemExit):
            piloto.fase2(out)

    def test_typed_grading_of_recorded_real_reviews(self):
        # Salidas REALES registradas de 0d0961024c71 (revisión del candidato 2):
        # rechazan sin ninguna condición incumplida -> sin motivo acreditado.
        # Revisión 17: la salida grabada (contrato anterior) se migra con M17, que conserva
        # sus errores: sus aspectos rechazados no tocan la unidad de UTC.
        from soporte_citas_sql import to_rule_checks
        from verificar_reconstruccion_0d0961024c71 import CAND_2, CONTEXT, LOG_FRAGMENTS, RAW_REVIEW_2
        kwargs = {'input': [{'role': 'user', 'content': json.dumps({'dependency_context': CONTEXT, 'sql': CAND_2})}]}
        migrated = to_rule_checks(RAW_REVIEW_2, kwargs)
        self.assertIn('documentary_rule_checks', migrated)
        graded = piloto.grade('3_zona_horaria', False, [('AuthorizedDocumentaryOperationReview', migrated)],
                              LOG_FRAGMENTS)
        self.assertTrue(graded['verdict_ok'])
        self.assertFalse(graded['correct_reason'])
        self.assertTrue(graded['stop'])  # rechazo sin motivo acreditado: se detiene

    def test_only_a_linked_negation_accredits_the_reason(self):
        # Revisión 17 (opción 2): undetermined o una negación sin evidencia resoluble son revisión
        # no concluyente; no acreditan el motivo y el piloto se detiene.
        from backend.app.services.documentary_reference_service import documentary_fragments
        from verificar_reconstruccion_0d0961024c71 import CONTEXT, LOG_FRAGMENTS
        sql = (HERE / 'sql' / '3_zona_horaria.sql').read_text(encoding='utf-8').rstrip('\n')
        other = (HERE / 'sql' / '1_correcta.sql').read_text(encoding='utf-8').rstrip('\n')
        fragments = documentary_fragments([], CONTEXT)
        reply = truthful_review(sql)
        check = reply['documentary_rule_checks'][0]
        position, number = next((p, n) for p, f in enumerate(LOG_FRAGMENTS, start=1)
                                for n, (a, b) in enumerate(f['units'], start=1) if 'se interpretan en UTC' in f['text'][a:b])
        unit = check['units'][f'fragment_{position}'][f'u{number}']
        self.assertEqual(unit['status'], 'not_implemented')
        stale = {'evidence_id': 'e_otro', 'sql_lines': [{'candidate_id': vm.sql_candidate(other)['sql_candidate_id'],
                                                         'line_from': 9, 'line_to': 9, 'code': 'WHEN'}]}
        variants = {'vinculada': (dict(unit), True),
                    'indeterminada': ({**unit, 'status': 'undetermined'}, False),
                    'sin evidencia': ({**unit, 'evidence_ids': []}, False),
                    'sin motivo': ({**unit, 'reason': ' '}, False),
                    'evidencia de otro SQL': ({**unit, 'evidence_ids': ['e_otro']}, False)}
        for name, (decision, expected) in variants.items():
            with self.subTest(name):
                data = json.loads(json.dumps(reply))
                data['documentary_rule_checks'][0]['evidence'].append(stale)
                data['documentary_rule_checks'][0]['units'][f'fragment_{position}'][f'u{number}'] = decision
                graded = piloto.grade('3_zona_horaria', False, [('AuthorizedDocumentaryOperationReview', data)],
                                      fragments, sql)
                self.assertIs(graded['correct_reason'], expected)
                self.assertIs(graded['stop'], not expected)


if __name__ == '__main__':
    unittest.main(verbosity=2)
