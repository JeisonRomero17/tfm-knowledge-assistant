"""Pruebas SIN red, LLM ni base de revalidacion_r8.py. Usa respuestas reales grabadas y un servidor simulado.

Uso, desde prototype/:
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

import httpx

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')
HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('revalidacion_r8', HERE / 'revalidacion_r8.py')
rv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rv)
vh, e3 = rv.vh, rv.e3
INT = rv.INTEGRACION


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


E3B = INT / 'validacion_e3b/salida/E3b'
H2 = INT / 'validacion_http/salida_seguimiento_r6/H2_c5a'
H3 = INT / 'validacion_http/salida_seguimiento_r6/H3_c5b'
E6 = INT / 'latencia_e6/medicion_r7/salida/E6_r1'
CLARIFICATION = read(INT / 'prueba_frontend/ejecucion_3/respuesta_2_aclaracion.json')
CONFIG = '[LLM CONFIG] ' + json.dumps({'profile': 'validated', 'validated': True})
C5A_ROWS = read(H2 / 'resultado_interno.json')
REFERENCES = {'E3b': [['CLOSED', 2], ['IN_PROGRESS', 4], ['OPEN', 4]],
              'atlas': {rv.C5A: {'rows': sorted([str(r['invoice_number']), str(r['status'])] for s in C5A_ROWS['steps'].values() for r in s['result']['rows'])},
                        rv.C5B: {'count': 18}},
              'T1': 40, 'T2': 30, 'md5_support_cases': 'a', 'md5_public_invoices': 'b',
              'E6_reference_by_label': {'Ana': 2}}


def temporal_internal(count, question, sql, **reference):
    temporal = {'instant_utc': '2026-11-08T01:00:12.1Z', 'session_time_zone': 'UTC', 'zones_applied_by_sql': [], 'day_basis': 'utc_transaction_day',
                'transaction_day_utc': '2026-11-08', 'day_verified': True, 'columns_without_documented_zone': [], 'schema_available': True, **reference}
    return {'question': question, 'status': 'success', 'error': None, 'steps': {'step_1': {'tool': 'sql_query', 'domain': 'cobalto' if 'casos' in question else 'atlas', 'status': 'success',
            'result': {'rows': [{'n': count}], 'generated_sql': sql, 'temporal_reference': temporal}}}}


def t_answer(count, internal, extra=''):
    day = internal['steps']['step_1']['result']['temporal_reference']['transaction_day_utc']
    return f'Hay {count}.\n\n**Criterios aplicados**\n\n- **Día actual usado en la consulta:** {day} (día UTC de esta transacción).{extra}'


UNDOC = ' **Sin zona documentada:** public.invoices.created_at.'


class FakeServer:
    """Servidor simulado: cada post añade los intentos y el resultado indicados."""
    instances = []

    def __init__(self, out):
        self.logs, self.files, self.stopped = CONFIG + '\n', {}, False
        self.limits = dict(vh.LIMITS)
        FakeServer.instances.append(self)

    def wait_ready(self):
        return {'pid': 1}

    def log_text(self):
        return self.logs

    def lines(self, name):
        return list(self.files.get(name, []))

    def stop(self):
        self.stopped = True


def state_factory(turns=None):
    counters = turns if turns is not None else {}

    def state(conversation_id=None):
        return {'tables': True, 'rules': copy.deepcopy(vh.EXPECTED_RULES), 'conversation_turns': counters.get(conversation_id, 0), 'conversation_turns_total': 0}
    return state, counters


class Script:
    """Respuestas por pregunta: (cuerpo, interno, coste, intentos, log)."""

    def __init__(self, answers, counters):
        self.answers, self.counters, self.payloads = answers, counters, []

    def __call__(self, payload):
        server = FakeServer.instances[-1]
        self.payloads.append(payload)
        items = self.answers[payload['question']]
        answer = items.pop(0) if isinstance(items, list) else items
        body, internal, cost, attempts, log = answer
        conversation = payload.get('conversation_id') or f'c{len(self.payloads)}'
        for index in range(attempts):
            server.files.setdefault('llamadas.jsonl', []).append({'attempt': index + 1, 'sent': True, 'model': 'gpt-5.4-mini', 'format': 'X', 'cost_usd': cost / attempts,
                                                                  'retry_count': '1' if index else '0'})
            server.files.setdefault('entradas.jsonl', []).append({'attempt': index + 1, 'body': {'input': 'x'}})
        server.files.setdefault('resultados.jsonl', []).append({'conversation_id': conversation, 'result': copy.deepcopy(internal)})
        server.logs += log
        self.counters[conversation] = self.counters.get(conversation, 0) + 1
        return 200, {**copy.deepcopy(body), 'conversation_id': conversation}


def published(internal):
    return {'status': internal.get('status'), 'answer': internal.get('answer'), 'error': None, 'clarification': internal.get('clarification')}


def recorded(folder, cost=0.05, attempts=4, log=''):
    internal = read(folder / 'resultado_interno.json')
    return (published(internal), internal, cost, attempts, log)


def e6_fixture(cost=0.3, attempts=10):
    internal = read(E6 / 'resultado_interno.json')
    internal = copy.deepcopy(internal)
    step = next(s for s in internal['steps'].values() if s.get('tool') == 'sql_query')
    step['result']['temporal_reference'] = {'instant_utc': '2026-11-08T01:00:12.1Z'}
    internal['answer'] = internal['answer'] + '\n\n**Referencia temporal:** 2026-11-08 01:00:12 UTC'
    log = '[SQL DOCUMENTARY RULE CHECK] ' + json.dumps({'sql_errors': 0, 'review_errors': 0}) + '\n'
    return (published(internal), internal, cost, attempts, log)


def fake_e3a(utc=30, lima=23, identity=True, ok=True):
    def evaluate(result, out):
        checks = {name: True for name in ('sin_error', 'estado_success', 'sin_paso_fallido', 'sin_error_parcial', 'sql_ejecutado', 'comprobacion_documental_aceptada', 'sin_escritura_en_la_base',
                                          'datos_actuales_igual_referencia', 'respuesta_contiene_cada_fila', 'reglas_extraidas_automaticamente')}
        checks.update({'matriz_30_30_ambas_zonas': False, 'complementos_7_7_ambas_zonas': False, 'identidad_preservada_ambas_zonas': False, 'contraejemplos_e2_todos': False})
        if not ok:
            checks['estado_success'] = False
        contrast = {'matriz': {'report': {'matrix': {'UTC': {'agree': utc}, 'America/Lima': {'agree': lima}}}},
                    'complementos': {'report': {'UTC': {'complements': {'agree': 7}, 'identity': {'preserved': identity}},
                                                'America/Lima': {'complements': {'agree': 5}, 'identity': {'preserved': False}}}},
                    'contraejemplos_e2': {'X': {'agrees': False}}}
        return checks, contrast, {'generated_sql': 'SELECT 1', 'temporal_reference': next(s for s in result['response']['steps'].values() if s.get('tool') == 'sql_query')['result'].get('temporal_reference')}
    return evaluate


def dependencies(utc_rows=None, lima_rows=None, contract=True, **e3a):
    utc_rows = [{'agente': 'Ana', 'n': 2}] if utc_rows is None else utc_rows
    lima_rows = utc_rows if lima_rows is None else lima_rows
    return {'evaluate_e3a': fake_e3a(**e3a), 'e2_under_contract': lambda sql: {'K': {'agrees': contract}},
            'executor': lambda sql, zone: utc_rows if zone == 'UTC' else lima_rows}


def t_pair():
    t1 = temporal_internal(40, rv.T1['question'], 'SELECT count(*) FROM support.cases c WHERE c.created_at < CURRENT_DATE')
    t1['answer'] = t_answer(40, t1)
    t2 = temporal_internal(30, rv.T2['question'], 'SELECT count(*) FROM public.invoices i WHERE i.created_at < CURRENT_DATE', columns_without_documented_zone=['public.invoices.created_at'])
    t2['answer'] = t_answer(30, t2, UNDOC)
    return (published(t1), t1, 0.04, 6, ''), (published(t2), t2, 0.04, 6, '')


def happy(c5b=None, e6=None, t=None, e3b_cost=0.08):
    t1, t2 = t or t_pair()
    return {rv.ve.QUESTION: recorded(E3B, cost=e3b_cost, attempts=8), vh.CASES[rv.C5A]['question']: recorded(H2), vh.CASES[rv.C5B]['question']: c5b or recorded(H3),
            rv.T1['question']: t1, rv.T2['question']: t2, e3.QUESTION_E6: e6 if e6 is not None else e6_fixture()}


def run(answers, deps=None, frozen_override=None, temporal=True, references=None, start=FakeServer):
    FakeServer.instances = []
    state, counters = state_factory()
    script = Script(answers, counters)
    frozen = {'plan': json.loads(json.dumps(rv.plan(), ensure_ascii=False)), 'code_sha256': 'x', 'harness_sha256': {}, 'references': REFERENCES}
    if frozen_override:
        frozen.update(frozen_override)
    with tempfile.TemporaryDirectory() as folder, patch('builtins.print'), \
            patch.object(rv, 'FROZEN', SimpleNamespace(exists=lambda: True, read_text=lambda encoding=None: json.dumps(frozen))), \
            patch.object(rv.vh.codigo, 'backend_digest', return_value='x'), patch.object(rv, 'harness_sha256', return_value={}):
        summary = rv.ejecutar(Path(folder) / 's', references=lambda: copy.deepcopy(references or REFERENCES), state=state, start=start, post=script,
                              free=lambda: True, code_problems=lambda m: [], temporal_check=lambda out: temporal, dependencies=deps or dependencies(), wait_free=lambda: None)
    return summary, script


class PlanCongeladoR8Tests(unittest.TestCase):
    def test_exact_limits(self):
        self.assertEqual(rv.GLOBAL_LIMITS, {'budget_usd': 5.00, 'max_attempts': 135, 'max_requests': 9})
        self.assertEqual([(p['id'], p['budget_usd'], p['max_attempts']) for p in rv.PHASES],
                         [('F1_e3b', 2.0, 15), ('F2_c5', 3.0, 30), ('F3_temporal', 2.5, 30), ('F4_e6', 3.5, 60)])
        self.assertEqual(sum(p['max_attempts'] for p in rv.PHASES), rv.GLOBAL_LIMITS['max_attempts'])

    def test_requests_cover_the_conditional_turn(self):
        self.assertEqual(sum(len(p['turns']) for p in rv.PHASES) + 1, rv.GLOBAL_LIMITS['max_requests'])

    def test_literal_requests(self):
        self.assertEqual(rv.T1['question'], '¿Cuántos casos de Cobalto se crearon antes de hoy?')
        self.assertEqual(rv.T2['question'], '¿Cuántas facturas de Atlas se crearon antes de hoy?')
        self.assertEqual(rv.FIXED_CLARIFICATION_REPLY, 'Contar solo las facturas de Atlas que no estén rechazadas')

    def test_changed_plan_or_reference_stops_before_starting(self):
        for override in ({'plan': {'x': 1}}, {'references': {'E3b': []}}, {'code_sha256': 'otro'}, {'harness_sha256': {'a': 'b'}}):
            with self.subTest(override=list(override)), self.assertRaises(SystemExit):
                run(happy(), frozen_override=override)
            self.assertEqual(FakeServer.instances, [])

    def test_missing_freeze_stops(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(rv, 'FROZEN', Path(folder) / 'no.json'), self.assertRaises(SystemExit):
            rv.ejecutar(Path(folder) / 's')

    def test_freeze_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'i.json'
            target.write_text('{}', encoding='utf-8')
            with patch.object(rv, 'FROZEN', target), self.assertRaises(SystemExit):
                rv.congelar(references=lambda: {})

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], [], ['ejecutar', '--autorizado']):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'revalidacion_r8.py'), *args], capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


class LimiteGlobalR8Tests(unittest.TestCase):
    def test_happy_run_uses_each_phase_limit(self):
        summary, _ = run(happy())
        self.assertTrue(summary['passes'], summary['turns'])
        self.assertEqual([s.limits['budget_usd'] for s in FakeServer.instances], [2.0, 3.0, 2.5, 3.5])
        self.assertEqual(summary['ledger']['requests'], 8)

    def test_budget_shrinks_with_spend_across_phases(self):
        summary, _ = run(happy(c5b=recorded(H3, cost=1.9), e6=None))
        limits = [s.limits['budget_usd'] for s in FakeServer.instances]
        self.assertLess(limits[1], 3.0 + 1e-9)
        self.assertAlmostEqual(limits[2], min(2.5, 5.0 - summary['ledger']['phases'][0]['cost_usd'] - summary['ledger']['phases'][1]['cost_usd']))

    def test_phase_is_not_started_without_global_margin(self):
        summary, _ = run(happy(e3b_cost=1.9, c5b=recorded(H3, cost=1.6)))
        self.assertEqual(len(FakeServer.instances), 2)
        self.assertIn('límite global insuficiente', summary['stopped'])
        self.assertFalse(summary['passes'])

    def test_global_cost_sums_every_sent_attempt_including_retries(self):
        summary, _ = run(happy())
        phase = summary['ledger']['phases'][0]
        self.assertEqual((phase['attempts'], phase['sdk_retries']), (8, 7))
        self.assertAlmostEqual(summary['ledger']['cost_usd'], sum(p['cost_usd'] for p in summary['ledger']['phases']), places=5)

    def test_global_attempts_cap(self):
        ledger = rv.Ledger()
        ledger.attempts = 130
        self.assertEqual(ledger.limits_for(rv.PHASES[3])['max_attempts'], 5)

    def test_request_limit_is_enforced(self):
        ledger = rv.Ledger()
        ledger.requests = 9
        phase = rv.Phase(FakeServer.__new__(FakeServer), None, None, ledger)
        with self.assertRaises(SystemExit):
            phase.exchange({}, Path('x'))

    def test_real_recorder_counts_sdk_retries_against_the_budget(self):
        import openai
        spec = importlib.util.spec_from_file_location('registrador_prueba', rv.VALIDACION / 'registrador.py')
        registrador = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(registrador)
        ok = {'id': 'r', 'object': 'response', 'created_at': 1, 'model': 'gpt-5.4-mini', 'status': 'completed', 'output': [], 'parallel_tool_calls': False, 'tool_choice': 'auto', 'tools': [],
              'usage': {'input_tokens': 10, 'output_tokens': 10, 'total_tokens': 20, 'input_tokens_details': {'cached_tokens': 0}, 'output_tokens_details': {'reasoning_tokens': 0}}}
        responses = [httpx.Response(429, json={'error': {'message': 'x'}}, headers={'retry-after-ms': '1'}), httpx.Response(200, json=ok)]
        transport = httpx.MockTransport(lambda request: responses.pop(0))
        client = openai.OpenAI(api_key='sk-prueba-offline-sin-red', http_client=httpx.Client(transport=transport), max_retries=2)
        with tempfile.TemporaryDirectory() as folder:
            recorder = registrador.Registrador(folder, budget_usd=5.0, max_attempts=10)
            base = openai._base_client.SyncAPIClient
            original = base._send_request
            with patch.object(base, '_send_request', lambda s, request, *a, **k: recorder.send(original, s, request, *a, **k)):
                client.responses.create(model='gpt-5.4-mini', input='x')
            records = [json.loads(line) for line in (Path(folder) / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual([r['sent'] for r in records], [True, True])
        self.assertEqual([r['retry_count'] for r in records], ['0', '1'])
        self.assertEqual(records[0]['cost_basis'], 'peor caso')  # el 429 sin usage se imputa al peor caso
        ledger = rv.Ledger()
        ledger.add_phase('F', {}, records)
        self.assertEqual((ledger.attempts, ledger.phases[0]['sdk_retries']), (2, 1))
        self.assertAlmostEqual(ledger.cost, sum(r['cost_usd'] for r in records), places=5)


class SeguimientoC5bR8Tests(unittest.TestCase):
    def clarification(self, cost=0.02, attempts=3):
        internal = {'question': '¿Y cuántas son en total?', 'status': 'clarification_required', 'steps': {}, 'answer': CLARIFICATION['answer'], 'error': None, 'clarification': CLARIFICATION['clarification']}
        return ({**CLARIFICATION}, internal, cost, attempts, '')

    def fixed_reply(self, count=18):
        answer = recorded(H3)
        if count != 18:
            internal = copy.deepcopy(answer[1])
            next(iter(internal['steps'].values()))['result']['rows'] = [{'n': count}]
            answer = (answer[0], internal, *answer[2:])
        return answer

    def run_route(self, first, reply=None):
        answers = happy()
        answers[vh.CASES[rv.C5B]['question']] = first
        answers[rv.FIXED_CLARIFICATION_REPLY] = reply or self.fixed_reply()
        return run(answers)

    def test_direct_route_is_recorded_alone(self):
        summary, script = run(happy())
        self.assertEqual(summary['c5b_route'], 'directa')
        self.assertIn('C5b_directa', summary['turns'])
        self.assertNotIn('C5b_aclaracion', summary['turns'])
        self.assertNotIn(rv.FIXED_CLARIFICATION_REPLY, [p['question'] for p in script.payloads])

    def test_clarification_route_sends_the_fixed_reply_and_passes(self):
        summary, script = self.run_route(self.clarification())
        self.assertTrue(summary['passes'], summary['turns'])
        self.assertEqual(summary['c5b_route'], 'aclaracion')
        self.assertEqual(set(k for k in summary['turns'] if k.startswith('C5b')), {'C5b_aclaracion', 'C5b_respuesta_fijada'})
        payload = next(p for p in script.payloads if p['question'] == rv.FIXED_CLARIFICATION_REPLY)
        self.assertEqual(payload['clarification_id'], CLARIFICATION['clarification']['id'])
        self.assertEqual(payload['conversation_id'], next(p['conversation_id'] for p in script.payloads if p['question'] == '¿Y cuántas son en total?'))

    def test_conditional_turn_counts_in_requests_and_cost(self):
        summary, _ = self.run_route(self.clarification(cost=0.02, attempts=3))
        self.assertEqual(summary['ledger']['requests'], 9)
        direct, _ = run(happy())
        self.assertEqual(summary['ledger']['attempts'] - direct['ledger']['attempts'], 3 + 4 - 4)

    def test_irrelevant_clarification_fails_without_reply(self):
        body, internal, cost, attempts, log = self.clarification()
        body = copy.deepcopy(body)
        body['clarification'] = {'id': 'z', 'message': '¿Qué quieres saber?', 'options': [{'id': '1', 'label': 'Otra cosa'}]}
        summary, script = self.run_route((body, internal, cost, attempts, log))
        self.assertFalse(summary['passes'])
        self.assertFalse(summary['turns']['C5b_aclaracion']['checks']['aclaracion_pertinente'])
        self.assertNotIn(rv.FIXED_CLARIFICATION_REPLY, [p['question'] for p in script.payloads])

    def test_wrong_total_after_the_reply_fails(self):
        summary, _ = self.run_route(self.clarification(), reply=self.fixed_reply(count=30))
        self.assertFalse(summary['turns']['C5b_respuesta_fijada']['checks']['resultado_igual_referencia'])
        self.assertFalse(summary['passes'])

    def test_lost_filter_after_the_reply_fails(self):
        reply = recorded(H3)
        internal = copy.deepcopy(reply[1])
        next(iter(internal['steps'].values()))['result']['generated_sql'] = 'SELECT count(*) FROM public.invoices'
        summary, _ = self.run_route(self.clarification(), reply=(reply[0], internal, *reply[2:]))
        self.assertFalse(summary['turns']['C5b_respuesta_fijada']['checks']['conserva_el_filtro'])

    def test_failed_c5b_stops_later_phases(self):
        bad = self.clarification()
        body = copy.deepcopy(bad[0])
        body['clarification'] = {}
        summary, _ = self.run_route((body, *bad[1:]))
        self.assertEqual(len(FakeServer.instances), 2)
        self.assertIn('F2_c5', summary['stopped'])


class ContratoE6R8Tests(unittest.TestCase):
    def turns(self, deps):
        answers = happy()
        summary, _ = run(answers, deps=deps)
        return summary, summary['turns'].get('E6_r1') or {}

    def test_isolated_lima_failure_is_diagnostic_not_a_failure(self):
        summary, turn = self.turns(dependencies(utc=30, lima=23))
        self.assertTrue(turn['passes'], turn['checks'])
        self.assertEqual(turn['sql_aislado_lima']['matriz_agree'], 23)
        self.assertNotIn('matriz_30_30_ambas_zonas', turn['checks'])
        self.assertTrue(summary['passes'])

    def test_contract_failure_in_utc_fails(self):
        _, turn = self.turns(dependencies(utc=29))
        self.assertFalse(turn['checks']['contrato_utc_matriz_30_30'])
        self.assertFalse(turn['passes'])

    def test_executor_difference_between_connections_fails(self):
        _, turn = self.turns(dependencies(lima_rows=[{'agente': 'Ana', 'n': 3}]))
        self.assertFalse(turn['checks']['ejecutor_lima_igual_utc'])

    def test_executor_against_the_independent_reference(self):
        _, turn = self.turns(dependencies(utc_rows=[{'agente': 'Ana', 'n': 9}]))
        self.assertFalse(turn['checks']['ejecutor_utc_igual_referencia'])

    def test_counterexamples_under_contract_are_required(self):
        _, turn = self.turns(dependencies(contract=False))
        self.assertFalse(turn['checks']['contrato_utc_contraejemplos_e2'])

    def test_identity_under_contract_is_required(self):
        _, turn = self.turns(dependencies(identity=False))
        self.assertFalse(turn['checks']['contrato_utc_identidad'])

    def test_missing_temporal_reference_fails(self):
        answers = happy()
        body, internal, *rest = e6_fixture()
        internal = copy.deepcopy(internal)
        next(s for s in internal['steps'].values() if s.get('tool') == 'sql_query')['result'].pop('temporal_reference')
        answers[e3.QUESTION_E6] = (body, internal, *rest)
        summary, _ = run(answers)
        self.assertFalse(summary['turns']['E6_r1']['checks']['referencia_temporal_presente'])

    def test_three_runs_each_only_if_the_previous_passes(self):
        summary, script = run(happy(), deps=dependencies(utc=29))
        self.assertEqual(sum(1 for p in script.payloads if p['question'] == e3.QUESTION_E6), 1)
        self.assertNotIn('E6_r2', summary['turns'])


class TemporalR8Tests(unittest.TestCase):
    def evaluate(self, turn_id, internal, reference):
        turn = next(t for p in rv.PHASES for t in p['turns'] if t['id'] == turn_id)
        result = {'response': internal, 'error': None, 'http_status': 200, 'http_body': published(internal)}
        return rv.evaluate_temporal(turn, result, reference, SimpleNamespace(records=[]))

    def t1(self, **reference):
        internal = temporal_internal(40, rv.T1['question'], 'SELECT count(*) FROM support.cases c WHERE c.created_at < CURRENT_DATE', **reference)
        internal['answer'] = t_answer(40, internal)
        return internal

    def test_t1_passes(self):
        self.assertTrue(all(self.evaluate('T1', self.t1(), 40).values()))

    def test_unsupported_or_other_zone_fails(self):
        self.assertFalse(self.evaluate('T1', self.t1(day_basis=None), 40)['dia_utc_de_la_transaccion'])
        self.assertFalse(self.evaluate('T1', self.t1(day_basis='other_zone'), 40)['dia_utc_de_la_transaccion'])

    def test_day_not_verified_fails(self):
        self.assertFalse(self.evaluate('T1', self.t1(day_verified=False), 40)['dia_comprobado'])

    def test_day_not_shown_fails(self):
        internal = self.t1()
        internal['answer'] = 'Hay 40.'
        self.assertFalse(self.evaluate('T1', internal, 40)['dia_visible_en_la_respuesta'])

    def test_wrong_count_fails(self):
        self.assertFalse(self.evaluate('T1', self.t1(), 41)['resultado_igual_referencia'])

    def test_t2_requires_the_undocumented_notice(self):
        _, t2 = t_pair()[1][:2]
        self.assertTrue(all(self.evaluate('T2', t2, 30).values()))
        without = copy.deepcopy(t2)
        without['answer'] = t_answer(30, without)
        self.assertFalse(self.evaluate('T2', without, 30)['aviso_de_columnas_coherente'])

    def test_t2_must_not_present_the_column_as_utc(self):
        _, t2 = t_pair()[1][:2]
        bad = copy.deepcopy(t2)
        bad['answer'] += ' Las fechas están en UTC.'
        self.assertFalse(self.evaluate('T2', bad, 30)['no_presenta_como_utc'])

    def test_t2_with_date_column_needs_no_notice(self):
        internal = temporal_internal(30, rv.T2['question'], 'SELECT count(*) FROM public.invoices i WHERE i.issue_date < CURRENT_DATE')
        internal['answer'] = t_answer(30, internal)
        self.assertTrue(self.evaluate('T2', internal, 30)['aviso_de_columnas_coherente'])

    def test_summary_states_the_count_does_not_prove_the_day_boundary(self):
        summary, _ = run(happy())
        for turn in ('T1', 'T2'):
            self.assertIn('No demuestra la frontera entre días', summary['turns'][turn]['limite'])

    def test_specific_day_check_failure_stops_before_any_server(self):
        with self.assertRaises(SystemExit):
            run(happy(), temporal=False)
        self.assertEqual(FakeServer.instances, [])


class CriteriosComunesR8Tests(unittest.TestCase):
    def exchange(self, log='', entries=(), rules=None):
        return {'entries': list(entries), 'after': {'rules': vh.EXPECTED_RULES if rules is None else rules}, 'log': log}

    def test_all_pass(self):
        self.assertTrue(all(rv.common_checks(self.exchange(), CONFIG).values()))

    def test_profile_must_be_validated(self):
        self.assertFalse(rv.common_checks(self.exchange(), '[LLM CONFIG] {"profile": "default", "validated": false}')['perfil_modelos_validated'])
        self.assertFalse(rv.common_checks(self.exchange(), '')['perfil_modelos_validated'])

    def test_obsolete_phrase_in_any_request_fails(self):
        self.assertFalse(rv.common_checks(self.exchange(entries=[{'body': 'missing_not_excluded'}]), CONFIG)['sin_missing_not_excluded'])

    def test_rules_changed_fails(self):
        self.assertFalse(rv.common_checks(self.exchange(rules=[]), CONFIG)['reglas_sin_cambios'])

    def test_contradiction_in_the_published_attempt_fails(self):
        log = '[SYNTHESIS VALUE BINDING] {"contradicciones": 1, "no_comprobados": 0}\n'
        self.assertFalse(rv.common_checks(self.exchange(log=log), CONFIG)['sin_contradiccion_publicada'])

    def test_corrected_contradiction_passes_and_is_reported(self):
        log = '[SYNTHESIS VALUE BINDING] {"contradicciones": 1, "no_comprobados": 0}\n[SYNTHESIS VALUE BINDING] {"contradicciones": 0, "no_comprobados": 2}\n'
        self.assertTrue(rv.common_checks(self.exchange(log=log), CONFIG)['sin_contradiccion_publicada'])
        self.assertEqual(len(rv.binding_lines(log)), 2)

    def test_first_failure_stops_every_later_phase(self):
        answers = happy()
        body, internal, *rest = recorded(E3B)
        internal = copy.deepcopy(internal)
        internal['answer'] = '- CLOSED: 4\n- IN_PROGRESS: 2\n- OPEN: 4'
        answers[rv.ve.QUESTION] = ({**body, 'answer': internal['answer']}, internal, *rest)
        summary, script = run(answers)
        self.assertEqual(len(script.payloads), 1)
        self.assertEqual(len(FakeServer.instances), 1)
        self.assertFalse(summary['turns']['E3b']['checks']['respuesta_empareja_estado_total'])


if __name__ == '__main__':
    unittest.main(verbosity=1)
