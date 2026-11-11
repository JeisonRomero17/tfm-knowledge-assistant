"""Pruebas SIN red, LLM ni base del ejecutor de la batería, reproduciendo salidas reales grabadas de cada caso.

Grabaciones (pasaron en real con los criterios de su momento):
- E3b, C5a, C5b: revalidacion_r8/salida; E6: revalidacion_r9/salida (E6_r1); P1-P7: validacion_periodos_r13/salida; P8: validacion_periodos_r15/salida;
- C1-C4: e4/ejecucion/salida. Esa ejecución fue en proceso, sin HTTP: el cuerpo HTTP se sintetiza a partir de la respuesta interna
  (estado, respuesta y conversación) y los intentos se marcan como enviados. Es un adaptador de la prueba, no una evidencia nueva.
Las herramientas de contraste de E6 (que leen la base) se sustituyen por informes fijos; el resto de la evaluación es la real.
"""
import collections
import copy
import datetime as dt
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
CIERRE = HERE.parent
R18 = CIERRE.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


eb = load('ejecutar_bateria_prueba', HERE / 'ejecutar_bateria.py')
vh = eb.vh


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()] if Path(path).exists() else []


def http_recording(folder):
    return {'body': read(folder / 'respuesta_http.json'), 'internal': read(folder / 'resultado_interno.json'),
            'log': (folder / 'log.txt').read_text(encoding='utf-8'), 'calls': jsonl(folder / 'llamadas.jsonl')}


def e4_recording(folder):
    internal = read(folder / 'respuesta.json')
    body = {'status': internal['status'], 'answer': internal['answer'], 'error': internal.get('error'), 'conversation_id': f'conv-{folder.name}'}
    return {'body': body, 'internal': internal, 'log': (folder / 'log.txt').read_text(encoding='utf-8'),
            'calls': [{**record, 'sent': True} for record in jsonl(folder / 'llamadas.jsonl')]}


R8 = CIERRE / 'revalidacion_r8' / 'salida'
R9 = CIERRE / 'revalidacion_r9' / 'salida' / 'F4_e6'
R13 = CIERRE / 'validacion_periodos_r13' / 'salida' / 'F_periodos'
R15 = CIERRE / 'validacion_periodos_r15' / 'salida' / 'F_p8'
E4 = R18 / 'e4' / 'ejecucion' / 'salida'
RECORDINGS = [http_recording(R8 / 'F1_e3b' / 'E3b'), http_recording(R8 / 'F2_c5' / 'C5a'), http_recording(R8 / 'F2_c5' / 'C5b'),
              *[http_recording(R13 / name) for name in ('P1', 'P2', 'P3', 'P3b', 'P3b_respuesta_fijada', 'P4', 'P5', 'P6', 'P6_respuesta_fijada', 'P7')],
              http_recording(R15 / 'P8'), http_recording(R9 / 'E6_r1'),
              *[e4_recording(E4 / name) for name in ('C1_sql_atlas', 'C2_sql_boreal', 'C3_monday_filtro', 'C4_rag_general')]]
LLM_LINE = next(line for line in (R9 / 'servidor.log').read_text(encoding='utf-8').splitlines() if line.startswith('[LLM CONFIG] ')) + '\n'

_r8 = read(CIERRE / 'revalidacion_r8' / 'congelado' / 'indice.json')['references']
_e4 = read(R18 / 'e4' / 'congelado' / 'indice.json')['references']
_r13 = read(CIERRE / 'validacion_periodos_r13' / 'salida' / 'resumen.json')['references']
_r15 = read(CIERRE / 'validacion_periodos_r15' / 'salida' / 'resumen.json')['references']
REFERENCES = json.loads(json.dumps({'E3b': _r8['E3b'], 'E6_reference_by_label': _r8['E6_reference_by_label'], 'atlas': _e4,
                                    'periodos': {**{pid: _r13[pid] for pid in ('P1', 'P2', 'P3', 'P3b', 'P4', 'P5', 'P6', 'P7')}, 'P8': _r15['P8']},
                                    'md5_support_cases': _r8['md5_support_cases'], 'md5_public_invoices': _r8['md5_public_invoices']}))
