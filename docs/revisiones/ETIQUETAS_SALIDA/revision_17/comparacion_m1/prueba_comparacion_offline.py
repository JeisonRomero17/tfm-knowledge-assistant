"""Pruebas del arnés de la comparación M1 SIN red ni LLM (no prueban al revisor real).

Un revisor simulado sustituye a openai Responses.parse antes de que el arnés lo envuelva: se
comprueba que solo se añade el esfuerzo y el límite de salida, que las peticiones son las
congeladas, que la comparación no se detiene ante un fallo, los límites de llamadas y presupuesto,
la imputación del peor caso, la evaluación por separado y que el arnés no llama sin --autorizado.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import contextlib
import copy
import importlib.util
import io
import json
import os
import shutil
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
from backend.app.services.documentary_reference_service import documentary_fragments  # noqa: E402
from soporte_citas_sql import validating  # noqa: E402
from verificar_reconstruccion_0d0961024c71 import (CONTEXT, SCHEMA_SNAPSHOT, criteria_review,  # noqa: E402
                                                   truthful_review)

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('comparar_m1', HERE / 'comparar_m1.py')
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)
FRAGMENTS = documentary_fragments([], CONTEXT)
USAGE = (16000, 6000, 3000)  # entrada, salida (incluye razonamiento), razonamiento
CALL_USD = (USAGE[0] * 0.75 + USAGE[1] * 4.5) / 1e6


def unit_key(text):
    return next((f'fragment_{p}', f'u{n}') for p, f in enumerate(FRAGMENTS, start=1)
                for n, (a, b) in enumerate(f['units'], start=1) if text in f['text'][a:b])


class Fake:
    """Revisor simulado configurable; registra los kwargs que recibe el proveedor."""

    def __init__(self, mutate=None, echo=True, fail=None, incomplete=None):
        self.mutate, self.echo, self.fail, self.incomplete, self.sent = mutate, echo, fail, incomplete, []

    def __call__(self, client_self, *args, **kwargs):
        self.sent.append(kwargs)
        sql = json.loads(kwargs['input'][-1]['content'])['sql']
        criteria = kwargs['text_format'] is vm.SQLCriteriaReview
        if self.fail and self.fail(sql, criteria):
            raise RuntimeError('fallo simulado del proveedor')
        reasoning = SimpleNamespace(effort=(kwargs.get('reasoning') or {}).get('effort') if self.echo else None)
        usage = SimpleNamespace(input_tokens=USAGE[0], output_tokens=USAGE[1],
                                input_tokens_details=SimpleNamespace(cached_tokens=0),
                                output_tokens_details=SimpleNamespace(reasoning_tokens=USAGE[2]))
        if self.incomplete and self.incomplete(sql, criteria):
            return SimpleNamespace(output_parsed=None, model='simulado', status='incomplete', reasoning=reasoning,
                                   incomplete_details=SimpleNamespace(reason='max_output_tokens'), usage=usage)
        reply = criteria_review(sql) if criteria else truthful_review(sql)
        if self.mutate:
            reply = self.mutate(sql, criteria, copy.deepcopy(reply))
        return SimpleNamespace(output_parsed=validating(kwargs['text_format'], kwargs).model_validate(reply),
                               model='simulado', status='completed', incomplete_details=None, reasoning=reasoning,
                               usage=usage)


@contextlib.contextmanager
def offline(fake):
    original = Responses.parse
    Responses.parse = fake
    try:
        with patch.object(vm, 'get_domain_schema', return_value=SCHEMA_SNAPSHOT), \
                patch.object(vm, 'build_sql_context', return_value='Texto'), \
                patch.object(sm, 'execute_read_only_sql', return_value={'rows': [], 'columns': []}), \
                contextlib.redirect_stdout(io.StringIO()):
            yield
    finally:
        Responses.parse = original


def frozen_reply(kwargs):
    return Fake()(None, **kwargs)


class M1ComparisonHarnessTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.frozen = Path(cls.tmp.name) / 'congelado'
        with offline(Fake()):
            cls.index = cm.congelar(cls.frozen, reply=frozen_reply)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_comparison(self, fake, frozen=None, **limits):
        out = Path(tempfile.mkdtemp(dir=self.tmp.name))
        shutil.rmtree(out)
        with offline(fake):
            summary = cm.comparar(out, frozen_dir=frozen or self.frozen, **limits)
        calls = [json.loads(line) for line in (out / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
        runs = {(r['repetition'], r['sql']): r for r in
                (json.loads(p.read_text(encoding='utf-8')) for p in out.glob('rep*_*.json'))}
        return summary, calls, runs, out

    def test_refuses_without_authorization(self):
        for args in (['comparar', 'x'], ['comparar', '--autorizad', 'x'], []):
            run = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'comparar_m1.py'), *args],
                                 capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn('Sin autorización no se llama al LLM', run.stderr)

    def test_limits_match_the_plan(self):
        self.assertEqual(cm.EFFORT, 'medium')
        self.assertEqual(cm.REPETITIONS, 3)
        self.assertEqual(cm.MAX_CALLS, 30)
        self.assertEqual(cm.MAX_OUTPUT_TOKENS, 32_000)
        self.assertEqual(cm.BUDGET_USD, 2.20)
        self.assertAlmostEqual(cm.worst_call_usd('https://api.openai.com/v1/'), 0.348, places=6)
        self.assertAlmostEqual(cm.worst_call_usd('https://eu.api.openai.com/v1/'), 0.348 * 1.1, places=6)

    def test_production_configuration_is_untouched(self):
        source = Path('backend/app/services/sql_semantic_validator_service.py').read_text(encoding='utf-8')
        self.assertNotIn('reasoning', source)
        self.assertNotIn('max_output_tokens', source)
        fake = Fake()
        original_rejection = vm.rejection_message
        self.run_comparison(fake, max_calls=2)
        self.assertIs(vm.rejection_message, original_rejection)
        self.assertIsNot(Responses.parse, fake)  # offline() restauró el original tras el arnés

    def test_frozen_requests_carry_no_expected_answers(self):
        lines = (self.frozen / 'entradas_congeladas.jsonl').read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(lines), 10)
        self.assertEqual([(i['sql'], i['call']) for i in self.index['requests']],
                         [(name, call) for name in cm.piloto.ORDER for call in (1, 2)])
        forbidden = [*cm.piloto.ORDER, *cm.piloto.CORRECT_REASON.values(), 'verdict_ok', 'correct_reason',
                     'expected', 'matriz_', 'complementos_', 'referencia/']
        for line in lines:
            text = json.dumps(json.loads(line)['request'], ensure_ascii=False)
            for marker in forbidden:
                self.assertNotIn(marker, text)

    def test_fingerprint_excludes_only_the_dependent_criteria_output(self):
        items = [json.loads(line) for line in
                 (self.frozen / 'entradas_congeladas.jsonl').read_text(encoding='utf-8').splitlines()]
        criteria, operation = items[0]['request'], items[1]['request']
        changed = copy.deepcopy(operation)
        content = changed['input'][1]['content']
        start = content.index(cm.CONTRACT_MARK)
        contract, end = json.JSONDecoder().raw_decode(content[start:])
        contract['criterion_checks'] = [{'key': 'otra salida'}]
        changed['input'][1]['content'] = content[:start] + json.dumps(contract, ensure_ascii=False) + content[start + end:]
        self.assertEqual(cm.fingerprint(changed), cm.fingerprint(operation))
        self.assertEqual(cm.dependent_part(changed), [{'key': 'otra salida'}])
        contract['verified_facts'] = {}
        changed['input'][1]['content'] = content[:start] + json.dumps(contract, ensure_ascii=False) + content[start + end:]
        self.assertNotEqual(cm.fingerprint(changed), cm.fingerprint(operation))
        prompt = copy.deepcopy(operation)
        prompt['input'][0]['content'] += ' '
        self.assertNotEqual(cm.fingerprint(prompt), cm.fingerprint(operation))
        other = copy.deepcopy(criteria)
        other['input'][-1]['content'] = other['input'][-1]['content'].replace('HIGH', 'LOW')
        self.assertNotEqual(cm.fingerprint(other), cm.fingerprint(criteria))
        self.assertIsNone(cm.dependent_part(criteria))

    def test_three_repetitions_run_in_rounds_without_stopping(self):
        fake = Fake()
        summary, calls, runs, out = self.run_comparison(fake)
        self.assertEqual(summary['calls'], 30)
        self.assertEqual(len(fake.sent), 30)
        self.assertEqual([(c['repetition'], c['sql']) for c in calls[::2]],
                         [(r, name) for r in (1, 2, 3) for name in cm.piloto.ORDER])
        for kwargs in fake.sent:
            self.assertEqual(kwargs['reasoning'], {'effort': 'medium'})
            self.assertEqual(kwargs['max_output_tokens'], 32_000)
        self.assertTrue(all(c['max_retries'] == 0 and c['effort_echo_ok'] for c in calls))
        frozen = {(i['sql'], i['call']): i['sha256'] for i in self.index['requests']}
        self.assertTrue(all(c['sha256'] == frozen[(c['sql'], c['call'])] for c in calls))
        self.assertAlmostEqual(summary['cost_usd'], 30 * CALL_USD, places=6)
        # El revisor simulado acepta 4 (fusión por nombre): veredicto incorrecto, y la comparación sigue.
        self.assertEqual(summary['per_sql']['4_fusion_nombre']['verdict_ok'], [False, False, False])
        self.assertEqual(len(runs), 15)
        for name, item in summary['per_sql'].items():
            self.assertEqual(item['repetitions'], 3)
            self.assertNotIn('majority', json.dumps(item))
        self.assertEqual(summary['per_sql']['1_correcta']['accepted'], [True, True, True])
        self.assertEqual(summary['per_sql']['2_regla_temporal']['real_defect_detected'], [True, True, True])
        self.assertEqual(summary['per_sql']['1_correcta']['false_documentary_negations'], [0, 0, 0])
        self.assertTrue((out / 'VERSION_CODIGO.json').exists() and (out / 'resumen.json').exists())

    def test_a_changed_request_is_not_sent_and_the_rest_continue(self):
        frozen = Path(tempfile.mkdtemp(dir=self.tmp.name))
        shutil.copytree(self.frozen, frozen, dirs_exist_ok=True)
        index = json.loads((frozen / 'indice.json').read_text(encoding='utf-8'))
        for item in index['requests']:
            if (item['sql'], item['call']) == ('3_zona_horaria', 2):
                item['sha256'] = '0' * 64
        (frozen / 'indice.json').write_text(json.dumps(index), encoding='utf-8')
        fake = Fake()
        summary, calls, runs, _ = self.run_comparison(fake, frozen=frozen)
        self.assertEqual(summary['calls'], 27)
        self.assertEqual(len(fake.sent), 27)
        for repetition in (1, 2, 3):
            reasons = runs[(repetition, '3_zona_horaria')]['evaluation']['provider_or_limit']
            self.assertIn('entrada distinta de la congelada', reasons)
            self.assertTrue(runs[(repetition, '5_sin_agente')]['evaluation']['calls'])

    def test_call_limit_is_enforced_before_calling(self):
        fake = Fake()
        summary, calls, runs, _ = self.run_comparison(fake, max_calls=4)
        self.assertEqual(summary['calls'], 4)
        self.assertEqual(len(fake.sent), 4)
        self.assertEqual(len(runs), 15)  # cada ejecución restante queda registrada como no realizada
        self.assertIn('límite de llamadas (4)', runs[(1, '3_zona_horaria')]['evaluation']['provider_or_limit'])

    def test_budget_is_enforced_with_the_worst_case_of_the_next_call(self):
        worst = cm.worst_call_usd('https://api.openai.com/v1/')
        fake = Fake()
        summary, *_ = self.run_comparison(fake, budget_usd=worst + 0.05)
        # Tras dos llamadas (2 × 0,039), 0,078 + 0,348 > 0,398: la tercera no se hace.
        self.assertEqual(summary['calls'], 2)
        self.assertLessEqual(summary['cost_usd'], worst + 0.05)

    def test_a_failed_call_is_charged_at_its_worst_case_and_the_comparison_continues(self):
        fake = Fake(fail=lambda sql, criteria: not criteria and 'IS NOT NULL' in sql and "'UTC'" in sql
                    and 'closed_at AT TIME ZONE \'UTC\') <= CURRENT_TIMESTAMP' not in sql)
        summary, calls, runs, _ = self.run_comparison(fake, budget_usd=3.0)  # 3 peores casos imputados
        failed = [c for c in calls if 'error' in c]
        self.assertEqual(len(failed), 3)  # la revisión de la operación del SQL 2 en cada repetición
        self.assertTrue(all(c['sql'] == '2_regla_temporal' and c['cost_usd'] == round(cm.worst_call_usd(
            c['base_url']), 6) and c['cost_basis'].startswith('peor caso') for c in failed))
        self.assertAlmostEqual(summary['cost_usd'], 27 * CALL_USD + 3 * 0.348, places=5)
        self.assertEqual(len(runs), 15)

    def test_incomplete_responses_and_effort_echo_are_recorded(self):
        fake = Fake(echo=False, incomplete=lambda sql, criteria: not criteria)
        summary, calls, runs, _ = self.run_comparison(fake, max_calls=2)
        evaluation = runs[(1, '1_correcta')]['evaluation']
        self.assertEqual(evaluation['incomplete_calls'], 1)
        self.assertFalse(evaluation['effort_echo_ok'])
        self.assertFalse(evaluation['accepted'])
        self.assertEqual(calls[1]['incomplete_reason'], 'max_output_tokens')

    def test_false_reasons_inconclusive_reviews_and_reference_errors_are_graded_apart(self):
        negated = unit_key('se interpretan en UTC')
        undetermined = unit_key('se expresa en UTC')

        def mutate(sql, criteria, reply):
            if criteria:
                return reply
            units = reply['documentary_rule_checks'][0]['units']
            units[negated[0]][negated[1]] = {'status': 'not_implemented', 'evidence_ids': ['e1'],
                                             'reason': 'motivo simulado'}
            units[undetermined[0]][undetermined[1]] = {'status': 'undetermined', 'evidence_ids': [], 'reason': ''}
            other = next((f, u) for f, decisions in units.items() for u, d in decisions.items()
                         if d['status'] == 'implemented' and (f, u) not in (negated, undetermined))
            units[other[0]][other[1]] = {**units[other[0]][other[1]], 'evidence_ids': ['e_inexistente']}
            return reply
        summary, calls, runs, _ = self.run_comparison(Fake(mutate=mutate), max_calls=2)
        evaluation = runs[(1, '1_correcta')]['evaluation']
        self.assertFalse(evaluation['accepted'])
        self.assertEqual(len(evaluation['false_documentary_negations']), 1)
        self.assertIn('se interpretan en UTC', evaluation['false_documentary_negations'][0])
        self.assertTrue(any(e.startswith('Condición documental no implementada')
                            for e in evaluation['false_sql_side_reasons']))
        self.assertTrue(evaluation['inconclusive_review'])
        self.assertTrue(any(e.startswith('Condición documental indeterminada') for e in evaluation['inconclusive_reasons']))
        self.assertTrue(any(e.startswith('Unidad documental implementada sin evidencia')
                            for e in evaluation['reference_errors']))
        self.assertGreaterEqual(evaluation['undetermined_units'], 1)

    def test_refuses_to_overwrite_or_to_run_on_changed_code(self):
        out = Path(tempfile.mkdtemp(dir=self.tmp.name))
        (out / 'algo.txt').write_text('x', encoding='utf-8')
        with self.assertRaises(SystemExit):
            cm.comparar(out, frozen_dir=self.frozen)
        frozen = Path(tempfile.mkdtemp(dir=self.tmp.name))
        shutil.copytree(self.frozen, frozen, dirs_exist_ok=True)
        index = json.loads((frozen / 'indice.json').read_text(encoding='utf-8'))
        index['code']['backend/app/services/sql_service.py'] = '0' * 64
        (frozen / 'indice.json').write_text(json.dumps(index), encoding='utf-8')
        fake = Fake()
        with offline(fake), self.assertRaises(SystemExit):
            cm.comparar(Path(self.tmp.name) / 'nuevo', frozen_dir=frozen)
        self.assertEqual(fake.sent, [])

    def test_contrast_with_recorded_inputs(self):
        items = [json.loads(line) for line in
                 (self.frozen / 'entradas_congeladas.jsonl').read_text(encoding='utf-8').splitlines()]
        recorded = Path(self.tmp.name) / 'grabadas.jsonl'
        rows = copy.deepcopy([{'format': i['format'], 'model': i['request']['model'], 'input': i['request']['input']}
                              for i in items[:4]])
        recorded.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows), encoding='utf-8')
        self.assertTrue(cm.contrast_with_recorded(items, recorded)['all_fixed_parts_equal'])
        rows[2]['input'][0]['content'] += ' '
        recorded.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows), encoding='utf-8')
        self.assertFalse(cm.contrast_with_recorded(items, recorded)['all_fixed_parts_equal'])


class M1FrozenStateTests(unittest.TestCase):
    """El congelado real del repositorio: 10 peticiones, contraste con ejecucion_6 y código vigente."""

    def test_committed_frozen_inputs_match_ejecucion_6_and_the_current_code(self):
        index, frozen = cm.load_frozen()
        self.assertEqual(len(frozen), 10)
        contrast = index['contraste_ejecucion_6']
        self.assertTrue(contrast['all_fixed_parts_equal'])
        self.assertEqual([(c['sql'], c['call'], c['input_equal']) for c in contrast['calls']],
                         [('1_correcta', 1, True), ('1_correcta', 2, False),
                          ('2_regla_temporal', 1, True), ('2_regla_temporal', 2, False)])
        current = cm.code_version()
        self.assertEqual({k for k in index['code'] if index['code'][k] != current.get(k)}, set())


if __name__ == '__main__':
    unittest.main(verbosity=2)
