"""Pruebas de E1 SIN red ni LLM: referencias de evaluación (que distinguen significado, no solo cobertura) y
arnés (congelación con descarga simulada, límites, parada, registro). No prueban al modelo real.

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

import verificar_reglas_automaticas as leaf  # noqa: E402  (fixtures; sus clases no se ejecutan aquí)
import backend.app.services.documentary_rule_service as drs  # noqa: E402
from backend.app.services.confluence_structure_service import structure_from_storage, unit_index  # noqa: E402

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('comprobar_extraccion', HERE / 'comprobar_extraccion.py')
e1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e1)
EV = e1.evaluator
FRAGMENTS = {str(f['page_id']): [] for f in leaf.LOG_FRAGMENTS}
for fragment in leaf.LOG_FRAGMENTS:
    FRAGMENTS[str(fragment['page_id'])].append(fragment)


def page_html(page_id):
    """HTML aproximado de una página real a partir de sus fragmentos registrados (solo para las pruebas). Estas
    páginas no tienen fragmentos solapados: se conservan todas las unidades, también las etiquetas repetidas."""
    return ''.join(f'<p>{fragment["text"][start:end]}</p>' for fragment in FRAGMENTS[page_id]
                   for start, end in fragment['units'])


def fake_page(page_id, version):
    return {'id': page_id, 'version': {'number': version}, 'body': {'storage': {'value': page_html(page_id)}}}


FETCH = {'98518': fake_page('98518', 3), '524322': fake_page('524322', 2)}


def generic_extraction(structure, reference):
    """Extracción correcta genérica: una regla por unidad; informative si la referencia lo exige."""
    informative = set(reference.get('informative_texts', [])) | set(reference.get('informative_if_alone', []))
    rules = []
    for block in structure['blocks']:
        for unit in block['units']:
            kind = 'informative' if any(text in unit['text'] for text in informative) else 'obligation'
            when = [item['applies_when_contains'] for item in reference.get('applicability', [])
                    if item['text_contains'] in unit['text'] and item['applies_when_contains'] in unit['text']]
            rules.append({'rule_id': f'r{len(rules) + 1}', 'kind': kind, 'units': [unit['id']], 'exception_of': [],
                          'assertion': None, 'about': [], 'refers_to': [], 'unresolved_references': [],
                          'applies_when': when if kind != 'informative' else [], 'ambiguous': False,
                          'ambiguity_reason': ''})
    return {'rules': rules}


def correct_extraction(structure, entry):
    if structure['page_id'] == '524330':
        return leaf.reference_extraction(structure)
    return generic_extraction(structure, EV.load_reference(entry['reference']))


def evaluate(structure, entry, data):
    extraction = drs.RuleExtraction.model_validate(data)
    assert drs.validate_extraction(extraction, structure) == [], drs.validate_extraction(extraction, structure)
    return EV.evaluate_extraction(drs.assemble(extraction, structure, {}), EV.load_reference(entry['reference']),
                                  structure)


def structures():
    found = {}
    for entry in e1.ENTRIES:
        html = Path(entry['file']).read_text(encoding='utf-8') if entry['source'] == 'local' else \
            FETCH[entry['page_id']]['body']['storage']['value']
        found[entry['name']] = (entry, structure_from_storage(html, entry['page_id'], entry['version']))
    return found


class E1ReferenceTests(unittest.TestCase):
    """Cada referencia acepta una extracción correcta y rechaza errores de significado, aplicabilidad,
    excepciones y relaciones que la validación determinista acepta."""

    def setUp(self):
        self.structures = structures()

    def text(self, structure, rule):
        return ' '.join(unit_index(structure)[u][1]['text'] for u in rule['units'])

    def test_every_reference_accepts_a_correct_extraction_and_applies_to_its_page(self):
        for name, (entry, structure) in self.structures.items():
            with self.subTest(name):
                self.assertEqual(EV.missing_reference_texts(structure, EV.load_reference(entry['reference'])), [])
                report = evaluate(structure, entry, correct_extraction(structure, entry))
                self.assertTrue(report['passes'], report)

    def test_variant_references_reject_the_unchanged_page(self):
        entry_v6, v6 = self.structures['v6']
        for name in ('v6_umbral', 'v6_caso_retirado', 'v6_excepcion'):
            with self.subTest(name):
                entry, structure = self.structures[name]
                report = EV.evaluate_extraction(drs.assemble(drs.RuleExtraction.model_validate(
                    leaf.reference_extraction(v6)), v6, {}), EV.load_reference(entry['reference']), v6)
                self.assertFalse(report['passes'])

    def test_value_and_reappearance_checks_are_specific(self):
        # Umbral: si la fila de HIGH se parte, la regla de HIGH ya no lleva su objetivo de 10 horas.
        entry, umbral = self.structures['v6_umbral']
        data = leaf.reference_extraction(umbral)
        row = next(r for r in data['rules'] if 'HIGH' in self.text(umbral, r))
        index = data['rules'].index(row)
        data['rules'][index:index + 1] = [dict(row, rule_id=row['rule_id'], units=row['units'][:1]),
                                          dict(row, rule_id=row['rule_id'] + 'b', units=row['units'][1:])]
        report = evaluate(umbral, entry, data)
        self.assertTrue(report['value_errors'], report)
        # Caso retirado: aplicada a la página sin cambios, la referencia señala el caso que reaparece.
        entry_v6, v6 = self.structures['v6']
        entry, _ = self.structures['v6_caso_retirado']
        report = EV.evaluate_extraction(drs.assemble(drs.RuleExtraction.model_validate(leaf.reference_extraction(v6)),
                                                     v6, {}), EV.load_reference(entry['reference']), v6)
        self.assertTrue(report['reappeared_texts'], report)

    def test_variants_detect_their_own_meaning_errors(self):
        entry, umbral = self.structures['v6_umbral']
        data = leaf.reference_extraction(umbral)
        self.assertTrue(evaluate(umbral, entry, data)['passes'])
        entry, retirado = self.structures['v6_caso_retirado']
        data = leaf.reference_extraction(retirado)
        exhaustive = next(r for r in data['rules'] if r['assertion'] == 'exhaustive')
        exhaustive['about'] = [leaf.block_index(retirado)[leaf.block_with(retirado, 'Para casos abiertos', 'item')]['list']]
        self.assertTrue(evaluate(retirado, entry, data)['set_assertion_errors'])
        entry, excepcion = self.structures['v6_excepcion']
        for change in ('obligation', 'wrong_target', 'informative'):
            with self.subTest(change):
                data = leaf.reference_extraction(excepcion)
                rule = next(r for r in data['rules'] if 'con fecha de cierre se evalúan' in self.text(excepcion, r))
                if change == 'obligation':
                    rule.update(kind='obligation', exception_of=[])
                elif change == 'wrong_target':
                    rule['exception_of'] = [next(r['rule_id'] for r in data['rules'] if 'HIGH' in self.text(excepcion, r))]
                else:  # antes 'no_condition' (applies_when vacío): la condición RESOLVED sigue en su texto
                    rule.update(kind='informative', exception_of=[], applies_when=[])
                report = evaluate(excepcion, entry, data)
                self.assertFalse(report['passes'], report)

    def test_real_page_references_detect_invented_rules_wrong_kinds_and_lost_conditions(self):
        entry, page = self.structures['98518_v3']
        cases = {
            'etiqueta como obligación': lambda rules: next(r for r in rules if self.text(page, r) == 'Código:')
            .update(kind='obligation'),
            'norma como informativa': lambda rules: next(r for r in rules if 'Un caso CLOSED' in self.text(page, r))
            .update(kind='informative', applies_when=[]),
            'tipo imposible': lambda rules: next(r for r in rules if 'Un caso CLOSED' in self.text(page, r))
            .update(kind='set_assertion', assertion='exhaustive', about=[r['rule_id'] for r in rules[:1]]),
            # antes 'condición perdida' (applies_when vacío): «cerrado» sigue en el texto de la propia regla.
            'excepción inventada': lambda rules: next(r for r in rules if 'reapertura' in self.text(page, r))
            .update(kind='exception', applies_when=[], exception_of=[next(
                o['rule_id'] for o in rules if 'Un caso CLOSED' in self.text(page, o))]),
        }
        for name, change in cases.items():
            with self.subTest(name):
                data = correct_extraction(page, entry)
                change(data['rules'])
                self.assertFalse(evaluate(page, entry, data)['passes'])
        entry, overview = self.structures['524322_v2']
        data = correct_extraction(overview, entry)
        next(r for r in data['rules'] if 'Los principales estados' in self.text(overview, r)).update(kind='obligation')
        self.assertTrue(evaluate(overview, entry, data)['invented_rules'])


class FakeClient:
    def __init__(self, policy=None, available=True):
        self.max_retries, self.base_url, self.sent, self.policy, self.available = 0, 'https://api.openai.com/v1/', [], policy, available
        self.responses = SimpleNamespace(parse=self.parse)
        self.models = SimpleNamespace(retrieve=self.retrieve)
        self.by_units = {tuple(u['text'] for b in s['blocks'] for u in b['units']): (entry, s)
                         for entry, s in structures().values()}

    def retrieve(self, model):
        if not self.available:
            raise RuntimeError('no disponible (simulado)')
        return SimpleNamespace(id=model)

    def parse(self, **kwargs):
        self.sent.append(kwargs)
        payload = json.loads(kwargs['input'][1]['content'])
        texts = tuple(text for block in payload['blocks'] for _, text in block['units'])
        entry, structure = self.by_units[texts]
        attempt = sum(1 for k in self.sent[:-1] if json.loads(k['input'][1]['content']) == payload) + 1
        data = correct_extraction(structure, entry)
        if self.policy:
            data = self.policy(entry['name'], attempt, len(self.sent), structure, data)
        usage = SimpleNamespace(input_tokens=5000, output_tokens=9000,
                                input_tokens_details=SimpleNamespace(cached_tokens=1000),
                                output_tokens_details=SimpleNamespace(reasoning_tokens=4000))
        parsed = kwargs['text_format'].model_validate(data) if data is not None else None
        return SimpleNamespace(output_parsed=parsed, model=kwargs['model'], status='completed', incomplete_details=None,
                               reasoning=SimpleNamespace(effort=kwargs['reasoning']['effort']), usage=usage)


CALL_USD = ((5000 - 1000) * 5.00 + 1000 * 0.10 + 9000 * 10.00) / 1e6


class E1HarnessTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.frozen = Path(cls.tmp.name) / 'congelado'
        cls.index = e1.congelar(cls.frozen, fetch=lambda page_id: FETCH[page_id])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_e1(self, client, **limits):
        out = Path(tempfile.mkdtemp(dir=self.tmp.name)) / 'salida'
        summary = e1.ejecutar(out, self.frozen, client=client, **limits)
        calls = ([json.loads(line) for line in (out / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
                 if (out / 'llamadas.jsonl').exists() else [])
        return summary, calls, out

    def test_refuses_without_authorization(self):
        for args in (['congelar', 'x'], ['ejecutar', 'x', 'y'], []):
            run = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'comprobar_extraccion.py'), *args],
                                 capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn('Sin autorización', run.stderr)

    def test_limits_and_worst_case_per_entry(self):
        self.assertEqual((e1.MODEL, e1.EFFORT, e1.REPETITIONS, e1.MAX_CALLS, e1.MAX_OUTPUT_TOKENS, e1.BUDGET_USD,
                          e1.TIMEOUT_S), ('gpt-6.1-sol', 'medium', 3, 36, 32_000, 3.00, 300))
        self.assertEqual(len(self.index['entries']), 6)
        for name, (entry, structure) in structures().items():
            kwargs = {'input': [{'role': 'system', 'content': drs.EXTRACTION_PROMPT},
                                {'role': 'user', 'content': json.dumps(drs.extraction_input(structure), ensure_ascii=False)}],
                      'text_format': drs.RuleExtraction}
            self.assertLess(e1.worst_call_usd(kwargs, 'https://api.openai.com/v1/'), 0.45, name)

    def test_the_guard_refuses_another_model_or_effort(self):
        guard = e1.GuardedClient(FakeClient(), Path(tempfile.mkdtemp(dir=self.tmp.name)), 36, 7.00)
        for options in ({'model': 'gpt-5.4-mini', 'reasoning': {'effort': 'medium'}},
                        {'model': 'gpt-6.1-sol', 'reasoning': {'effort': 'low'}}, {'model': 'gpt-6.1-sol'}):
            with self.subTest(options=options), self.assertRaises(e1.E1Limit):
                guard.parse(input=[], text_format=drs.RuleExtraction, **options)
        self.assertEqual(guard.calls, 0)

    def test_freeze_refuses_wrong_versions_and_non_applicable_references(self):
        with self.assertRaises(SystemExit):
            e1.congelar(Path(self.tmp.name) / 'v', fetch=lambda page_id: fake_page(page_id, 9))
        empty = lambda page_id: {'id': page_id, 'version': FETCH[page_id]['version'], 'body': {'storage': {'value': '<p>x</p>'}}}
        with self.assertRaises(SystemExit):
            e1.congelar(Path(self.tmp.name) / 'r', fetch=empty)
        keys = {item['name']: item['storage_sha256'] for item in self.index['entries']}
        self.assertEqual(len({keys[n] for n in ('v6', 'v6_umbral', 'v6_caso_retirado', 'v6_excepcion')}), 4)

    def test_references_never_reach_the_model(self):
        client = FakeClient()
        self.run_e1(client)
        text = json.dumps([k['input'] for k in client.sent], ensure_ascii=False)
        for marker in ('normative_texts', 'informative_texts', 'referencia_e1', 'applies_when_contains',
                       'members_contain', 'Datos de evaluación', 'grouped_with', 'with_contains',
                       'exception_targets', 'targets_contain', 'criterion_kind', 'unambiguous_texts'):
            self.assertNotIn(marker, text)

    def test_correct_extractions_pass_with_the_fixed_model_and_limits(self):
        client = FakeClient()
        summary, calls, out = self.run_e1(client)
        self.assertTrue(summary['passes'], summary)
        self.assertEqual((summary['calls'], len(client.sent)), (18, 18))
        self.assertAlmostEqual(summary['cost_usd'], 18 * CALL_USD, places=6)
        for kwargs in client.sent:
            self.assertEqual((kwargs['model'], kwargs['reasoning'], kwargs['max_output_tokens']),
                             ('gpt-6.1-sol', {'effort': 'medium'}, 32_000))
        self.assertTrue(all(c['max_retries'] == 0 and 'raw_response' in c for c in calls))

    def test_a_correction_counts_two_calls_and_can_still_pass(self):
        def policy(name, attempt, number, structure, data):
            if name == 'v6' and attempt == 1 and number == 1:
                data['rules'].pop(3)
            return data
        summary, calls, out = self.run_e1(FakeClient(policy))
        self.assertTrue(summary['passes'])
        self.assertEqual(summary['calls'], 19)
        # El intento inicial y la corrección se registran y evalúan por separado.
        run = json.loads((out / 'rep1_v6.json').read_text(encoding='utf-8'))
        self.assertEqual([(a['kind'], a['valid']) for a in run['attempts']], [('inicial', False), ('corrección', True)])
        self.assertTrue(any('Unidades sin regla' in e for e in run['attempts'][0]['validation_errors']))
        self.assertTrue(run['attempts'][1]['evaluation']['passes'])
        first = next(r for r in summary['runs'] if r['entry'] == 'v6' and r['repetition'] == 1)
        self.assertEqual((first['initial_valid'], first['passes']), (False, True))

    def test_round_1_failure_completes_the_round_and_stops(self):
        def policy(name, attempt, number, structure, data):
            if name == '524322_v2':
                for rule in data['rules']:
                    rule['kind'] = 'obligation'
            return data
        summary, calls, out = self.run_e1(FakeClient(policy))
        self.assertFalse(summary['passes'])
        self.assertEqual(summary['calls'], 6)
        self.assertEqual(summary['stopped'], 'alguna extracción de la ronda 1 no pasa')
        self.assertEqual(len(summary['runs']), 18)

    def test_a_later_failure_stops_at_the_first_failing_extraction(self):
        def policy(name, attempt, number, structure, data):
            # Migrada (corrección B): vaciar applies_when ya no es un error de significado (las condiciones siguen
            # en el texto); el fallo de la ronda 2 es ahora una fila HIGH informativa (pierde su fuerza normativa).
            if name == 'v6_umbral' and number > 6:
                for rule in data['rules']:
                    if 'HIGH' in ' '.join(unit_index(structure)[u][1]['text'] for u in rule['units']):
                        rule.update(kind='informative', applies_when=[])
            return data
        summary, calls, out = self.run_e1(FakeClient(policy))
        self.assertEqual(summary['calls'], 8)
        self.assertIn('ronda 2', summary['stopped'])

    def test_invalid_twice_is_a_failed_extraction_never_an_acceptance(self):
        def policy(name, attempt, number, structure, data):
            if name == 'v6':
                data['rules'].pop(3)
            return data
        summary, calls, out = self.run_e1(FakeClient(policy))
        run = json.loads((out / 'rep1_v6.json').read_text(encoding='utf-8'))
        self.assertEqual((run['valid'], run['passes'], run['calls']), (False, False, 2))

    def test_budget_call_limit_availability_and_code_changes(self):
        summary, *_ = self.run_e1(FakeClient(), max_calls=3)
        self.assertEqual(summary['calls'], 3)
        self.assertTrue(any('límite de llamadas' in (r.get('skipped') or '') for r in summary['runs']))
        summary, *_ = self.run_e1(FakeClient(), budget_usd=0.30)
        self.assertLessEqual(summary['cost_usd'], 0.30)
        self.assertTrue(any('presupuesto' in (r.get('skipped') or '') for r in summary['runs']))
        client = FakeClient(available=False)
        summary, calls, _ = self.run_e1(client)
        self.assertEqual((summary['calls'], client.sent), (0, []))
        frozen = Path(tempfile.mkdtemp(dir=self.tmp.name))
        import shutil
        shutil.copytree(self.frozen, frozen, dirs_exist_ok=True)
        index = json.loads((frozen / 'indice.json').read_text(encoding='utf-8'))
        index['code'][next(iter(index['code']))] = '0' * 64
        (frozen / 'indice.json').write_text(json.dumps(index), encoding='utf-8')
        with self.assertRaises(SystemExit):
            e1.ejecutar(Path(self.tmp.name) / 'nuevo', frozen, client=FakeClient())


if __name__ == '__main__':
    unittest.main(verbosity=2)