MATRIX = {'current_data': {'equal': True}, 'matrix': {zone: {'agree': 30} for zone in ('UTC', 'America/Lima')}}
COMPLEMENTS = {zone: {'complements': {'agree': 7}, 'identity': {'preserved': True}} for zone in ('UTC', 'America/Lima')}


def fake_tool(script, sql_path, out_path):
    return 0, MATRIX if 'matriz' in Path(out_path).name else COMPLEMENTS


def noon():
    return dt.datetime(2026, 11, 9, 12, 0, tzinfo=dt.timezone.utc)


class FakeServer:
    def __init__(self, out, ready=True):
        self.out, self.ready, self.log, self.stopped = out, ready, LLM_LINE, False
        self.registro = collections.defaultdict(list)

    def wait_ready(self):
        if not self.ready:
            raise SystemExit('El servidor terminó al arrancar (prueba)')
        return {}

    def log_text(self):
        return self.log

    def lines(self, name):
        return list(self.registro[name])

    def stop(self):
        self.stopped = True


class Replay:
    def __init__(self, mutate=None, ready=True):
        self.by_question = collections.defaultdict(list)
        for recording in RECORDINGS:
            self.by_question[recording['internal']['question'] if 'question' in recording['internal'] else None].append(recording)
        self.seen, self.mutate, self.ready, self.servers, self.posts = collections.Counter(), mutate, ready, [], []

    def start(self, out):
        server = FakeServer(out, self.ready)
        self.servers.append(server)
        return server

    def post(self, payload):
        question = payload['question']
        options = self.by_question[question]
        if not options:
            raise AssertionError(f'pregunta sin grabación: {question}')
        occurrence = self.seen[question]
        self.seen[question] += 1
        recording = copy.deepcopy(options[occurrence % len(options)])
        if self.mutate:
            self.mutate(question, occurrence, recording)
        server = self.servers[-1]
        server.log += recording['log']
        server.registro['llamadas.jsonl'] += recording['calls']
        server.registro['resultados.jsonl'].append({'result': recording['internal']})
        self.posts.append(payload)
        return 200, recording['body']


def state(conversation=None):
    return {'tables': True, 'rules': vh.EXPECTED_RULES, 'conversation_turns': 1 if conversation else 0, 'conversation_turns_total': 0}


def frozen():
    return {'commit': 'prueba', 'plan': eb.plan(), 'code_sha256': vh.codigo.backend_digest(), 'harness_sha256': eb.harness_sha256(), 'references': REFERENCES}


DEPENDENCIES = {'e2_under_contract': lambda sql: {'x': {'agrees': True}},
                'executor': lambda sql, zone: [{'etiqueta': k, 'recuento': v} for k, v in REFERENCES['E6_reference_by_label'].items()]}


def run(replay=None, clock=noon, **overrides):
    replay = replay or Replay()
    kwargs = {'frozen': frozen(), 'references': lambda: copy.deepcopy(REFERENCES), 'state': state, 'start': replay.start, 'post': replay.post,
              'free': lambda: True, 'code_problems': lambda models: [], 'temporal_check': lambda out: True, 'dependencies': DEPENDENCIES,
              'wait_free': lambda: None, 'clock': clock, 'usable': lambda refs: [], **overrides}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, patch.object(eb.e3, 'tool', fake_tool), \
            patch.object(eb.e3, 'e2_examples', lambda sql: {'x': {'agrees': True}}), patch('builtins.print'):
        summary = eb.ejecutar(Path(folder) / 'salida', **kwargs)
        files = sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob('resumen.json'))
    return summary, replay, files


def outcomes(summary, round_id=None):
    return {r['caso']: r['resultado'] for r in summary['registros'] if round_id is None or r['ronda'] == round_id}


class BateriaReproduccionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary, cls.replay, cls.files = run()

    def test_every_recorded_case_passes_in_each_of_the_three_rounds(self):
        self.assertIsNone(self.summary['stopped'])
        for case, row in self.summary['recuento'].items():
            with self.subTest(case=case):
                self.assertEqual(row['exitos_sobre_planificadas'], '3/3', [r for r in self.summary['registros'] if r['caso'] == case][0])

    def test_final_checks_are_exactly_the_planned_criteria(self):
        for record in self.summary['registros']:
            case = eb.BY_CASE[record['caso']]
            for role, turn in record['turnos'].items():
                if turn is None:
                    continue
                key = role if role == 'aclaracion' else ('final_tras_aclaracion' if record['ruta'] == 'aclaracion' else 'final')
                with self.subTest(case=record['caso'], role=role):
                    self.assertEqual(sorted(turn['checks']), sorted(case['criteria'][key]))

    def test_clarifications_are_recorded_as_such(self):
        routes = {(r['ronda'], r['caso']): (r['ruta'], r['resultado']) for r in self.summary['registros']}
        for round_id in ('R1', 'R2', 'R3'):
            for case in ('P3b', 'P6'):
                self.assertEqual(routes[(round_id, case)], ('aclaracion', 'pasa_tras_aclaracion'))
            self.assertEqual(routes[(round_id, 'C5b')], ('directa', 'pasa_directa'))
        self.assertEqual(self.summary['recuento']['P3b']['aclaraciones_pedidas'], 3)

    def test_requests_follow_the_plan(self):
        per_round = 3 + 9 + 2 + 1 + 4  # E3b, C5a y C5b; P1 a P8; respuestas fijadas de P3b y P6; E6; C1 a C4
        self.assertEqual(self.summary['ledger']['requests'], 3 * per_round)
        self.assertEqual(len(self.replay.servers), 3)
        self.assertTrue(all(server.stopped for server in self.replay.servers))
        self.assertEqual(self.files, ['salida/resumen.json'])

    def test_follow_ups_use_the_conversation_of_their_case(self):
        follow = [p for p in self.replay.posts if p['question'] in ('¿Y cuántas son en total?', '¿Y de prioridad HIGH?')]
        self.assertEqual(len(follow), 9)
        self.assertTrue(all(p.get('conversation_id') for p in follow))


