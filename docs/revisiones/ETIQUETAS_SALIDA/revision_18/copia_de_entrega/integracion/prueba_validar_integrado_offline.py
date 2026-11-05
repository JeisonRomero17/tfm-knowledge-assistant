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
            if not Orchestrator.db.rules:
                fmt = SimpleNamespace(__name__='RuleExtraction')
                with patch.object(vi.e3, 'input_bound', lambda kwargs: 1000):
                    OpenAI(api_key='sk-prueba', max_retries=0).responses.parse(
                        model='gpt-6.1-sol', reasoning={'effort': 'medium'}, input=[], text_format=fmt)
                Orchestrator.db.rules.append(('524330', 'gpt-6.1-sol'))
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
        self.assertEqual(summary['calls'], 1)  # solo la extracción simulada pasó por la guarda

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
        self.assertFalse(summary['turns']['C5b_seguimiento_total']['checks']['historial_persistido_del_turno_anterior'])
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


if __name__ == '__main__':
    unittest.main(verbosity=2)
