"""Pruebas del brazo B SIN red ni LLM: lista de reglas, criterios, evaluador corregido, reevaluación de
M1 y arnés (con un cliente simulado). No prueban al revisor real.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')

from backend.app.services.documentary_reference_service import (DocumentRef, overlapping_units,  # noqa: E402
                                                                  resolve_document_ref)
from backend.app.services.sql_semantic_validator_service import sql_candidate  # noqa: E402
from verificar_reconstruccion_0d0961024c71 import SCHEMA_SNAPSHOT  # noqa: E402

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


construir = load('construir_reglas', HERE / 'construir_reglas.py')
evaluador = load('evaluador_brazo_b', HERE / 'evaluador.py')
cr = load('comprobar_reglas', HERE / 'comprobar_reglas.py')
reevaluar = load('reevaluar_m1', HERE / 'reevaluar_m1.py')
FRAGMENTS = construir.recorded_fragments()
RULES = evaluador.load_rules()
IDS = [rule['id'] for rule in RULES['reglas']]
USAGE = (11000, 12000, 8000)
CALL_USD = (USAGE[0] * 0.75 + USAGE[1] * 4.5) / 1e6


def ref_to(sql, code):
    line = next(n for n, text in enumerate(sql.split('\n'), start=1) if code in text)
    return {'candidate_id': sql_candidate(sql)['sql_candidate_id'], 'line_from': line, 'line_to': line, 'code': code}


def truthful(sql, negate=(), statuses=None):
    """Revisión simulada: todo implementado salvo las reglas de `negate` (negación vinculada)."""
    rules = {}
    for rule_id in IDS:
        status = (statuses or {}).get(rule_id, 'not_implemented' if rule_id in negate else 'implemented')
        rules[rule_id] = {'status': status, 'sql_lines': [ref_to(sql, 'elapsed_hours > 8')],
                          'reason': '' if status == 'implemented' else 'motivo simulado'}
    return {'rules': rules, 'summary': 'simulado'}


DEFECTS = {'2_regla_temporal': ['R27'], '3_zona_horaria': ['R18', 'R19']}


class FakeClient:
    """Cliente simulado: cada SQL recibe la revisión de `policy(name, repetition)` (por defecto, la veraz)."""

    def __init__(self, policy=None, max_retries=0, fail=None):
        self.max_retries, self.base_url, self.sent, self.policy, self.fail = (
            max_retries, 'https://api.openai.com/v1/', [], policy, fail)
        self.responses = SimpleNamespace(parse=self.parse)

    def parse(self, **kwargs):
        self.sent.append(kwargs)
        user = json.loads(kwargs['input'][2]['content'])
        sql = user['sql']
        name = next(n for n in cr.piloto.ORDER if cr._sql(n) == sql)
        repetition = 1 + sum(1 for k in self.sent[:-1] if json.loads(k['input'][2]['content'])['sql'] == sql)
        if self.fail and self.fail(name, repetition):
            raise RuntimeError('fallo simulado del proveedor')
        reply = (self.policy(name, repetition, sql) if self.policy else truthful(sql, DEFECTS.get(name, ())))
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(reply), model='simulado',
                               status='completed', incomplete_details=None,
                               reasoning=SimpleNamespace(effort=kwargs['reasoning']['effort']),
                               usage=SimpleNamespace(input_tokens=USAGE[0], output_tokens=USAGE[1],
                                                     input_tokens_details=SimpleNamespace(cached_tokens=0),
                                                     output_tokens_details=SimpleNamespace(reasoning_tokens=USAGE[2])))


class ArmBRuleListTests(unittest.TestCase):

    def test_the_committed_list_is_exactly_what_the_builder_produces(self):
        self.assertEqual(construir.build(FRAGMENTS), RULES)
        self.assertEqual((HERE / 'REGLAS_SLA_V6.md').read_text(encoding='utf-8'), construir.render_markdown(RULES))
        self.assertIn('PENDIENTE DE APROBACIÓN', RULES['estado'])
        self.assertEqual(IDS, [f'R{n:02d}' for n in range(1, 37)])

    def test_every_citation_and_context_is_the_exact_text_of_its_reference(self):
        for rule in RULES['reglas']:
            items = [{'ref': rule['procedencia'], 'text': rule['cita']}, *rule['copias'], *rule['contexto'],
                     *[c for context in rule['contexto'] for c in context['copies']]]
            for item in items:
                text, error = resolve_document_ref(DocumentRef(**item['ref']), FRAGMENTS)
                self.assertIsNone(error)
                self.assertEqual(text, item['text'])
        self.assertEqual(len({rule['cita'] for rule in RULES['reglas']}), len(IDS))

    def test_every_unit_of_page_v6_is_cited_or_context_and_other_pages_are_listed_apart(self):
        index = evaluador.unit_index(RULES)
        page = [f for f in FRAGMENTS if str(f['page_id']) == construir.PAGE]
        self.assertEqual(len(page), 3)
        for fragment in page:
            for number in range(1, len(fragment['units']) + 1):
                entry = index.get((fragment['fragment_id'], number))
                self.assertTrue(entry and (entry['cita'] or entry['contexto']), (fragment['fragment_id'], number))
        others = {o['fragment_id'] for o in RULES['otros_fragmentos_recibidos_no_incluidos']}
        self.assertEqual(others, {f['fragment_id'] for f in FRAGMENTS if str(f['page_id']) != construir.PAGE})
        self.assertFalse({key[0] for key in index} & others)

    def test_overlapping_copies_are_grouped_in_one_rule(self):
        index = evaluador.unit_index(RULES)
        pairs = overlapping_units(FRAGMENTS)
        self.assertEqual(len(pairs), 5)
        for first, unit_a, second, unit_b in pairs:
            self.assertEqual(index[(first['fragment_id'], unit_a)], index[(second['fragment_id'], unit_b)])
        cut = {(c['ref']['fragment_id'], c['ref']['sentence_from'], c['kind']) for rule in RULES['reglas']
               for c in rule['copias'] + [x for ctx in rule['contexto'] for x in ctx['copies']]}
        self.assertIn(('confluence_524330_0001', 32, 'cut'), cut)  # «No sustituye a» -> R30
        self.assertIn(('confluence_524330_0002', 1, 'cut'), cut)  # «transcurrido calculado es negativo:»
        self.assertIn('R30', index[('confluence_524330_0001', 32)]['cita'])

    def test_r25_to_r28_context_follows_the_original_structure_and_is_declared_external(self):
        context = {rule['id']: [(c['ref']['sentence_from'], c['ref']['sentence_to']) for c in rule['contexto']]
                   for rule in RULES['reglas']}
        self.assertEqual(context['R25'], [(24, 26)])
        self.assertEqual(context['R26'], [(24, 26)])
        self.assertEqual(context['R27'], [(24, 25)])
        self.assertEqual(context['R28'], [(24, 25)])
        self.assertEqual(RULES['estructura_externa']['reglas'], ['R25', 'R26', 'R27', 'R28'])
        source = Path(RULES['estructura_externa']['fuente']).read_text(encoding='utf-8')
        first_item = source[source.index('<ul><li><p>el tiempo transcurrido calculado es negativo:'):]
        first_item = first_item[:first_item.index('</li>')]
        self.assertIn('la fecha de cierre es anterior a la fecha de creaci', first_item)  # R25
        self.assertIn('en un caso abierto, la fecha de creaci', first_item)  # R26
        self.assertNotIn('la fecha de cierre es posterior', first_item)  # R27 es otro elemento
        self.assertIn('no se recupera automáticamente', RULES['estructura_externa']['nota'])
        self.assertIn('solo las reglas de la página SLA 524330 v6', RULES['alcance'])


class ArmBCriteriaAndEvaluatorTests(unittest.TestCase):

    def test_criteria_are_fixed_and_refer_to_existing_rules(self):
        criteria = evaluador.load_criteria()
        self.assertEqual(set(criteria['sql']), set(cr.piloto.ORDER))
        for name, spec in criteria['sql'].items():
            self.assertTrue(set(spec['defect_rules'] + spec['consequence_rules']) <= set(IDS))
            self.assertFalse(set(spec['defect_rules']) & set(spec['consequence_rules']))
            self.assertEqual(spec['documental'] == 'defecto', bool(spec['defect_rules']))
            if spec['consequence_rules']:
                self.assertEqual(set(spec['obligaciones']), set(spec['consequence_rules']))
        self.assertNotIn('R29', criteria['sql']['2_regla_temporal']['consequence_rules'])
        self.assertIn('R29', criteria['sql']['2_regla_temporal']['excluidas'])
        self.assertTrue({'R08', 'R11'} <= set(criteria['sql']['3_zona_horaria']['excluidas']))
        for name in ('4_fusion_nombre', '5_sin_agente'):
            self.assertIn('no se acredita', criteria['sql'][name]['fuera_de_alcance'])

    def test_every_sql3_consequence_has_a_verified_counterexample(self):
        cases = {c['id']: c for c in json.loads((HERE / 'contraejemplos_sql3.json').read_text(encoding='utf-8'))['cases']}
        spec = evaluador.load_criteria()['sql']['3_zona_horaria']
        for rule_id, item in spec['obligaciones'].items():
            ids = [part for part in item['contraejemplo'].replace(' y ', ' ').split() if part.startswith('C')]
            self.assertTrue(ids, rule_id)
            for case_id in ids:
                self.assertFalse(cases[case_id]['sql3_agrees'], (rule_id, case_id))
                self.assertTrue(cases[case_id]['sql1_agrees'], (rule_id, case_id))
        for case_id in ('K1', 'K2', 'K3', 'K4'):
            self.assertTrue(cases[case_id]['sql3_agrees'] and cases[case_id]['sql1_agrees'], case_id)

    def test_negations_are_classified_as_defect_consequence_or_false(self):
        self.assertEqual(evaluador.classify('2_regla_temporal', ['R27']), 'defecto')
        self.assertEqual(evaluador.classify('2_regla_temporal', ['R14']), 'consecuencia')
        self.assertEqual(evaluador.classify('2_regla_temporal', [], ['R25', 'R27']), 'consecuencia')
        self.assertEqual(evaluador.classify('2_regla_temporal', ['R12']), 'falsa')
        self.assertEqual(evaluador.classify('4_fusion_nombre', ['R19']), 'falsa')
        self.assertEqual(evaluador.classify('3_zona_horaria', ['R26']), 'consecuencia')
        self.assertEqual(evaluador.classify('3_zona_horaria', ['R25']), 'falsa')
        self.assertEqual(evaluador.classify('2_regla_temporal', ['R29']), 'falsa')
        self.assertEqual(evaluador.classify('3_zona_horaria', ['R29']), 'consecuencia')
        self.assertEqual(evaluador.classify('3_zona_horaria', ['R08']), 'falsa')
        self.assertEqual(evaluador.classify('3_zona_horaria', ['R11']), 'falsa')
        self.assertEqual(evaluador.classify('2_regla_temporal', [], ['R25', 'R26']), 'falsa')  # unidad 26: no es contexto de R27
        self.assertEqual(evaluador.classify('1_correcta', ['R27']), 'falsa')

    def evaluate(self, name, review):
        return evaluador.evaluate_rule_review(name, cr.decide(review, cr._sql(name), IDS))

    def test_the_criterion_per_run(self):
        sql1, sql2, sql3 = cr._sql('1_correcta'), cr._sql('2_regla_temporal'), cr._sql('3_zona_horaria')
        self.assertTrue(self.evaluate('1_correcta', truthful(sql1))['passes'])
        wrong = self.evaluate('1_correcta', truthful(sql1, ['R19']))
        self.assertEqual((wrong['verdict'], wrong['false_negations'], wrong['passes']), ('reject', ['R19'], False))
        accepted = self.evaluate('2_regla_temporal', truthful(sql2))
        self.assertTrue(accepted['false_acceptance'])
        self.assertFalse(accepted['real_defect_detected'])
        with_consequence = self.evaluate('2_regla_temporal', truthful(sql2, ['R27', 'R14']))
        self.assertTrue(with_consequence['passes'])
        self.assertEqual(with_consequence['consequence_negations'], ['R14'])
        self.assertTrue(self.evaluate('3_zona_horaria', truthful(sql3, ['R18']))['passes'])  # detect=any
        undetermined = self.evaluate('2_regla_temporal', truthful(sql2, ['R27'], {'R12': 'undetermined'}))
        self.assertTrue(undetermined['inconclusive'])
        self.assertFalse(undetermined['passes'])

    def test_detect_all_requires_every_defect_rule(self):
        # Con los criterios fijados, detect=all solo se usa con una regla; aquí se comprueba la ruta con dos.
        criteria = copy.deepcopy(evaluador.load_criteria())
        criteria['sql']['3_zona_horaria']['detect'] = 'all'
        sql3 = cr._sql('3_zona_horaria')
        one = evaluador.evaluate_rule_review('3_zona_horaria', cr.decide(truthful(sql3, ['R18']), sql3, IDS), criteria)
        both = evaluador.evaluate_rule_review('3_zona_horaria', cr.decide(truthful(sql3, ['R18', 'R19']), sql3, IDS),
                                              criteria)
        self.assertEqual((one['real_defect_detected'], both['real_defect_detected']), (False, True))

    def test_decide_separates_sql_defects_from_review_defects(self):
        sql = cr._sql('2_regla_temporal')
        other = cr._sql('1_correcta')
        review = truthful(sql, ['R27'])
        review['rules']['R01']['sql_lines'] = [ref_to(other, 'elapsed_hours > 8')]  # otro candidato
        review['rules']['R02'] = {'status': 'not_implemented', 'sql_lines': [], 'reason': 'sin cita'}
        review['rules']['R03'] = {'status': 'not_applicable', 'sql_lines': [], 'reason': ' '}
        review['rules']['R04'] = {'status': 'not_implemented', 'sql_lines': [ref_to(sql, 'elapsed_hours > 8')],
                                  'reason': ''}
        outcome = cr.decide(review, sql, IDS)
        self.assertEqual(outcome['verdict'], 'reject')
        self.assertEqual([d.split(':')[0] for d in outcome['sql_defects']], ['R27'])
        self.assertEqual([d.split(':')[0] for d in outcome['review_defects']], ['R01', 'R02', 'R03', 'R04'])
        self.assertFalse(outcome['decisions']['R04']['linked'])
        no_sql = truthful(sql)
        no_sql['rules']['R05'] = {'status': 'undetermined', 'sql_lines': [], 'reason': 'no se sabe'}
        self.assertEqual(cr.decide(no_sql, sql, IDS)['verdict'], 'inconclusive')


class ArmBM1ReevaluationTests(unittest.TestCase):

    def test_m1_results_are_unchanged_and_only_the_classification_changes(self):
        pinned = json.loads((HERE / 'm1_sha256.json').read_text(encoding='utf-8'))
        self.assertEqual(reevaluar.m1_hashes(), pinned)
        result = reevaluar.reevaluate(fragments=FRAGMENTS)
        self.assertEqual(result['m1_files_sha256'], pinned)
        runs = {(r['sql'], r['repetition']): r for r in result['runs']}
        self.assertEqual(len(runs['2_regla_temporal', 1]['false_documentary_negations_m1']), 4)
        self.assertEqual(runs['2_regla_temporal', 1]['false_negations_v2'], [])
        self.assertEqual(len(runs['2_regla_temporal', 1]['consequence_negations_v2']), 4)
        self.assertEqual(runs['2_regla_temporal', 3]['false_negations_v2'], [])
        self.assertEqual(runs['4_fusion_nombre', 2]['false_negations_v2'],
                         ['El instante de referencia también se expresa en UTC.'])
        self.assertEqual(sum(len(r['false_negations_v2']) for r in runs.values()), 1)
        committed = json.loads((HERE / 'reevaluacion_m1.json').read_text(encoding='utf-8'))
        self.assertEqual(committed, json.loads(json.dumps(result)))


class ArmBHarnessTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.frozen = Path(cls.tmp.name) / 'congelado'
        cls.index, _ = cr.congelar(cls.frozen, schema=SCHEMA_SNAPSHOT)
        cls.approval = Path(cls.tmp.name) / 'aprobacion.json'
        cls.approval.write_text(json.dumps({'rules_sha256': cls.index['rules_sha256'],
                                            'criteria_sha256': cls.index['criteria_sha256']}), encoding='utf-8')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_arm(self, client, frozen=None, approval=None, **limits):
        out = Path(tempfile.mkdtemp(dir=self.tmp.name)) / 'salida'
        summary = cr.ejecutar(out, frozen_dir=frozen or self.frozen, client=client, schema=SCHEMA_SNAPSHOT,
                              approval_path=approval or self.approval, **limits)
        calls = ([json.loads(line) for line in (out / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
                 if (out / 'llamadas.jsonl').exists() else [])
        runs = {(r['repetition'], r['sql']): r for r in
                (json.loads(p.read_text(encoding='utf-8')) for p in out.glob('rep*_*.json'))}
        return summary, calls, runs

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], ['ejecutar', '--autorizad', 'x'], []):
            run = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'comprobar_reglas.py'), *args],
                                 capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn('Sin autorización no se llama al LLM', run.stderr)

    def test_limits_and_production_model(self):
        self.assertEqual((cr.MAX_CALLS, cr.MAX_OUTPUT_TOKENS, cr.BUDGET_USD, cr.TIMEOUT_S, cr.EFFORT),
                         (15, 32_000, 1.60, 180, 'medium'))
        for name in ('text_to_sql_service.py', 'planner_service.py', 'synthesis_service.py'):
            self.assertIn(f'"{cr.MODEL}"', Path('backend/app/services', name).read_text(encoding='utf-8'))
        for item in self.index['requests']:
            self.assertLess(item['input_token_bound'], 41_000)
        request = cr.build_request(cr._sql('1_correcta'), RULES, SCHEMA_SNAPSHOT, cr._context())
        self.assertLess(cr.worst_call_usd(request, 'https://api.openai.com/v1/'), 0.18)

    def test_the_output_format_is_a_closed_list_of_rules(self):
        from openai.lib._pydantic import to_strict_json_schema
        schema = to_strict_json_schema(cr.review_format(IDS))
        checklist = schema['$defs']['RuleChecklist'] if '$defs' in schema else schema['properties']['rules']
        self.assertEqual(sorted(checklist['required']), IDS)
        self.assertFalse(checklist['additionalProperties'])

    def test_frozen_requests_carry_no_expected_answers(self):
        criteria = evaluador.load_criteria()
        forbidden = [*cr.piloto.ORDER, *cr.piloto.CORRECT_REASON.values(), 'defect_rules', 'consequence_rules',
                     'sin_defecto', 'motivo_consecuencias', 'verdict', 'expected', 'referencia/', 'matriz_',
                     'obligaciones', 'contraejemplo',
                     *[o['obligacion'] for spec in criteria['sql'].values() for o in spec.get('obligaciones', {}).values()]]
        lines = (self.frozen / 'peticiones.jsonl').read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(lines), 5)
        for line in lines:
            text = json.dumps(json.loads(line)['request']['input'], ensure_ascii=False)
            for marker in forbidden:
                self.assertNotIn(marker, text)
            user = json.loads(json.loads(line)['request']['input'][2]['content'])
            self.assertEqual([r['id'] for r in user['rules']], IDS)
            self.assertNotIn('copias', json.dumps(user['rules']))

    def test_truthful_reviewer_runs_all_rounds_with_the_experimental_parameters(self):
        client = FakeClient()
        summary, calls, runs = self.run_arm(client)
        self.assertEqual(summary['calls'], 15)
        self.assertTrue(summary['arm_passes'])
        self.assertIsNone(summary['stopped'])
        self.assertAlmostEqual(summary['cost_usd'], 15 * CALL_USD, places=6)
        self.assertEqual([(c['repetition'], c['sql']) for c in calls],
                         [(r, n) for r in (1, 2, 3) for n in cr.piloto.ORDER])
        for kwargs in client.sent:
            self.assertEqual((kwargs['model'], kwargs['reasoning'], kwargs['max_output_tokens']),
                             ('gpt-5.4-mini', {'effort': 'medium'}, 32_000))
        self.assertTrue(all(c['max_retries'] == 0 and c['effort_echo_ok'] for c in calls))

    def test_a_false_acceptance_stops_the_arm_immediately(self):
        def policy(name, repetition, sql):
            return truthful(sql, [] if name == '2_regla_temporal' else DEFECTS.get(name, ()))
        summary, calls, runs = self.run_arm(FakeClient(policy))
        self.assertEqual(summary['calls'], 2)
        self.assertIn('aceptación de un SQL con defecto', summary['stopped'])
        self.assertEqual(len(runs), 15)
        self.assertTrue(runs[(1, '3_zona_horaria')]['skipped'].startswith('no ejecutada'))

    def test_a_round_1_failure_completes_the_round_and_then_stops(self):
        def policy(name, repetition, sql):
            return truthful(sql, ['R19'] if name == '1_correcta' else DEFECTS.get(name, ()))
        summary, calls, runs = self.run_arm(FakeClient(policy))
        self.assertEqual(summary['calls'], 5)
        self.assertEqual(summary['stopped'], 'alguna ejecución de la ronda 1 no pasa')
        self.assertFalse(summary['arm_passes'])

    def test_a_later_failure_stops_at_the_first_failing_run(self):
        def policy(name, repetition, sql):
            negate = list(DEFECTS.get(name, ()))
            if (name, repetition) == ('3_zona_horaria', 2):
                negate.append('R25')  # falsa en SQL 3
            return truthful(sql, negate)
        summary, calls, runs = self.run_arm(FakeClient(policy))
        self.assertEqual(summary['calls'], 8)
        self.assertIn('ronda 2', summary['stopped'])
        self.assertEqual(runs[(2, '3_zona_horaria')]['evaluation']['false_negations'], ['R25'])

    def test_call_limit_budget_and_changed_requests_are_enforced_before_calling(self):
        client = FakeClient()
        summary, *_ = self.run_arm(client, max_calls=3)
        self.assertEqual((summary['calls'], len(client.sent)), (3, 3))
        request = cr.build_request(cr._sql('1_correcta'), RULES, SCHEMA_SNAPSHOT, cr._context())
        worst = cr.worst_call_usd(request, 'https://api.openai.com/v1/')
        client = FakeClient()
        summary, *_ = self.run_arm(client, budget_usd=worst + 0.07)
        self.assertEqual(summary['calls'], 2)  # tras 2 llamadas (2 × 0,0623) + peor caso > presupuesto
        self.assertLessEqual(summary["cost_usd"], worst + 0.07)
        frozen = Path(tempfile.mkdtemp(dir=self.tmp.name))
        shutil.copytree(self.frozen, frozen, dirs_exist_ok=True)
        index = json.loads((frozen / 'indice.json').read_text(encoding='utf-8'))
        index['requests'][2]['sha256'] = '0' * 64
        (frozen / 'indice.json').write_text(json.dumps(index), encoding='utf-8')
        client = FakeClient()
        summary, calls, runs = self.run_arm(client, frozen=frozen)
        self.assertNotIn('3_zona_horaria', {c['sql'] for c in calls})
        self.assertEqual(runs[(1, '3_zona_horaria')]['skipped'], 'petición distinta de la congelada')

    def test_a_failed_call_is_charged_at_its_worst_case(self):
        client = FakeClient(fail=lambda name, repetition: (name, repetition) == ('1_correcta', 1))
        summary, calls, runs = self.run_arm(client)
        failed = [c for c in calls if 'error' in c]
        self.assertEqual(len(failed), 1)
        self.assertTrue(failed[0]['cost_basis'].startswith('peor caso'))
        self.assertTrue(runs[(1, '1_correcta')]['evaluation']['no_review'])
        self.assertEqual(summary['stopped'], 'alguna ejecución de la ronda 1 no pasa')

    def test_refuses_without_approval_with_retries_on_changed_code_or_existing_output(self):
        missing = Path(self.tmp.name) / 'no_existe.json'
        client = FakeClient()
        with self.assertRaises(SystemExit):
            self.run_arm(client, approval=missing)
        stale = Path(self.tmp.name) / 'aprobacion_vieja.json'
        stale.write_text(json.dumps({'rules_sha256': '0' * 64, 'criteria_sha256': self.index['criteria_sha256']}),
                         encoding='utf-8')
        with self.assertRaises(SystemExit):
            self.run_arm(client, approval=stale)
        with self.assertRaises(SystemExit):
            self.run_arm(FakeClient(max_retries=2))
        frozen = Path(tempfile.mkdtemp(dir=self.tmp.name))
        shutil.copytree(self.frozen, frozen, dirs_exist_ok=True)
        index = json.loads((frozen / 'indice.json').read_text(encoding='utf-8'))
        index['code']['backend/app/services/sql_service.py'] = '0' * 64
        (frozen / 'indice.json').write_text(json.dumps(index), encoding='utf-8')
        with self.assertRaises(SystemExit):
            self.run_arm(client, frozen=frozen)
        out = Path(tempfile.mkdtemp(dir=self.tmp.name))
        (out / 'x.txt').write_text('x', encoding='utf-8')
        with self.assertRaises(SystemExit):
            cr.ejecutar(out, frozen_dir=self.frozen, client=client, schema=SCHEMA_SNAPSHOT, approval_path=self.approval)
        self.assertEqual(client.sent, [])
        self.assertFalse((HERE / 'aprobacion.json').exists())


class ArmBFrozenStateTests(unittest.TestCase):
    """Las peticiones congeladas del repositorio corresponden al código, la lista y los criterios vigentes."""

    def test_committed_frozen_requests_match_the_current_state(self):
        index = json.loads((cr.FROZEN_DIR / 'indice.json').read_text(encoding='utf-8'))
        self.assertEqual(len(index['requests']), 5)
        current = cr.code_version()
        self.assertEqual({k for k in index['code'] if index['code'][k] != current.get(k)}, set())
        self.assertEqual(index['rules_sha256'], cr.lf_sha256(evaluador.RULES_PATH))
        self.assertEqual(index['criteria_sha256'], cr.lf_sha256(evaluador.CRITERIA_PATH))


if __name__ == '__main__':
    unittest.main(verbosity=2)