class BateriaFallosTests(unittest.TestCase):
    def test_a_failure_is_counted_and_does_not_stop_the_battery(self):
        def mutate(question, occurrence, recording):
            if question.startswith('Muéstrame 5 facturas') and occurrence == 1:
                recording['internal']['answer'] = recording['body']['answer'] = 'Sin datos.'
        summary, replay, _ = run(Replay(mutate))
        self.assertIsNone(summary['stopped'])
        self.assertEqual(outcomes(summary, 'R2')['C5a'], 'no_pasa')
        self.assertEqual(outcomes(summary, 'R2')['C5b'], 'no_ejecutado_dependencia')
        self.assertEqual(outcomes(summary, 'R2')['E6'], 'pasa_directa')
        counts = summary['recuento']
        self.assertEqual((counts['C5a']['exitos_sobre_planificadas'], counts['C5a']['no_pasa']), ('2/3', 1))
        self.assertEqual((counts['C5b']['exitos_sobre_planificadas'], counts['C5b']['no_ejecutado_dependencia'], counts['C5b']['ejecutadas']), ('2/3', 1, 2))
        failed = next(r for r in summary['registros'] if r['ronda'] == 'R2' and r['caso'] == 'C5a')
        self.assertIn('respuesta_contiene_cada_fila', failed['criterios_fallidos'])

    def test_a_failed_clarification_is_not_a_success_and_the_reply_is_not_sent(self):
        def mutate(question, occurrence, recording):
            if question == '¿Y de prioridad HIGH?' and occurrence == 0:
                recording['body']['clarification']['id'] = None
        summary, replay, _ = run(Replay(mutate))
        self.assertEqual(outcomes(summary, 'R1')['P3b'], 'no_pasa_aclaracion')
        self.assertEqual(summary['recuento']['P3b']['exitos_sobre_planificadas'], '2/3')
        self.assertEqual(sum(1 for p in replay.posts if p['question'].startswith('Contar los casos creados esta semana')), 2)
        self.assertEqual(outcomes(summary, 'R1')['P6'], 'pasa_tras_aclaracion')

    def test_harness_error_is_recorded_and_the_round_continues(self):
        def broken(sql, zone):
            raise RuntimeError('fallo del contraste (prueba)')
        summary, _, _ = run(dependencies={**DEPENDENCIES, 'executor': broken})
        self.assertEqual({r['resultado'] for r in summary['registros'] if r['caso'] == 'E6'}, {'error_arnes'})
        self.assertEqual(summary['recuento']['E6']['exitos'], 0)
        self.assertEqual(summary['recuento']['C1']['exitos_sobre_planificadas'], '3/3')
        self.assertIn('RuntimeError', next(r for r in summary['registros'] if r['caso'] == 'E6')['error'])

    def test_request_limit_stops_and_the_rest_is_not_run(self):
        with patch.dict(eb.GLOBAL_LIMITS, {'max_requests': 5}):
            summary, replay, _ = run()
        self.assertEqual(len(replay.posts), 5)
        first = outcomes(summary, 'R1')
        self.assertEqual([first[c] for c in ('E3b', 'C5a', 'C5b', 'P1', 'P2')], ['pasa_directa'] * 5)
        self.assertEqual(first['P3'], 'no_ejecutado_parada')
        self.assertTrue(set(outcomes(summary, 'R2').values()) == set(outcomes(summary, 'R3').values()) == {'no_ejecutado_parada'})
        self.assertIn('Máximo global de peticiones', summary['stopped'])
        self.assertEqual(summary['recuento']['E3b']['exitos_sobre_planificadas'], '1/3')

    def test_recorder_limit_stops_after_the_case(self):
        def mutate(question, occurrence, recording):
            if question.startswith('Según el SLA') and occurrence == 0:
                recording['log'] += '[REGISTRADOR LIMITE] presupuesto (prueba)\n'
        summary, replay, _ = run(Replay(mutate))
        first = outcomes(summary, 'R1')
        self.assertEqual({first[c] for c in ('C1', 'C2', 'C3', 'C4')}, {'no_ejecutado_parada'})
        self.assertIn('límite del registrador en E6', summary['stopped'])
        self.assertEqual(len(replay.servers), 1)

    def test_server_not_ready_runs_nothing_in_that_round(self):
        summary, replay, _ = run(Replay(ready=False))
        self.assertEqual(set(outcomes(summary).values()), {'no_ejecutado_parada'})
        self.assertEqual(replay.posts, [])
        self.assertEqual(sum(r['exitos'] for r in summary['recuento'].values()), 0)

    def test_no_round_starts_near_utc_midnight(self):
        summary, replay, _ = run(clock=lambda: dt.datetime(2026, 11, 9, 23, 30, tzinfo=dt.timezone.utc))
        self.assertEqual(replay.servers, [])
        self.assertEqual(set(outcomes(summary).values()), {'no_ejecutado_parada'})
        self.assertIn('cambio de día UTC', summary['stopped'])

    def test_a_day_change_during_a_round_stops_the_next_rounds(self):
        moments = iter([noon(), noon() + dt.timedelta(days=1)])
        summary, replay, _ = run(clock=lambda: next(moments, noon() + dt.timedelta(days=1)))
        self.assertEqual(len(replay.servers), 1)
        self.assertTrue(all(r.get('dia_utc_cambiado') for r in summary['registros'] if r['ronda'] == 'R1'))
        self.assertEqual(set(outcomes(summary, 'R2').values()), {'no_ejecutado_parada'})
        self.assertIn('cambió el día UTC durante R1', summary['stopped'])


