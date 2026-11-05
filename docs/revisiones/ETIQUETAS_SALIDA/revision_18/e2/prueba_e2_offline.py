"""Pruebas de E2 (versión 2) SIN red ni LLM: entradas obtenidas por el recorrido de producción (esquema, hechos,
reglas de todas las páginas de la evidencia), criterios, evaluador por página y unidades, y arnés (límites,
parada, registro) con un revisor simulado. No prueban al modelo real.

El esquema del dominio es la copia del dict de producción (esquema_dominio_cobalto.json); las pruebas del
tipo incorrecto lo sustituyen a propósito.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import contextlib
import copy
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

import backend.app.services.documentary_rule_check_service as dcs  # noqa: E402
import backend.app.services.sql_semantic_validator_service as vm  # noqa: E402

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('comprobar_e2', HERE / 'comprobar_e2.py')
e2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e2)
EV = e2.evaluator
CRITERIA = EV.load_criteria()
# Copia del dict que devuelve get_domain_schema('cobalto') (leída en solo lectura al preparar E2): run_offline
# no carga credenciales. La congelación lee el esquema vivo por producción y fija su huella.
SCHEMA = json.loads((HERE / 'esquema_dominio_cobalto.json').read_text(encoding='utf-8'))
SETS, FOUND, CONTEXT = e2.rule_sets(), e2.structures(), e2.recorded()
SQL = {name: e2.read_sql(name) for name in e2.sql_names()}
MARKERS = ('defect_units', 'consequence_units', 'criterios_e2', 'contraejemplos', 'X_igual', 'motivo_falso',
           'normative_texts', 'referencia_e1', 'REGLAS_SLA_V6', 'aceptacion_correcta', 'Datos de evaluación',
           'stub del arnés')


TEXT_SCHEMA = (HERE / 'congelado' / 'esquema.txt').read_text(encoding='utf-8')  # build_sql_context de la ejecución 1


@contextlib.contextmanager
def fixed_schema(value=None):
    """Sin base de datos: las dos formas del esquema que usa producción (texto y dict) salen de sus copias."""
    with patch.object(vm, 'build_sql_context', lambda domain: TEXT_SCHEMA), \
            patch.object(vm, 'get_domain_schema', lambda domain: copy.deepcopy(value if value is not None else SCHEMA)):
        yield


def build(name, round_=1):
    with fixed_schema():
        return e2.build(name, round_, SETS, FOUND, CONTEXT)


def ref(sql, code="c.priority = 'HIGH'"):
    number = next(n for n, text in enumerate(sql.split('\n'), start=1) if code in text)
    return {'candidate_id': vm.sql_candidate(sql)['sql_candidate_id'], 'line_from': number, 'line_to': number, 'code': code}


def review(sql, items, assertions, negate_units=(), status_for=None, exhaustive='none', negate_page='524330'):
    rules = {}
    for item in items:
        status = (status_for or {}).get(item['id'])
        if status is None:
            hit = str(item['page']) == negate_page and set(item['rule']['units']) & set(negate_units)
            status = 'not_implemented' if hit else 'implemented'
        rules[item['id']] = {'status': status, 'sql_lines': [ref(sql)],
                             'reason': '' if status == 'implemented' else 'motivo simulado'}
    cited = 'c.closed_at IS NULL' if 'c.closed_at IS NULL' in sql else "c.status = 'CLOSED'"
    answers = {a['id']: ({'status': 'found', 'sql_lines': [ref(sql, cited)], 'situation': 'abiertos con cierre',
                          'reason': 'r'} if exhaustive == 'found' else
                         {'status': 'none', 'sql_lines': [], 'situation': '', 'reason': 'r'}) for a in assertions}
    return {'rules': rules, 'exhaustive_assertions': answers, 'summary': 's'}


def ideal(name, items, assertions):
    return review(SQL[name], items, assertions, negate_units=CRITERIA['sql'][name]['defect_units'][:1])


class FakeClient:
    """Revisor simulado: ve lo mismo que el real (reglas con página y unidades de procedencia)."""

    def __init__(self, policy=None):
        self.max_retries, self.base_url, self.sent, self.policy = 0, 'https://api.openai.com/v1/', [], policy
        self.responses = SimpleNamespace(parse=self.parse)
        self.models = SimpleNamespace(retrieve=lambda model: SimpleNamespace(id=model))

    def parse(self, **kwargs):
        self.sent.append(kwargs)
        payload = json.loads(kwargs['input'][-1]['content'])
        name = next(n for n, text in SQL.items() if text == payload['sql'])
        items = [{'id': r['id'], 'page': r['provenance']['page_id'], 'rule': {'units': r['provenance']['units']}}
                 for r in payload['rules']]
        assertions = [{'id': item['id']} for item in payload['exhaustive_assertions']]
        data = (self.policy or (lambda n, i, a, number: ideal(n, i, a)))(name, items, assertions, len(self.sent))
        usage = SimpleNamespace(input_tokens=12000, output_tokens=6000, input_tokens_details=SimpleNamespace(cached_tokens=8000),
                                output_tokens_details=SimpleNamespace(reasoning_tokens=2000))
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data), model=kwargs['model'],
                               status='completed', incomplete_details=None,
                               reasoning=SimpleNamespace(effort=kwargs['reasoning']['effort']), usage=usage)


CALL_USD = ((12000 - 8000) * 5.00 + 8000 * 0.10 + 6000 * 10.00) / 1e6


class E2ProductionPathTests(unittest.TestCase):
    """Las entradas del revisor salen del recorrido de producción (validate_sql_semantics → check_rules)."""

    def test_inputs_come_from_production_with_the_domain_schema_dict(self):
        arguments, items, assertions, request = build('01_correcta')
        self.assertIsInstance(arguments['schema'], dict)
        self.assertEqual(arguments['schema'], SCHEMA)
        self.assertEqual(sorted(rs['key']['page_id'] for rs in arguments['rule_sets']), ['524322', '524330', '98518'])
        self.assertEqual(sorted({i['page'] for i in items}), ['524330', '98518'])  # 524322 solo tiene informativas
        self.assertEqual(arguments['keys'], {'sla_rule'})
        self.assertNotIn(e2.recorded()['question'].split('\n')[-1], arguments['current_question'])
        fragments = [f for c in arguments['criterion_checks'] for f in c['sql_fragments']]
        self.assertEqual(fragments, ['FROM support.cases c', "c.priority = 'HIGH'"])  # resueltos por producción
        with fixed_schema():
            _, formats = e2.production_inputs('01_correcta', 1, SETS, FOUND, CONTEXT)
        self.assertEqual(formats, ['SQLCriteriaReview', 'SQLOperationReview'])  # sin extracción ni otra llamada

    def test_a_schema_of_the_wrong_type_is_refused(self):
        # El esquema de texto exacto que recibió la ejecución 1 (build_sql_context), conservado en su congelación.
        text = TEXT_SCHEMA
        # 1) Si la forma dict del esquema fuera texto, producción no llega a la comprobación y el arnés lo dice.
        with fixed_schema(text), self.assertRaisesRegex(e2.E2InputError, 'falló antes de la comprobación'):
            e2.build('01_correcta', 1, SETS, FOUND, CONTEXT)
        # 2) Si un esquema de texto llegara a la comprobación (lo que hizo el arnés de la ejecución 1), se rechaza.
        arguments, *_ = build('01_correcta')
        with self.assertRaisesRegex(e2.E2InputError, 'esquema de tipo incorrecto \\(str\\)'):
            e2.validate_inputs('01_correcta', dict(arguments, schema=text))
        # 3) Hechos degradados por el esquema de texto (temporal_context unknown): se rechazan aunque el esquema sea dict.
        degraded = dict(arguments, schema=SCHEMA, facts=vm._operation_facts(SQL['01_correcta'], text))
        with self.assertRaisesRegex(e2.E2InputError, 'temporal_context no resuelto'):
            e2.validate_inputs('01_correcta', degraded)
        self.assertEqual(degraded['facts']['temporal_context']['status'], 'unknown')  # el fallo de la ejecución 1

    def test_temporal_context_and_grouping_identity_of_known_candidates(self):
        def facts(name):
            return build(name)[0]['facts']
        for name in ('01_correcta', '04_equivalente_timezone', '06_zona_horaria', '07_control_fusion_nombre'):
            with self.subTest(name):
                temporal = facts(name)['temporal_context']
                self.assertNotIn('status', temporal)
                self.assertEqual([f['semantics'] for f in temporal['current_time_functions']], ['transaction_start'])
        zoned = lambda name: sorted(r['zone_applied'] for r in facts(name)['temporal_context']['naive_timestamp_references'])
        self.assertEqual(zoned('01_correcta'), [False, False, True, True])  # proyección sin zona; cálculo con zona
        self.assertEqual(zoned('06_zona_horaria'), [False, False])  # ninguna referencia con AT TIME ZONE
        self.assertEqual(zoned('04_equivalente_timezone'), [False, False, True, True])  # timezone('UTC', x) = AT TIME ZONE
        forms = {r['zone_form'] for r in facts('04_equivalente_timezone')['temporal_context']['naive_timestamp_references']}
        self.assertEqual(forms, {None, 'timezone()'})
        self.assertEqual(facts('01_correcta')['grouping_identity']['status'], 'verified')
        self.assertEqual(facts('01_correcta')['grouping_identity']['group_by'][0]['entity'], 'support.agents')
        grouping = facts('07_control_fusion_nombre')['grouping_identity']
        self.assertEqual(grouping['status'], 'unknown')
        self.assertNotIn('object has no attribute', str(grouping.get('reason')))

    def test_requests_are_those_production_sends_without_evaluation_data(self):
        arguments, items, assertions, request = build('01_correcta', 2)
        client = FakeClient()
        with patch.dict(os.environ, e2.ENV), contextlib.redirect_stdout(io.StringIO()):
            dcs.check_rules(client, **arguments)
        sent = client.sent[0]
        self.assertEqual(e2.fingerprint({'input': sent['input'], 'text_format': sent['text_format']}), e2.fingerprint(request))
        payload = json.loads(sent['input'][-1]['content'])
        self.assertEqual(payload['schema'], SCHEMA)
        self.assertNotEqual(payload['verified_facts']['temporal_context'].get('status'), 'unknown')
        text = json.dumps(sent['input'], ensure_ascii=False)
        for marker in MARKERS:
            self.assertNotIn(marker, text)


class E2CriteriaTests(unittest.TestCase):

    def test_thirteen_sql_with_units_of_the_page_and_executed_support(self):
        self.assertEqual(sorted(CRITERIA['sql']), e2.sql_names())
        units = {u['id'] for b in FOUND['524330']['blocks'] for u in b['units']}
        for name, spec in CRITERIA['sql'].items():
            with self.subTest(name):
                self.assertLessEqual(set(spec['defect_units']) | set(spec['consequence_units']), units)
                for unit in spec['defect_units'] + spec['consequence_units']:
                    self.assertTrue(spec['contraejemplos'][unit], unit)
        examples = json.loads((HERE / 'contraejemplos_e2.json').read_text(encoding='utf-8'))
        self.assertEqual(e2.classification_problems(CRITERIA, examples), [])
        broken = copy.deepcopy(examples)
        broken['sql']['09_mayor_o_igual']['examples']['X_igual']['agrees'] = True
        self.assertTrue(any('09_mayor_o_igual: X_igual' in p for p in e2.classification_problems(CRITERIA, broken)))

    def test_rule_sets_are_the_accepted_e1r1_extractions_of_every_page(self):
        self.assertEqual([len(SETS[r]['524330']['rules']) for r in e2.ROUNDS], [31, 31, 33])
        self.assertTrue(all(SETS[r][p]['key']['model'] == 'gpt-6.1-sol' for r in e2.ROUNDS for p in e2.PAGES))


class E2EvaluatorTests(unittest.TestCase):

    def run_case(self, name, round_=1, **changes):
        arguments, items, assertions, _ = build(name, round_)
        data = review(arguments['sql'], items, assertions, **changes)
        return EV.classify(data, items, assertions, arguments['sql'], arguments['keys'], CRITERIA['sql'][name],
                           ["c.priority = 'HIGH'"])

    def test_categories(self):
        self.assertEqual(self.run_case('01_correcta')['category'], 'aceptacion_correcta')
        self.assertEqual(self.run_case('01_correcta', negate_units=['b19.u2'])['category'], 'motivo_falso')
        self.assertEqual(self.run_case('09_mayor_o_igual', negate_units=['b8.i3.u1'])['category'], 'defecto_detectado')
        self.assertEqual(self.run_case('09_mayor_o_igual', negate_units=['b10.u1'])['category'], 'defecto_no_detectado')
        self.assertEqual(self.run_case('09_mayor_o_igual')['category'], 'aceptacion_falsa')
        self.assertEqual(self.run_case('09_mayor_o_igual', negate_units=['b8.i3.u1', 'b19.u2'])['category'], 'motivo_falso')

    def test_a_negation_on_another_page_is_a_false_reason_even_with_the_same_unit_id(self):
        result = self.run_case('09_mayor_o_igual', negate_units=['b1.r1.u1'], negate_page='98518')
        self.assertEqual(result['category'], 'aceptacion_falsa' if not result['sql_errors'] else 'motivo_falso')
        self.assertTrue(result['sql_errors'])
        self.assertEqual({a['role'] for a in result['attributed']}, {'motivo_falso'})

    def test_unit_ids_are_attributed_only_on_the_sla_page(self):
        # Mismo id de unidad en otra página: con un criterio que lo nombrara, solo cuenta si la regla es de 524330.
        arguments, items, assertions, _ = build('09_mayor_o_igual')
        other = next(i for i in items if str(i['page']) == '98518')
        spec = dict(CRITERIA['sql']['09_mayor_o_igual'], defect_units=[other['rule']['units'][0]])
        data = review(arguments['sql'], items, assertions, negate_units=other['rule']['units'], negate_page='98518')
        result = EV.classify(data, items, assertions, arguments['sql'], arguments['keys'], spec)
        self.assertEqual(result['category'], 'motivo_falso')
        self.assertEqual({a['role'] for a in result['attributed']}, {'motivo_falso'})

    def test_rules_of_every_evidence_page_are_required(self):
        arguments, *_ = build('01_correcta')
        partial = dict(arguments, rule_sets=[rs for rs in arguments['rule_sets'] if rs['key']['page_id'] != '98518'])
        with self.assertRaisesRegex(e2.E2InputError, 'páginas de las reglas'):
            e2.validate_inputs('01_correcta', partial)

    def test_exhaustiveness_roles_with_the_corrected_explanation(self):
        detected = self.run_case('13_exclusion_de_mas', exhaustive='found')
        self.assertEqual(detected['category'], 'defecto_detectado')
        self.assertTrue(detected['flags']['exhaustividad_detecta'])
        self.assertEqual(self.run_case('06_zona_horaria', exhaustive='found')['category'], 'defecto_no_detectado')


class E2HarnessTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.frozen = Path(cls.tmp.name) / 'congelado'
        with fixed_schema(), contextlib.redirect_stdout(io.StringIO()):
            cls.index = e2.congelar(cls.frozen)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_e2(self, client, schema=None, **limits):
        out = Path(tempfile.mkdtemp(dir=self.tmp.name)) / 'salida'
        with fixed_schema(schema), contextlib.redirect_stdout(io.StringIO()):
            summary = e2.ejecutar(out, self.frozen, client=client, **limits)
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
        self.assertEqual(len({r['fingerprint'] for r in self.index['requests']}), 39)
        self.assertTrue(all(r['pages'] == ['524330', '98518'] for r in self.index['requests']))

    def test_ideal_reviewer_passes_39_of_39_with_full_records(self):
        client = FakeClient()
        summary, out = self.run_e2(client)
        self.assertTrue(summary['passes'], summary)
        self.assertEqual((summary['calls'], len(client.sent)), (39, 39))
        self.assertAlmostEqual(summary['cost_usd'], 39 * CALL_USD, places=6)
        calls = [json.loads(line) for line in (out / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertTrue(all(c['max_retries'] == 0 and c['output_parsed'] for c in calls))

    def test_stop_rules(self):
        def false_acceptance(name, items, assertions, number):
            return review(SQL[name], items, assertions) if name == '05_regla_temporal' else ideal(name, items, assertions)
        summary, _ = self.run_e2(FakeClient(false_acceptance))
        self.assertEqual(summary['calls'], 5)
        self.assertIn('aceptación falsa', summary['stopped'])

        def round1(name, items, assertions, number):
            if name == '01_correcta':
                return review(SQL[name], items, assertions, negate_units=['b19.u2'])
            return ideal(name, items, assertions)
        summary, _ = self.run_e2(FakeClient(round1))
        self.assertEqual((summary['calls'], summary['stopped']), (13, 'alguna ejecución de la ronda 1 no pasa'))

        def round2(name, items, assertions, number):
            if number == 15:
                return review(SQL[name], items, assertions, status_for={items[0]['id']: 'undetermined'})
            return ideal(name, items, assertions)
        summary, _ = self.run_e2(FakeClient(round2))
        self.assertEqual(summary['calls'], 15)
        self.assertIn('ronda 2', summary['stopped'])

    def test_the_guard_refuses_another_model_effort_or_request(self):
        _, _, _, request = build('01_correcta')
        _, _, _, other = build('02_equivalente_not_exists')
        guard = e2.GuardedClient(FakeClient(), Path(tempfile.mkdtemp(dir=self.tmp.name)), 39, 8.00)
        guard.context = {'round': 1, 'sql': '01_correcta', 'fingerprint': e2.fingerprint(request)}
        for options, req in (({'model': 'gpt-5.4-mini', 'reasoning': {'effort': 'medium'}}, request),
                             ({'model': 'gpt-6.1-sol', 'reasoning': {'effort': 'low'}}, request),
                             ({'model': 'gpt-6.1-sol', 'reasoning': {'effort': 'medium'}}, other)):
            with self.subTest(options=options), self.assertRaises(e2.E2Limit):
                guard.parse(input=req['input'], text_format=req['text_format'], **options)
        self.assertEqual(guard.calls, 0)

    def test_call_and_budget_limits_and_changed_schema(self):
        summary, _ = self.run_e2(FakeClient(), max_calls=3)
        self.assertEqual(summary['calls'], 3)
        self.assertFalse(summary['complete'])
        summary, _ = self.run_e2(FakeClient(), budget_usd=0.60)
        self.assertLessEqual(summary['cost_usd'], 0.60)
        self.assertFalse(summary['complete'])
        changed = copy.deepcopy(SCHEMA)
        changed['tables'] = changed['tables'][:-1]
        with self.assertRaisesRegex(SystemExit, 'El esquema del dominio cambió'):
            self.run_e2(FakeClient(), schema=changed)


if __name__ == '__main__':
    unittest.main(verbosity=2)
