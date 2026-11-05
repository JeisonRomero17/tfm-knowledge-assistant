"""Pruebas de validar_integrado.py SIN red, LLM ni base: orden y dependencias, modelos y límites, paradas previas,
guarda real con un proveedor simulado (límite efectivo), criterios de caché y de historial persistido, y autorización.

Uso, desde la copia aislada o desde prototype tras integrar:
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
from unittest.mock import patch

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


vi = load('validar_integrado', HERE / 'validar_integrado.py')
e4tests = load('prueba_e4_offline', HERE.parent / 'e4' / 'prueba_e4_offline.py')
VALIDATED = json.loads(vi.VALIDATED.read_text(encoding='utf-8'))
REFS = copy.deepcopy(e4tests.REFS)
PLAIN = [['CLOSED', 2], ['IN_PROGRESS', 4], ['OPEN', 4]]


def fetch(versions=None):
    pages = {p['page_id']: p['version'] for p in VALIDATED['pages']} | (versions or {})
    return lambda page_id: {'version': {'number': pages[page_id]}}


class FakeDB:
    """Estado de la base activa simulado: estructuras, reglas guardadas y turnos por conversación."""

    def __init__(self, rules=None, structures=36, tables=True):
        self.rules, self.structures, self.tables, self.turns = list(rules or []), structures, tables, {}

    def __call__(self, conversation_id=None):
        if not self.tables:
            return {'tables': False}
        return {'tables': True, 'synced_without_structure': [], 'structures': self.structures,
                'rules': [list(r) for r in self.rules], 'conversation_turns': self.turns.get(conversation_id or '', 0)}


def provider(client_self, **kwargs):
    usage = SimpleNamespace(input_tokens=1000, output_tokens=200, input_tokens_details=SimpleNamespace(cached_tokens=0),
                            output_tokens_details=SimpleNamespace(reasoning_tokens=0))
    return SimpleNamespace(output_parsed=None, usage=usage, model=kwargs['model'], status='completed',
                           incomplete_details=None)


def answers():
    base = e4tests.good_answers()
    sql = lambda rows: {'generated_sql': 'SELECT 1', 'rows': rows}
    base[vi.e3.QUESTION_E6] = e4tests.response([e4tests.step('sql_query', 'cobalto', sql([{'agent_name': 'A', 'n': 1}]))],
                                               'A: 1')
    base[vi.e3.QUESTION_PLAIN] = e4tests.response(
        [e4tests.step('sql_query', 'cobalto', sql([{'status': s, 'casos': n} for s, n in PLAIN]))],
        ' '.join(f'{s}: {n}' for s, n in PLAIN))
    return base


class Orchestrator:
    """Sin LLM: responde por pregunta; la 1.ª E6 «extrae» (una llamada RuleExtraction por la guarda) y guarda reglas;
    cada turno se registra en el historial simulado de su conversación."""
    db, answers, e6_seen = None, {}, 0

    def ask(self, question, conversation_id=None):
        from openai import OpenAI
        if question == vi.e3.QUESTION_E6:
            Orchestrator.e6_seen += 1
            def sol_call(name):  # por la guarda instalada, como en producción
                with patch.object(vi.e3, 'input_bound', lambda kwargs: 1000):
                    OpenAI(api_key='sk-prueba', max_retries=0).responses.parse(
                        model='gpt-6.1-sol', reasoning={'effort': 'medium'}, input=[],
                        text_format=SimpleNamespace(__name__=name))
            if not Orchestrator.db.rules:
                sol_call('RuleExtraction')
                print('[DOCUMENTARY RULE EXTRACTION] {"page_id": "524330", "version": 6, "attempt": 1, "rules": 31, '
                      '"errors": []}')
                Orchestrator.db.rules.append(('524330', 6, 'gpt-6.1-sol', 'huella-1'))
            sol_call('DocumentaryRuleReview')  # la comprobación por regla, con las reglas extraídas o guardadas
        Orchestrator.db.turns[conversation_id] = Orchestrator.db.turns.get(conversation_id, 0) + 1
        return copy.deepcopy(Orchestrator.answers[question])


def run(db=None, orchestrator=Orchestrator, mutate=None):
    frozen = Path(tempfile.mkdtemp()) / 'congelado'
    vi.congelar(frozen, references=lambda: copy.deepcopy(REFS), plain=lambda: copy.deepcopy(PLAIN))
    Orchestrator.db, Orchestrator.answers, Orchestrator.e6_seen = db or FakeDB(), answers(), 0
    if mutate:
        mutate(Orchestrator.answers)
    out = Path(tempfile.mkdtemp()) / 's'
    from openai.resources.responses import Responses
    stub_e6 = lambda result, out_dir: ({'sin_error': result['error'] is None,
                                        'reglas_extraidas_automaticamente': bool(result['rules_extracted_pages'])}, {}, {})
    with patch.object(Responses, 'parse', provider), patch.object(vi.e3, 'evaluate_e3a', stub_e6):
        summary = vi.ejecutar(out, frozen, fetch=fetch(), references=lambda: copy.deepcopy(REFS),
                              plain=lambda: copy.deepcopy(PLAIN), state=Orchestrator.db, orchestrator_factory=orchestrator)
    return out, summary


class IntegratedPlanTests(unittest.TestCase):

    def test_turns_models_and_limits(self):
        self.assertEqual([t['id'] for t in vi.TURNS], ['V1_e6_extraccion', 'V2_e6_cache', 'E3b', 'C1_sql_atlas',
                                                      'C2_sql_boreal', 'C3_monday_filtro', 'C4_rag_general',
                                                      'C5a_seguimiento_listado', 'C5b_seguimiento_total'])
        c5 = [t for t in vi.TURNS if t['id'].startswith('C5')]
        self.assertEqual({t['conversation'] for t in c5}, {'C5'})
        self.assertEqual(c5[1]['after'], 'C5a_seguimiento_listado')
        self.assertEqual(vi.MODELS, VALIDATED['models_env'])  # la configuración aprobada en congelado_r3
        self.assertEqual(vi.LIMITS['budget_usd'], 3.00)

    def test_backend_is_the_validated_one(self):
        self.assertEqual(vi.backend_code(), {p: h for p, h in VALIDATED['code'].items() if p.startswith('backend/')})


class IntegratedRunTests(unittest.TestCase):

    def test_all_turns_pass_with_cache_and_persisted_history(self):
        out, summary = run()
        failing = {t: d.get('checks') for t, d in summary['turns'].items() if not d.get('passes')}
        self.assertTrue(summary['passes'], failing)
        v1, v2 = summary['turns']['V1_e6_extraccion'], summary['turns']['V2_e6_cache']
        self.assertTrue(v1['checks']['reglas_extraidas_y_guardadas'])
        self.assertEqual(v1['rules_saved'], ['524330'])
        self.assertTrue(v2['checks']['reglas_desde_cache_sin_extraccion'])
        self.assertNotIn('reglas_extraidas_automaticamente', v2['checks'])
        self.assertTrue(summary['turns']['C5b_seguimiento_total']['checks']['historial_persistido_del_turno_anterior'])
        self.assertEqual(summary['calls'], 3)  # extracción y comprobación en V1; solo comprobación en V2

    def test_cache_criterion_fails_if_the_second_e6_extracts_again(self):
        class Forgetful(Orchestrator):
            def ask(self, question, conversation_id=None):
                if question == vi.e3.QUESTION_E6 and Orchestrator.e6_seen == 1:
                    Orchestrator.db.rules.clear()  # como si la caché no se hubiera leído
                return super().ask(question, conversation_id)
        _, summary = run(orchestrator=Forgetful)
        self.assertFalse(summary['turns']['V2_e6_cache']['checks']['reglas_desde_cache_sin_extraccion'])

    def test_follow_up_requires_persisted_history_and_its_first_turn(self):
        class NoHistory(Orchestrator):
            def ask(self, question, conversation_id=None):
                response = super().ask(question, conversation_id)
                Orchestrator.db.turns[conversation_id] = 0  # el historial no se guardó
                return response
        _, summary = run(orchestrator=NoHistory)
        # Sin el turno de C5a persistido, C5b no se ejecuta (ninguna llamada).
        self.assertIn('no quedó persistido', summary['turns']['C5b_seguimiento_total']['skipped'])
        _, summary = run(mutate=lambda a: a[vi.E4_CASES['C5a_seguimiento_listado']['question']].update(answer=''))
        self.assertIn('no pasa', summary['turns']['C5b_seguimiento_total']['skipped'])

    def test_effective_spending_limit_stops_the_rest(self):
        class Expensive(Orchestrator):
            def ask(self, question, conversation_id=None):
                if question == vi.e3.QUESTION_PLAIN:
                    raise vi.e3.E3Limit('presupuesto')
                return super().ask(question, conversation_id)
        _, summary = run(orchestrator=Expensive)
        self.assertIn('límite del arnés', summary['stopped'])
        for later in ('C1_sql_atlas', 'C5b_seguimiento_total'):
            self.assertIn('límite del arnés', summary['turns'][later]['skipped'])
        guard = vi.e3.Guard(Path(tempfile.mkdtemp()), max_calls=15, budget_usd=0.30)
        with self.assertRaisesRegex(vi.e3.E3Limit, 'presupuesto'):  # peor caso antes de llamar
            guard.parse(provider, SimpleNamespace(_client=SimpleNamespace(max_retries=2, base_url='https://api.openai.com/v1/')),
                        model='gpt-5.4-mini', input=[])

    def test_stops_before_any_call(self):
        frozen = Path(tempfile.mkdtemp()) / 'congelado'
        vi.congelar(frozen, references=lambda: copy.deepcopy(REFS), plain=lambda: copy.deepcopy(PLAIN))
        page = VALIDATED['pages'][0]
        kwargs = dict(references=lambda: copy.deepcopy(REFS), plain=lambda: copy.deepcopy(PLAIN),
                      orchestrator_factory=Orchestrator)
        for state, extra, message in (
                (FakeDB(tables=False), {}, 'incompleta'),
                (FakeDB(structures=35), {}, 'incompleta'),
                (FakeDB(rules=[('524330', 'x')]), {}, 'Ya hay reglas'),
                (FakeDB(), {'fetch': fetch({page['page_id']: page['version'] + 1})}, 'Confluence'),
                (FakeDB(), {'references': lambda: {**REFS, 'C1_sql_atlas': {'count': 13}}}, 'referencias')):
            with self.subTest(message), self.assertRaisesRegex(SystemExit, message):
                vi.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, **({'fetch': fetch()} | kwargs | extra), state=state)
        original = vi.backend_code
        try:
            vi.backend_code = lambda: dict(original(), **{'backend/app/x.py': '0'})
            with self.assertRaisesRegex(SystemExit, 'no es el validado'):
                vi.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, fetch=fetch(), state=FakeDB(), **kwargs)
        finally:
            vi.backend_code = original

    def test_refuses_without_authorization(self):
        for args in (['congelar', 'x'], ['ejecutar', 'x', 'y'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'validar_integrado.py'), *args],
                                  capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


rv = load('repetir_v1v2', HERE / 'repetir_v1v2.py')


class RepeticionV1V2Tests(unittest.TestCase):
    """Repetición de V1 → V2: solo los dos turnos de E6, V2 únicamente si V1 pasa, reutilización comprobada por la
    huella de las reglas guardadas, límites propios y referencia r4."""

    def run_pair(self, orchestrator=Orchestrator, db=None, mutate=None):
        frozen = Path(tempfile.mkdtemp()) / 'congelado'
        rv.vi.congelar(frozen, references=lambda: copy.deepcopy(REFS), plain=lambda: copy.deepcopy(PLAIN))
        Orchestrator.db, Orchestrator.answers, Orchestrator.e6_seen = db or FakeDB(), answers(), 0
        if mutate:
            mutate(Orchestrator.answers)
        from openai.resources.responses import Responses
        stub = lambda result, out_dir: ({'sin_error': result['error'] is None, 'respuesta_publicada': bool(
            (result['response'] or {}).get('answer')), 'reglas_extraidas_automaticamente': bool(result['rules_extracted_pages'])}, {}, {})
        with patch.object(Responses, 'parse', provider), patch.object(rv.vi.e3, 'evaluate_e3a', stub), \
                patch.object(rv.vi.e3, 'input_bound', lambda kwargs: 1000):
            return rv.vi.ejecutar(Path(tempfile.mkdtemp()) / 's', frozen, fetch=fetch(), references=lambda: copy.deepcopy(REFS),
                                  plain=lambda: copy.deepcopy(PLAIN), state=Orchestrator.db, orchestrator_factory=orchestrator)

    def test_only_the_two_e6_turns_with_their_limits_and_reference_r4(self):
        self.assertEqual([t['id'] for t in rv.vi.TURNS], ['V1_e6_extraccion', 'V2_e6_cache'])
        self.assertEqual(rv.vi.LIMITS, {'budget_usd': 2.00, 'max_calls_total': 80, 'max_calls_e6': 40, 'max_calls_case': 15})
        self.assertEqual(rv.vi.VALIDATED.parent.name, 'referencia_r4')
        reference = json.loads(rv.vi.VALIDATED.read_text(encoding='utf-8'))
        self.assertEqual(reference['backend_changed_since_base'], ['backend/app/services/analysis_state_service.py'])
        self.assertEqual(rv.vi.backend_code(), {p: h for p, h in reference['code'].items() if p.startswith('backend/')})

    def test_extraction_then_reuse(self):
        summary = self.run_pair()
        v1, v2 = summary['turns']['V1_e6_extraccion'], summary['turns']['V2_e6_cache']
        self.assertTrue(v1['passes'], v1['checks'])
        self.assertTrue(v1['checks']['paginas_extraidas_iguales_a_guardadas'])
        self.assertTrue(v2['passes'], v2['checks'])
        self.assertTrue(v2['checks']['reglas_guardadas_sin_cambios'])
        self.assertEqual(v2['rules_before'], v2['rules_after'])

    def test_v2_only_if_v1_passes_even_with_saved_rules(self):
        summary = self.run_pair(mutate=lambda a: a[rv.vi.e3.QUESTION_E6].update(answer=''))
        self.assertFalse(summary['turns']['V1_e6_extraccion']['passes'])
        self.assertEqual(summary['turns']['V1_e6_extraccion']['rules_saved'], ['524330'])  # guardó, pero no pasó
        self.assertIn('no pasa', summary['turns']['V2_e6_cache']['skipped'])

    def test_rewritten_rules_are_not_reuse(self):
        class Rewrites(Orchestrator):
            def ask(self, question, conversation_id=None):
                if question == rv.vi.e3.QUESTION_E6 and Orchestrator.e6_seen == 1:
                    Orchestrator.db.rules[0] = ('524330', 6, 'gpt-6.1-sol', 'huella-2')  # misma clave, contenido nuevo
                return super().ask(question, conversation_id)
        summary = self.run_pair(orchestrator=Rewrites)
        self.assertFalse(summary['turns']['V2_e6_cache']['checks']['reglas_guardadas_sin_cambios'])

    def test_refuses_without_authorization(self):
        for args in (['congelar', 'x'], ['ejecutar', 'x', 'y'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'repetir_v1v2.py'), *args],
                                  capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)



cb = load('continuar_v1v2', HERE / 'continuar_v1v2.py')
CONTRACT = cb.contract_sha256()
PAGES = {'524322': (2, 'sha-524322'), '524330': (6, 'sha-524330'), '98518': (3, 'sha-98518'), '295216': (2, 'sha-295216')}


def redirect_quiet():
    import contextlib
    import io
    return contextlib.redirect_stdout(io.StringIO())


def rule_row(page, contract=None, model='gpt-6.1-sol', digest=None, version=None, sha=None):
    v, h = PAGES[page]
    return [page, version or v, sha or h, contract or CONTRACT, model, digest or f'md5-{page}']


class CacheDB:
    """Base simulada con filas completas de documentary_rules y la estructura guardada de cada página."""

    def __init__(self, rows, structures=None):
        self.rows, self.turns = [list(r) for r in rows], {}
        self.structures = structures or {page: [[v, h]] for page, (v, h) in PAGES.items()}

    def __call__(self, conversation_id=None):
        rows = sorted(self.rows, key=lambda r: (r[0], r[1], r[4]))
        return {'tables': True, 'synced_without_structure': [], 'structures': 36,
                'rules': [[r[0], r[1], r[4], r[5]] for r in rows], 'rule_rows': [list(r) for r in rows],
                'rule_structures': {r[0]: self.structures.get(r[0]) for r in rows},
                'conversation_turns': self.turns.get(conversation_id or '', 0)}

    def find(self, key):
        wanted = [str(key['page_id']), key['version'], key['storage_sha256'], key['contract_sha256'], key['model']]
        return next((r for r in self.rows if r[:5] == wanted), None)


class CacheStore:
    def __init__(self, db):
        self.db = db

    def get(self, key):
        row = self.db.find(key)
        return None if row is None else {'key': key, 'rules': [{'id': 'R1'}]}


class CacheOrchestrator:
    """Sin LLM. E6 pide las reglas de cada página de su evidencia por sql_semantic_validator_service (el envoltorio de
    observación del arnés queda por encima); la implementación simulada extrae (una llamada RuleExtraction por la
    guarda) solo si la clave no está guardada, salvo que `always_extract` lo fuerce."""
    db, answers, evidence, always_extract, e6_seen = None, {}, {}, False, 0

    def ask(self, question, conversation_id=None):
        from openai import OpenAI
        import backend.app.services.sql_semantic_validator_service as ssv
        if question == vi.e3.QUESTION_E6:
            CacheOrchestrator.e6_seen += 1
            client = OpenAI(api_key='sk-prueba', max_retries=0)
            for page in CacheOrchestrator.evidence[CacheOrchestrator.e6_seen]:
                v, h = PAGES[page]
                ssv.rules_for_structure(client, {'page_id': page, 'version': v, 'storage_sha256': h})
            client.responses.parse(model='gpt-6.1-sol', reasoning={'effort': 'medium'}, input=[],
                                   text_format=SimpleNamespace(__name__='DocumentaryRuleReview'))
        CacheOrchestrator.db.turns[conversation_id] = CacheOrchestrator.db.turns.get(conversation_id, 0) + 1
        return copy.deepcopy(CacheOrchestrator.answers[question])


def fake_rules_for_structure(client, structure, store=None):
    import backend.app.services.documentary_rule_service as drs
    key = drs.rules_key(structure, 'gpt-6.1-sol')
    cached = CacheOrchestrator.db.find(key)
    if cached is not None and not CacheOrchestrator.always_extract:
        return {'key': key, 'rules': [{'id': 'R1'}]}
    client.responses.parse(model='gpt-6.1-sol', reasoning={'effort': 'medium'}, input=[],
                           text_format=SimpleNamespace(__name__='RuleExtraction'))
    print('[DOCUMENTARY RULE EXTRACTION] ' + json.dumps({'page_id': structure['page_id'], 'version': structure['version'],
                                                         'attempt': 1, 'rules': 5, 'errors': []}))
    if cached is not None:  # ON CONFLICT DO UPDATE: misma clave, contenido reescrito
        cached[5] = cached[5] + '-reescrita'
    else:
        CacheOrchestrator.db.rows.append([*(key[k] for k in ('page_id', 'version', 'storage_sha256', 'contract_sha256',
                                                             'model')), f'md5-{structure["page_id"]}-nueva'])
    return {'key': key, 'rules': [{'id': 'R1'}]}


class ContinuacionCachePartialTests(unittest.TestCase):
    """Opción b: reglas guardadas comprobadas (versión, hash, contrato, modelo) y reutilizadas; V1 extrae solo las
    páginas que faltan; V2 solo si V1 pasa y con reutilización completa sin extracción."""

    def run_b(self, db, evidence, always_extract=False, mutate=None, freeze_db=None):
        import backend.app.services.documentary_rule_service as drs
        import backend.app.services.sql_semantic_validator_service as ssv
        frozen = Path(tempfile.mkdtemp()) / 'congelado'
        with redirect_quiet():
            cb.congelar(frozen, references=lambda: copy.deepcopy(REFS), plain=lambda: copy.deepcopy(PLAIN),
                        state=freeze_db or db)
        CacheOrchestrator.db, CacheOrchestrator.answers, CacheOrchestrator.evidence = db, answers(), evidence
        CacheOrchestrator.always_extract, CacheOrchestrator.e6_seen = always_extract, 0
        if mutate:
            mutate(CacheOrchestrator.answers)
        from openai.resources.responses import Responses
        stub = lambda result, out_dir: ({'sin_error': result['error'] is None, 'respuesta_publicada': bool(
            (result['response'] or {}).get('answer')), 'reglas_extraidas_automaticamente': True}, {}, {})
        self.out = Path(tempfile.mkdtemp()) / 's'
        with patch.object(Responses, 'parse', provider), patch.object(cb.e3, 'evaluate_e3a', stub), \
                patch.object(cb.e3, 'input_bound', lambda kwargs: 1000), \
                patch.object(ssv, 'rules_for_structure', fake_rules_for_structure), \
                patch.object(drs, 'STORE', CacheStore(db)), redirect_quiet():
            return cb.vi.ejecutar(self.out, frozen, fetch=fetch(), references=lambda: copy.deepcopy(REFS),
                                  plain=lambda: copy.deepcopy(PLAIN), state=db, orchestrator_factory=CacheOrchestrator)

    def test_same_two_turns_limits_and_reference_r4(self):
        self.assertEqual([t['id'] for t in cb.vi.TURNS], ['V1_e6_extraccion', 'V2_e6_cache'])
        self.assertEqual(cb.vi.LIMITS, {'budget_usd': 2.00, 'max_calls_total': 80, 'max_calls_e6': 40,
                                        'max_calls_case': 15})
        self.assertEqual(cb.vi.VALIDATED.parent.name, 'referencia_r4')
        self.assertIs(cb.vi.evaluate, cb.evaluate)
        self.assertIs(cb.vi.rules_precheck, cb.rules_precheck)

    def test_mixed_v1_extracts_only_the_missing_page_then_v2_reuses_everything(self):
        db = CacheDB([rule_row('524322'), rule_row('524330')])
        summary = self.run_b(db, {1: ['524322', '524330', '98518'], 2: ['524322', '524330', '98518']})
        v1, v2 = summary['turns']['V1_e6_extraccion'], summary['turns']['V2_e6_cache']
        self.assertTrue(v1['passes'], v1['checks'])
        self.assertNotIn('reglas_extraidas_automaticamente', v1['checks'])
        self.assertEqual(v1['rules_saved'], ['98518'])
        self.assertEqual([r['cached_before_call'] for r in v1['rule_requests']], [True, True, False])
        self.assertEqual([f for _, f in v1['calls_by_format']].count('RuleExtraction'), 1)
        self.assertTrue(v2['passes'], v2['checks'])
        self.assertTrue(v2['checks']['reutilizacion_completa_sin_extraccion'])
        self.assertNotIn('RuleExtraction', [f for _, f in v2['calls_by_format']])
        self.assertEqual(v2['rules_before'], v2['rules_after'])
        self.assertEqual([r[5] for r in db.rows[:2]], ['md5-524322', 'md5-524330'])  # filas previas intactas
        cache = json.loads((self.out / 'V1_e6_extraccion' / 'cache_reglas.json').read_text(encoding='utf-8'))
        self.assertEqual(cache['faltaban'], [['98518', 3]])

    def test_v1_with_every_page_cached_extracts_nothing_and_passes(self):
        db = CacheDB([rule_row('524322'), rule_row('524330')])
        summary = self.run_b(db, {1: ['524322', '524330'], 2: ['524330']})
        self.assertTrue(summary['turns']['V1_e6_extraccion']['passes'], summary['turns']['V1_e6_extraccion']['checks'])
        self.assertTrue(summary['turns']['V2_e6_cache']['passes'])

    def test_reextracting_a_cached_page_fails_v1_and_skips_v2(self):
        db = CacheDB([rule_row('524322'), rule_row('524330')])
        summary = self.run_b(db, {1: ['524322', '524330', '98518'], 2: ['98518']}, always_extract=True)
        checks = summary['turns']['V1_e6_extraccion']['checks']
        self.assertFalse(checks['reglas_existentes_sin_cambios'])
        self.assertFalse(checks['extraidas_solo_las_paginas_que_faltaban'])
        self.assertFalse(checks['cada_pagina_extraida_una_vez'])
        self.assertIn('no pasa', summary['turns']['V2_e6_cache']['skipped'])
        self.assertEqual(len(db.rows), 3)  # nada se borra

    def test_v2_that_needs_a_new_page_is_not_full_reuse(self):
        db = CacheDB([rule_row('524322'), rule_row('524330')])
        summary = self.run_b(db, {1: ['524330', '98518'], 2: ['524330', '98518', '295216']})
        self.assertTrue(summary['turns']['V1_e6_extraccion']['passes'])
        v2 = summary['turns']['V2_e6_cache']
        self.assertFalse(v2['passes'])
        self.assertFalse(v2['checks']['reutilizacion_completa_sin_extraccion'])

    def test_v2_only_if_v1_passes_accuracy(self):
        db = CacheDB([rule_row('524322'), rule_row('524330')])
        summary = self.run_b(db, {1: ['98518'], 2: ['98518']}, mutate=lambda a: a[vi.e3.QUESTION_E6].update(answer=''))
        self.assertFalse(summary['turns']['V1_e6_extraccion']['passes'])
        self.assertTrue(summary['turns']['V1_e6_extraccion']['checks']['extraidas_solo_las_paginas_que_faltaban'])
        self.assertIn('no pasa', summary['turns']['V2_e6_cache']['skipped'])

    def test_invalid_saved_rows_stop_before_any_call_without_deleting(self):
        stale = {
            'contrato': [rule_row('524322', contract='0' * 64), rule_row('524330')],
            'modelo': [rule_row('524322'), rule_row('524330', model='gpt-5.4-mini')],
            'hash': [rule_row('524322', sha='sha-anterior'), rule_row('524330')],
            'version': [rule_row('524322', version=1), rule_row('524330')],
        }
        for name, rows in stale.items():
            with self.subTest(name):
                db = CacheDB(rows)
                with patch.object(cb.e3.Guard, 'installed', side_effect=AssertionError('no debe llamar')):
                    with self.assertRaises(SystemExit) as stop:
                        self.run_b(db, {1: ['98518'], 2: ['98518']})
                self.assertIn('no vigentes', str(stop.exception))
                self.assertEqual(db.rows, rows)
                self.assertFalse(self.out.exists())

    def test_rows_changed_since_the_freeze_stop(self):
        frozen_db = CacheDB([rule_row('524322'), rule_row('524330')])
        db = CacheDB([rule_row('524322'), rule_row('524330', digest='md5-otra')])
        with self.assertRaises(SystemExit) as stop:
            self.run_b(db, {1: ['98518'], 2: ['98518']}, freeze_db=frozen_db)
        self.assertIn('cambiaron desde la congelación', str(stop.exception))

    def test_recorder_wraps_the_only_production_call_site(self):
        import backend.app.services.documentary_rule_service as drs
        import backend.app.services.sql_semantic_validator_service as ssv
        self.assertIs(ssv.rules_for_structure, drs.rules_for_structure)
        source = Path(ssv.__file__).read_text(encoding='utf-8')
        self.assertEqual(source.count('rules_for_structure('), 1)
        backend = Path(ssv.__file__).parents[1]
        users = [p.name for p in backend.rglob('*.py') if 'rules_for_structure' in p.read_text(encoding='utf-8')
                 and ' OLD' not in p.name and 'backup' not in p.name]
        self.assertEqual(sorted(users), ['documentary_rule_service.py', 'sql_semantic_validator_service.py'])

    def test_refuses_without_authorization(self):
        for args in (['congelar', 'x'], ['ejecutar', 'x', 'y'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'continuar_v1v2.py'), *args],
                                  capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