class BateriaParadasPreviasTests(unittest.TestCase):
    def assert_stops_before_server(self, message, **overrides):
        replay = Replay()
        with self.assertRaisesRegex(SystemExit, message):
            run(replay, **overrides)
        self.assertEqual(replay.servers, [])

    def test_changed_references_stop(self):
        changed = copy.deepcopy(REFERENCES)
        changed['periodos']['P8'] = 31
        self.assert_stops_before_server('referencias', references=lambda: changed)

    def test_changed_plan_or_code_or_harness_stop(self):
        for key, message in (('plan', 'plan'), ('code_sha256', 'backend'), ('harness_sha256', 'arnés')):
            with self.subTest(key=key):
                bad = {**frozen(), key: {'otro': 1}}
                self.assert_stops_before_server(message, frozen=bad)

    def test_code_models_rules_port_sources_and_zone_checks_stop(self):
        self.assert_stops_before_server('modelos', code_problems=lambda models: ['los modelos del servidor no son los de referencia_r15'])
        self.assert_stops_before_server('Monday', usable=lambda refs: ['el filtro Monday de referencia no tiene coincidencias'])
        self.assert_stops_before_server('8001', free=lambda: False)
        self.assert_stops_before_server('reglas', state=lambda conversation=None: {**state(), 'rules': []})
        self.assert_stops_before_server('zona', temporal_check=lambda out: False)

    def test_a_used_output_folder_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'x').write_text('x', encoding='utf-8')
            with self.assertRaisesRegex(SystemExit, 'una sola ejecución'):
                eb.ejecutar(folder, frozen=frozen())


class BateriaClasificacionTests(unittest.TestCase):
    def item(self, checks, passes=None):
        return {'checks': checks, 'passes': all(checks.values()) if passes is None else passes, 'seconds': 1, 'cost_usd': 0.1, 'calls': 2, 'http_status': 200}

    def test_a_missing_criterion_is_not_a_success(self):
        case = eb.BY_CASE['C1']
        checks = {key: True for key in case['criteria']['final'][1:]}
        record = eb.classify(case, {'C1': self.item(checks)}, 'R1')
        self.assertEqual(record['resultado'], 'no_pasa')
        self.assertEqual(record['criterios_ausentes'], [case['criteria']['final'][0]])

    def test_a_passing_clarification_without_final_turn_is_not_a_success(self):
        case = eb.BY_CASE['P6']
        clarification = self.item({key: True for key in case['criteria']['aclaracion']})
        self.assertEqual(eb.classify(case, {'P6_aclaracion': clarification}, 'R1')['resultado'], 'error_arnes')
        self.assertEqual(eb.classify(case, {'P6_aclaracion': clarification}, 'R1', stopped_here='límite')['resultado'], 'no_ejecutado_parada')

    def test_clarification_on_a_case_without_one_planned_is_not_a_success(self):
        case = eb.BY_CASE['P1']
        local = {'P1_aclaracion': self.item({'aclaracion_con_identificador': True}), 'P1': self.item({key: True for key in case['criteria']['final']})}
        self.assertEqual(eb.classify(case, local, 'R1')['resultado'], 'no_pasa_aclaracion')

    def test_tally_only_counts_successes(self):
        rows = [{'ronda': f'R{i}', 'caso': 'C1', 'ruta': None, 'segundos': 1, 'coste_usd': 0, 'resultado': outcome}
                for i, outcome in enumerate(('no_pasa', 'no_pasa_aclaracion', 'error_arnes'))]
        rows += [{'ronda': 'R1', 'caso': 'C2', 'ruta': 'aclaracion', 'segundos': 1, 'coste_usd': 0, 'resultado': 'pasa_tras_aclaracion'},
                 {'ronda': 'R2', 'caso': 'C2', 'ruta': None, 'segundos': 0, 'coste_usd': 0, 'resultado': 'no_ejecutado_dependencia'},
                 {'ronda': 'R3', 'caso': 'C2', 'ruta': None, 'segundos': 0, 'coste_usd': 0, 'resultado': 'no_ejecutado_parada'}]
        counts = eb.tally(rows)
        self.assertEqual(counts['C1']['exitos_sobre_planificadas'], '0/3')
        self.assertEqual((counts['C2']['exitos_sobre_planificadas'], counts['C2']['ejecutadas'], counts['C2']['aclaraciones_pedidas']), ('1/3', 1, 1))
        self.assertEqual(counts['C3']['registradas'], 0)


