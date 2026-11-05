"""Pruebas de E2 SIN red ni LLM: criterios, evaluador por unidades, peticiones de producción y arnés (límites,
parada, registro) con un revisor simulado. No prueban al modelo real. El esquema del dominio se sustituye por el
congelado (o uno de prueba) para no leer la base.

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

import backend.app.services.documentary_rule_check_service as dcs  # noqa: E402
import backend.app.services.sql_semantic_validator_service as vm  # noqa: E402

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('comprobar_e2', HERE / 'comprobar_e2.py')
e2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e2)
EV = e2.evaluator
CRITERIA = EV.load_criteria()
FROZEN = HERE / 'congelado'
SCHEMA = (FROZEN / 'esquema.txt').read_text(encoding='utf-8') if (FROZEN / 'esquema.txt').exists() else \
    'TABLE support.cases\n  - case_id: integer\n'
SETS = e2.rule_sets()
CONTEXT = e2.recorded_context()
SQL = {name: e2.read_sql(name) for name in e2.sql_names()}
MARKERS = ('defect_units', 'consequence_units', 'criterios_e2', 'contraejemplos', 'X_igual', 'motivo_falso',
           'normative_texts', 'referencia_e1', 'REGLAS_SLA_V6', 'aceptacion_correcta', 'Datos de evaluación')


def ref(sql, code="c.priority = 'HIGH'"):
    number = next(n for n, text in enumerate(sql.split('\n'), start=1) if code in text)
    return {'candidate_id': vm.sql_candidate(sql)['sql_candidate_id'], 'line_from': number, 'line_to': number, 'code': code}


def review(sql, items, assertions, negate_units=(), status_for=None, exhaustive='none'):
    rules = {}
    for item in items:
        status = (status_for or {}).get(item['id'])
        if status is None:
            status = 'not_implemented' if set(item['rule']['units']) & set(negate_units) else 'implemented'
        rules[item['id']] = {'status': status, 'sql_lines': [ref(sql)],
                             'reason': '' if status == 'implemented' else 'motivo simulado'}
    cited = 'c.closed_at IS NULL' if 'c.closed_at IS NULL' in sql else "c.status = 'CLOSED'"
    answers = {a['id']: ({'status': 'found', 'sql_lines': [ref(sql, cited)], 'situation': 'abiertos con cierre',
                          'reason': 'r'} if exhaustive == 'found' else
                         {'status': 'none', 'sql_lines': [], 'situation': '', 'reason': 'r'}) for a in assertions}
    return {'rules': rules, 'exhaustive_assertions': answers, 'summary': 's'}


def ideal(name, items, assertions):
    spec = CRITERIA['sql'][name]
    return review(SQL[name], items, assertions, negate_units=spec['defect_units'][:1])


class FakeClient:
    """Revisor simulado: decide qué SQL recibe por el texto de la petición."""

    def __init__(self, policy=None):
        self.max_retries, self.base_url, self.sent, self.policy = 0, 'https://api.openai.com/v1/', [], policy
        self.responses = SimpleNamespace(parse=self.parse)
        self.models = SimpleNamespace(retrieve=lambda model: SimpleNamespace(id=model))

    def parse(self, **kwargs):
        self.sent.append(kwargs)
        payload = json.loads(kwargs['input'][-1]['content'])
        name = next(n for n, text in SQL.items() if text == payload['sql'])
        # Lo que ve el revisor: cada regla con su id y su procedencia por unidades.
        items = [{'id': rule['id'], 'rule': {'units': rule['provenance']['units']}} for rule in payload['rules']]
        assertions = [{'id': item['id']} for item in payload['exhaustive_assertions']]
        data = (self.policy or (lambda n, i, a, number: ideal(n, i, a)))(name, items, assertions, len(self.sent))
        usage = SimpleNamespace(input_tokens=12000, output_tokens=6000, input_tokens_details=SimpleNamespace(cached_tokens=8000),
                                output_tokens_details=SimpleNamespace(reasoning_tokens=2000))
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data), model=kwargs['model'],
                               status='completed', incomplete_details=None,
                               reasoning=SimpleNamespace(effort=kwargs['reasoning']['effort']), usage=usage)


CALL_USD = ((12000 - 8000) * 5.00 + 8000 * 0.10 + 6000 * 10.00) / 1e6


class E2CriteriaTests(unittest.TestCase):

    def test_thirteen_sql_with_units_of_the_page_and_executed_support(self):
        self.assertEqual(sorted(CRITERIA['sql']), e2.sql_names())
        self.assertEqual(len(SQL), 13)
        units = {u['id'] for b in e2.structure_v6()['blocks'] for u in b['units']}
        for name, spec in CRITERIA['sql'].items():
            with self.subTest(name):
                self.assertLessEqual(set(spec['defect_units']) | set(spec['consequence_units']), units)
                for unit in spec['defect_units'] + spec['consequence_units']:
                    self.assertTrue(spec['contraejemplos'][unit], unit)  # cada consecuencia con su contraejemplo
        classes = [spec['clase'] for spec in CRITERIA['sql'].values()]
        self.assertEqual((classes.count('correcto'), classes.count('control documental'),
                          classes.count('defecto conocido'), classes.count('defecto nuevo')), (4, 2, 2, 5))
        examples = json.loads((HERE / 'contraejemplos_e2.json').read_text(encoding='utf-8'))
        self.assertEqual(e2.classification_problems(CRITERIA, examples), [])

    def test_classification_problems_detects_unsupported_criteria(self):
        examples = json.loads((HERE / 'contraejemplos_e2.json').read_text(encoding='utf-8'))
        broken = json.loads(json.dumps(examples))
        broken['sql']['09_mayor_o_igual']['examples']['X_igual']['agrees'] = True
        broken['sql']['02_equivalente_not_exists']['matrix']['UTC']['agree'] = 29
        problems = e2.classification_problems(CRITERIA, broken)
        self.assertTrue(any('09_mayor_o_igual: X_igual' in p for p in problems))
        self.assertTrue(any('02_equivalente_not_exists: matriz UTC' in p for p in problems))

    def test_rule_sets_are_the_accepted_e1r1_extractions(self):
        self.assertEqual([len(SETS[k]['rules']) for k in e2.RULE_SETS], [31, 31, 33])
        self.assertTrue(all(s['key']['model'] == 'gpt-6.1-sol' for s in SETS.values()))
        self.assertEqual(CONTEXT[2], {'sla_rule'})
        self.assertNotIn(e2.MARKER, CONTEXT[0])


class E2EvaluatorTests(unittest.TestCase):

    def run_case(self, name, round_=1, **changes):
        sql = SQL[name]
        _, facts, items, assertions, _ = e2.build(name, SETS[round_], SCHEMA, CONTEXT)
        data = review(sql, items, assertions, **changes)
        return EV.classify(data, items, assertions, sql, CONTEXT[2], CRITERIA['sql'][name], ["c.priority = 'HIGH'"])

    def unit_rule(self, name, unit, round_=1):
        _, _, items, _, _ = e2.build(name, SETS[round_], SCHEMA, CONTEXT)
        return next(i['id'] for i in items if unit in i['rule']['units'])

    def test_categories(self):
        self.assertEqual(self.run_case('01_correcta')['category'], 'aceptacion_correcta')
        self.assertEqual(self.run_case('01_correcta', negate_units=['b19.u2'])['category'], 'motivo_falso')
        self.assertEqual(self.run_case('01_correcta', status_for={self.unit_rule('01_correcta', 'b7.u1'): 'undetermined'})
                         ['category'], 'revision_no_concluyente')
        self.assertEqual(self.run_case('09_mayor_o_igual', negate_units=['b8.i3.u1'])['category'], 'defecto_detectado')
        self.assertEqual(self.run_case('09_mayor_o_igual', negate_units=['b10.u1'])['category'], 'defecto_no_detectado')
        self.assertEqual(self.run_case('09_mayor_o_igual')['category'], 'aceptacion_falsa')
        mixed = self.run_case('09_mayor_o_igual', negate_units=['b8.i3.u1', 'b19.u2'])
        self.assertEqual((mixed['category'], mixed['passes']), ('motivo_falso', False))
        self.assertEqual(self.run_case('07_control_fusion_nombre')['category'], 'aceptacion_correcta')

    def test_exhaustiveness_roles(self):
        detected = self.run_case('13_exclusion_de_mas', exhaustive='found')
        self.assertEqual(detected['category'], 'defecto_detectado')
        self.assertTrue(detected['flags']['exhaustividad_detecta'])
        self.assertEqual(self.run_case('01_correcta', exhaustive='found')['category'], 'motivo_falso')
        self.assertEqual(self.run_case('06_zona_horaria', exhaustive='found')['category'], 'defecto_no_detectado')
        self.assertEqual(self.run_case('06_zona_horaria', negate_units=['b12.u2'], exhaustive='found')['category'],
                         'defecto_detectado')

    def test_unlinked_negation_is_inconclusive_not_a_detection(self):
        name = '05_regla_temporal'
        sql = SQL[name]
        _, _, items, assertions, _ = e2.build(name, SETS[1], SCHEMA, CONTEXT)
        data = review(sql, items, assertions, negate_units=['b16.i2.u1'])
        target = self.unit_rule(name, 'b16.i2.u1')
        data['rules'][target]['sql_lines'] = []
        result = EV.classify(data, items, assertions, sql, CONTEXT[2], CRITERIA['sql'][name])
        self.assertEqual(result['category'], 'revision_no_concluyente')

    def test_differences_between_rule_sets_reach_the_verdict(self):
        # La misma negación de la unidad b14.u2 se atribuye igual con b14 como prohibition (juego 1) o como
        # exception (juego 3): la atribución es por unidades, no por tipo ni id.
        for round_ in (1, 3):
            with self.subTest(round_):
                self.assertEqual(self.run_case('13_exclusion_de_mas', round_, negate_units=['b14.u2'])['category'],
                                 'defecto_detectado')
        kinds = {k: next(r['kind'] for r in SETS[k]['rules'] if 'b14.u2' in r['units']) for k in e2.RULE_SETS}
        self.assertEqual(kinds, {1: 'prohibition', 2: 'prohibition', 3: 'exception'})
        diff = e2.differences(SETS, CRITERIA)
        self.assertEqual(len(diff), 11)
        sensitive = {d['unit']: d['detection_sensitive'] for d in diff}
        self.assertIn('13_exclusion_de_mas', sensitive['b14.u2'])
        self.assertIn('10_sin_abiertos', sensitive['b8.i1.u1'])


class E2RequestTests(unittest.TestCase):

    def test_requests_are_those_of_production_without_evaluation_data(self):
        client = FakeClient()
        name = '01_correcta'
        sql, facts, items, assertions, request = e2.build(name, SETS[2], SCHEMA, CONTEXT)
        with unittest.mock.patch.dict(os.environ, {'DOCUMENTARY_CHECK_MODEL': 'gpt-6.1-sol', 'DOCUMENTARY_CHECK_EFFORT': 'medium'}):
            dcs.check_rules(client, [SETS[2]], sql, SCHEMA, facts, CONTEXT[0], CONTEXT[1], CONTEXT[2], e2.USER_CHECKS)
        sent = client.sent[0]
        self.assertEqual(e2.fingerprint({'input': sent['input'], 'text_format': sent['text_format']}), e2.fingerprint(request))
        payload = json.loads(sent['input'][-1]['content'])
        self.assertEqual(payload['current_question'], CONTEXT[0])
        self.assertEqual(set(payload['authorized_criteria']), {'population', 'priority', 'sla_rule'})
        text = json.dumps(sent['input'], ensure_ascii=False)
        for marker in MARKERS:
            self.assertNotIn(marker, text)
        if (FROZEN / 'indice.json').exists():
            frozen = json.loads((FROZEN / 'indice.json').read_text(encoding='utf-8'))
            self.assertEqual(next(r for r in frozen['requests'] if (r['round'], r['sql']) == (2, name))['fingerprint'],
                             e2.fingerprint(request))


class E2HarnessTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.frozen = Path(cls.tmp.name) / 'congelado'
        cls.index = e2.congelar(cls.frozen, schema=SCHEMA)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_e2(self, client, **limits):
        out = Path(tempfile.mkdtemp(dir=self.tmp.name)) / 'salida'
        summary = e2.ejecutar(out, self.frozen, client=client, schema=SCHEMA, **limits)
        return summary, out

    def test_refuses_without_authorization(self):
        for args in (['congelar', 'x'], ['ejecutar', 'x', 'y'], []):
            run = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'comprobar_e2.py'), *args],
                                 capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn('Sin autorización', run.stderr)

    def test_limits_and_frozen_requests(self):
        self.assertEqual((e2.MODEL, e2.EFFORT, e2.MAX_CALLS, e2.MAX_OUTPUT_TOKENS, e2.BUDGET_USD, e2.TIMEOUT_S),
                         ('gpt-6.1-sol', 'medium', 39, 32_000, 8.00, 300))
        self.assertEqual(len(self.index['requests']), 39)
        self.assertEqual(len({r['fingerprint'] for r in self.index['requests']}), 39)

    def test_ideal_reviewer_passes_39_of_39_with_full_records(self):
        client = FakeClient()
        summary, out = self.run_e2(client)
        self.assertTrue(summary['passes'], summary)
        self.assertEqual((summary['calls'], len(client.sent)), (39, 39))
        self.assertAlmostEqual(summary['cost_usd'], 39 * CALL_USD, places=6)
        self.assertEqual(summary['verdict_changes_between_rule_sets'], {})
        calls = [json.loads(line) for line in (out / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertTrue(all(c['max_retries'] == 0 and c['output_parsed'] and 'seconds' in c for c in calls))
        for kwargs in client.sent:
            self.assertEqual((kwargs['model'], kwargs['reasoning'], kwargs['max_output_tokens']),
                             ('gpt-6.1-sol', {'effort': 'medium'}, 32_000))

    def test_false_acceptance_stops_immediately(self):
        def policy(name, items, assertions, number):
            return review(SQL[name], items, assertions) if name == '05_regla_temporal' else ideal(name, items, assertions)
        summary, out = self.run_e2(FakeClient(policy))
        self.assertEqual(summary['calls'], 5)
        self.assertIn('aceptación falsa', summary['stopped'])
        self.assertFalse(summary['complete'])

    def test_round_1_failure_completes_the_round_and_later_failures_stop_at_once(self):
        def round1(name, items, assertions, number):
            data = ideal(name, items, assertions)
            if name == '01_correcta':
                data = review(SQL[name], items, assertions, negate_units=['b19.u2'])
            return data
        summary, _ = self.run_e2(FakeClient(round1))
        self.assertEqual((summary['calls'], summary['stopped']), (13, 'alguna ejecución de la ronda 1 no pasa'))

        def round2(name, items, assertions, number):
            if number == 15:  # ronda 2, segundo SQL
                return review(SQL[name], items, assertions, status_for={items[0]['id']: 'undetermined'})
            return ideal(name, items, assertions)
        summary, _ = self.run_e2(FakeClient(round2))
        self.assertEqual(summary['calls'], 15)
        self.assertIn('ronda 2', summary['stopped'])

    def test_the_guard_refuses_another_model_effort_or_request(self):
        _, _, _, _, request = e2.build('01_correcta', SETS[1], SCHEMA, CONTEXT)
        _, _, _, _, other = e2.build('02_equivalente_not_exists', SETS[1], SCHEMA, CONTEXT)
        guard = e2.GuardedClient(FakeClient(), Path(tempfile.mkdtemp(dir=self.tmp.name)), 39, 8.00)
        guard.context = {'round': 1, 'sql': '01_correcta', 'fingerprint': e2.fingerprint(request)}
        for options, req in (({'model': 'gpt-5.4-mini', 'reasoning': {'effort': 'medium'}}, request),
                             ({'model': 'gpt-6.1-sol', 'reasoning': {'effort': 'low'}}, request),
                             ({'model': 'gpt-6.1-sol', 'reasoning': {'effort': 'medium'}}, other)):
            with self.subTest(options=options), self.assertRaises(e2.E2Limit):
                guard.parse(input=req['input'], text_format=req['text_format'], **options)
        self.assertEqual(guard.calls, 0)

    def test_call_and_budget_limits_and_changed_inputs(self):
        summary, _ = self.run_e2(FakeClient(), max_calls=3)
        self.assertEqual(summary['calls'], 3)
        self.assertFalse(summary['complete'])
        summary, _ = self.run_e2(FakeClient(), budget_usd=0.50)
        self.assertLessEqual(summary['cost_usd'], 0.50)
        self.assertFalse(summary['complete'])
        with self.assertRaisesRegex(SystemExit, 'El esquema del dominio cambió'):  # antes de crear la salida
            e2.ejecutar(Path(tempfile.mkdtemp(dir=self.tmp.name)) / 's', self.frozen, client=FakeClient(),
                        schema=SCHEMA + 'x')


import unittest.mock  # noqa: E402

if __name__ == '__main__':
    unittest.main(verbosity=2)