class BateriaPlanTests(unittest.TestCase):
    def test_cases_order_blocks_and_questions(self):
        self.assertEqual([c['case'] for c in eb.CASES], ['E3b', 'C5a', 'C5b', 'P1', 'P2', 'P3', 'P3b', 'P4', 'P5', 'P6', 'P7', 'P8', 'E6', 'C1', 'C2', 'C3', 'C4'])
        self.assertEqual([c['case'] for c in eb.CASES if c['block'] == 'B'], ['C1', 'C2', 'C3', 'C4'])
        self.assertEqual(eb.BY_CASE['P8']['turn']['reference_sql'], "SELECT count(*) FROM support.cases c WHERE c.status IN ('OPEN', 'IN_PROGRESS')")
        self.assertEqual(eb.BY_CASE['E6']['turn']['question'], eb.e3.QUESTION_E6)

    def test_dependencies_come_first_and_are_follow_ups(self):
        order = [c['case'] for c in eb.CASES]
        for case, needed in eb.DEPENDENCIES.items():
            self.assertLess(order.index(needed), order.index(case))
            self.assertEqual(eb.BY_CASE[case]['turn']['after'], needed)
        self.assertFalse(any('requires_passed' in c['turn'] for c in eb.CASES))

    def test_limits(self):
        self.assertEqual((eb.ROUNDS, eb.GLOBAL_LIMITS, eb.ROUND_LIMITS, eb.MIN_ROUND_BUDGET), (3, {'budget_usd': 5.5, 'max_attempts': 600, 'max_requests': 75},
                                                                                                {'budget_usd': 3.0, 'max_attempts': 200}, 1.6))
        self.assertIs(eb.rv.GLOBAL_LIMITS, eb.GLOBAL_LIMITS)

    def test_named_evaluators_are_wired_and_frozen(self):
        self.assertIn('columnas_identificadas_por_nombre', eb.BY_CASE['E6']['criteria']['final'])
        self.assertIn('columnas_identificadas_por_nombre', eb.BY_CASE['E3b']['criteria']['final'])
        names = {p.name for p in eb.harness_files()}
        self.assertTrue({'evaluador_e6.py', 'evaluador_por_nombre.py', 'cableado.py', 'ejecutar_bateria.py', 'validacion_periodos.py',
                         'validacion_periodos_r15.py', 'revalidacion_r8.py', 'comprobar_e3.py', 'comprobar_e4.py'} <= names)

    def test_spec_file_matches_the_plan(self):
        self.assertEqual(read(eb.SPEC)['plan'], eb.plan())

    def test_frozen_index_matches_when_present(self):
        if not eb.FROZEN.exists():
            self.skipTest('sin congelación todavía')
        index = read(eb.FROZEN)
        self.assertEqual(index['plan'], eb.plan())
        self.assertEqual(index['harness_sha256'], eb.harness_sha256())
        self.assertEqual(index['code_sha256'], vh.codigo.backend_digest())

    def test_minutes_to_midnight(self):
        at = lambda h, m, s=0: eb.minutes_to_utc_midnight(dt.datetime(2026, 11, 9, h, m, s, tzinfo=dt.timezone.utc))
        self.assertEqual((at(0, 0), at(23, 0), at(23, 0, 1), at(22, 59)), (1440, 60, 59, 61))


if __name__ == '__main__':
    unittest.main(verbosity=1)
