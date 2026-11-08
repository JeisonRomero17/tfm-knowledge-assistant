"""Pruebas SIN red, LLM ni base de validacion_periodos.py, con servidor simulado."""
import copy
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


vp = load('validacion_periodos', HERE / 'validacion_periodos.py')
base = load('prueba_r8', HERE.parent / 'revalidacion_r8' / 'prueba_revalidacion_r8_offline.py')
base.rv, base.vh, base.e3 = vp.rv, vp.rv.vh, vp.rv.e3
rv = vp.rv
CASE = {case['id']: case for case in vp.CASES}
DAY = '2026-11-08'
LISTING = [['INV-1001', 'PROCESSED'], ['INV-1002', 'PROCESSED'], ['INV-1003', 'REJECTED'], ['INV-1004', 'PENDING']]
REFERENCES = {'P1': 0, 'P2': 0, 'P3': 0, 'P3b': 0, 'P4': 0, 'P5': 40, 'P6': 10, 'P7': sorted(LISTING), 'P8': 16, 'md5_support_cases': 'a', 'md5_public_invoices': 'b'}
INTERVALS = {'P1': ('2026-11-08', '2026-11-09'), 'P2': ('2026-11-07', '2026-11-08'), 'P3': ('2026-11-02', '2026-11-09'), 'P3b': ('2026-11-02', '2026-11-09'), 'P4': ('2026-11-02', '2026-11-09'),
             'P5': (None, '2026-11-08'), 'P6': (None, '2026-11-08'), 'P7': (None, '2026-11-08')}


def sql_for(case):
    where = [f'({vp.expected_conjunct(case["period"], case["column"])})'] if case['period'] else []
    where += [f'({options[0]})' for options in case['filters']]
    if case['operation'] == 'list':
        columns = ', '.join(f'"{c}"' for c in case['columns'])
        return f'SELECT {columns}\nFROM {case["entity"]}\nWHERE {where[0]}\nLIMIT {case["limit"]};'
    return f'SELECT COUNT(*) AS count\nFROM {case["entity"]}\nWHERE ' + '\n  AND '.join(where) + ';'


def internal_for(id_, instant=None, **changes):
    case = CASE[id_]
    instant = instant or f'{DAY}T19:43:{list(CASE).index(id_):02d}.0Z'
    value = REFERENCES[id_]
    rows = [{'invoice_number': a, 'status': b} for a, b in LISTING[:3]] if case['operation'] == 'list' else [{'count': value}]
    bounds, conditions = [], []
    if case['period']:
        start, end = INTERVALS[id_]
        bounds = [{'key': 'periodo', 'column': case['column'], 'period': case['period'], 'lower': 'x' if start else None, 'upper': 'y', 'from': start, 'to': end}]
        conditions = [{'kind': 'column', 'column': case['column'], 'value_source': case['period']}]
    temporal = {'instant_utc': instant, 'day_basis': 'utc_transaction_day', 'day_verified': True, 'transaction_day_utc': DAY, 'relative_bounds': bounds,
                'columns_without_documented_zone': [vp.NOTICE] if case['notice'] else []} if case['period'] else None
    body = 'Las facturas son: ' + ', '.join(f'{a} {b}' for a, b in LISTING[:3]) if case['operation'] == 'list' else f'Hay {value}.'
    lines = []
    if case['period']:
        start, end = INTERVALS[id_]
        lines.append(vp.bound_line(case, vp.dt.date.fromisoformat(start) if start else None, vp.dt.date.fromisoformat(end)))
    if case['notice']:
        lines.append(f'**Sin zona documentada:** {vp.NOTICE}.')
    answer = f'{body}\n\n**Criterios aplicados**\n\n' + '\n'.join(f'- {line}' for line in lines)
    data = {'rows': rows, 'generated_sql': sql_for(case), 'selection_contract': {'bindings': {'periodo': {'binding': {'conditions': conditions}}}}}
    if temporal is not None:
        data['temporal_reference'] = temporal
    internal = {'question': case['question'], 'status': 'success', 'error': None, 'answer': answer, 'steps': {'step_1': {'tool': 'sql_query', 'domain': case['domain'], 'status': 'success', 'result': data}}}
    for key, value in changes.items():
        if key == 'answer':
            internal['answer'] = value
        elif key == 'temporal':
            data['temporal_reference'].update(value)
        else:
            data[key] = value
    return internal


def answer_of(internal, cost=0.06, attempts=8):
    return (base.published(internal), internal, cost, attempts, '')


def answers(**replaced):
    questions = {}
    for id_, case in CASE.items():
        entry = replaced.get(id_, answer_of(internal_for(id_)))
        if case['question'] in questions:
            existing = questions[case['question']]
            questions[case['question']] = (existing if isinstance(existing, list) else [existing]) + [entry]
        else:
            questions[case['question']] = entry
    questions.update(replaced.get('extra', {}))
    return questions


def run(data):
    return base.run(data, references=copy.deepcopy(REFERENCES), frozen_override={'references': REFERENCES})


class PlanPeriodosTests(unittest.TestCase):
    def test_exact_plan_and_limits(self):
        self.assertEqual([c['id'] for c in vp.CASES], ['P1', 'P2', 'P3', 'P3b', 'P4', 'P5', 'P6', 'P7', 'P8'])
        self.assertEqual(rv.GLOBAL_LIMITS, {'budget_usd': 2.50, 'max_attempts': 110, 'max_requests': 11})
        self.assertEqual([(p['id'], p['budget_usd'], p['max_attempts']) for p in rv.PHASES], [('F_periodos', 2.5, 110)])

    def test_literal_questions(self):
        self.assertEqual(CASE['P1']['question'], '¿Cuántos casos de Cobalto se crearon hoy?')
        self.assertEqual(CASE['P4']['question'], '¿Cuántas facturas de Atlas se crearon en los últimos siete días?')
        self.assertEqual(CASE['P8']['question'], '¿Cuántos casos de Cobalto están abiertos hoy?')
        self.assertEqual((CASE['P3b']['after'], CASE['P6']['after']), ('P3', 'P5'))

    def test_every_period_has_a_case(self):
        self.assertEqual({c['period'] for c in vp.CASES if c['period']}, set(vp.LABELS))

    def test_expected_intervals_are_independent_of_the_compiler(self):
        day = vp.dt.date(2026, 11, 8)
        self.assertEqual(vp.expected_interval('current_week', day), (vp.dt.date(2026, 11, 2), vp.dt.date(2026, 11, 9)))
        self.assertEqual(vp.expected_interval('last_seven_days', day), (vp.dt.date(2026, 11, 2), vp.dt.date(2026, 11, 9)))
        self.assertEqual(vp.expected_interval('current_week', vp.dt.date(2026, 11, 9))[0], vp.dt.date(2026, 11, 9))

    def test_freeze_covers_the_boundary_checks(self):
        names = [p.name for p in rv.harness_files()]
        for expected in ('validacion_periodos.py', 'comprobar_periodos.py', 'comprobar_antes_de_hoy.py', 'comprobar_dia_utc.py', 'registrador.py'):
            self.assertIn(expected, names)
        self.assertEqual(len(names), len(set(names)))

    def test_refuses_without_authorization(self):
        for args in (['ejecutar', 'x'], []):
            done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(HERE / 'validacion_periodos.py'), *args], capture_output=True, text=True, cwd='.')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Sin autorización', done.stderr)


class EjecucionPeriodosTests(unittest.TestCase):
    def test_happy_run(self):
        summary, script = run(answers())
        self.assertTrue(summary['passes'], {k: [n for n, v in t['checks'].items() if not v] for k, t in summary['turns'].items()})
        self.assertEqual(summary['ledger']['requests'], 9)
        self.assertEqual(base.FakeServer.instances[0].limits, {'budget_usd': 2.5, 'max_attempts': 110})

    def failing(self, id_, check, **changes):
        summary, _ = run(answers(**{id_: answer_of(internal_for(id_, **changes))}))
        self.assertFalse(summary['passes'])
        self.assertFalse(summary['turns'][id_]['checks'][check], summary['turns'][id_]['checks'])

    def test_zero_is_not_enough_without_the_period_sql(self):
        self.failing('P1', 'sql_forma_exacta', generated_sql='SELECT COUNT(*) AS count\nFROM support.cases;')

    def test_zero_with_the_wrong_period_fails(self):
        self.failing('P1', 'sql_forma_exacta', generated_sql=sql_for(CASE['P2']).replace('public.invoices', 'support.cases'))

    def test_wrong_column_fails(self):
        self.failing('P1', 'sql_forma_exacta', generated_sql=sql_for(CASE['P1']).replace('created_at', 'updated_at'))

    def test_unrequested_extra_filter_fails(self):
        self.failing('P1', 'sql_forma_exacta', generated_sql=sql_for(CASE['P1']).replace(';', '\n  AND ("priority" = \'HIGH\');'))

    def test_period_must_be_typed(self):
        self.failing('P1', 'periodo_tipado_en_la_seleccion', selection_contract={'bindings': {}})

    def test_applied_limits_are_compared_with_the_transaction_day(self):
        bounds = [{'column': 'created_at', 'period': 'current_day', 'from': '2026-11-07', 'to': '2026-11-08'}]
        self.failing('P1', 'limites_aplicados_correctos', temporal={'relative_bounds': bounds})

    def test_missing_limits_fail(self):
        self.failing('P1', 'limites_aplicados_correctos', temporal={'relative_bounds': []})

    def test_unverified_day_fails(self):
        self.failing('P1', 'dia_utc_comprobado', temporal={'day_verified': False})

    def test_limits_must_be_shown_with_their_zone(self):
        self.failing('P1', 'limites_visibles_en_la_respuesta', answer='Hay 0.\n\n**Criterios aplicados**\n\n- created_at, hoy (límites no comprobados)')

    def test_zero_inside_a_date_is_not_a_stated_value(self):
        self.assertFalse(vp.value_is_stated(0, '2026-11-08 00:00 UTC'))
        self.assertTrue(vp.value_is_stated(0, 'No hay casos.'))
        self.assertTrue(vp.value_is_stated(0, 'Hay 0 casos.'))
        self.assertFalse(vp.value_is_stated(40, 'Hay 140 casos.'))

    def test_undocumented_notice_is_required(self):
        internal = internal_for('P2')
        internal['answer'] = internal['answer'].replace('**Sin zona documentada:**', 'Nota:')
        summary, _ = run(answers(P2=answer_of(internal)))
        self.assertFalse(summary['turns']['P2']['checks']['aviso_de_columna_coherente'])

    def test_listing_rows_must_be_in_the_reference(self):
        self.failing('P7', 'resultado_igual_referencia', rows=[{'invoice_number': 'X', 'status': 'Y'}] * 3)

    def test_listing_extra_column_fails(self):
        self.failing('P7', 'sql_forma_exacta', generated_sql=sql_for(CASE['P7']).replace('"status"', '"status", "invoice_id"'))

    def test_control_with_a_date_filter_fails(self):
        self.failing('P8', 'sin_filtro_temporal', generated_sql=f'SELECT COUNT(*) AS count\nFROM support.cases\nWHERE ("status" = \'OPEN\')\n  AND ({vp.expected_conjunct("current_day", "created_at")});')

    def test_first_failure_stops_the_rest(self):
        summary, script = run(answers(P1=answer_of(internal_for('P1', generated_sql='SELECT COUNT(*) AS count\nFROM support.cases;'))))
        self.assertEqual(len(script.payloads), 1)
        self.assertNotIn('P2', summary['turns'])

    def test_boundary_checks_failure_stops_before_any_server(self):
        base.FakeServer.instances = []
        with self.assertRaises(SystemExit):
            base.run(answers(), references=copy.deepcopy(REFERENCES), frozen_override={'references': REFERENCES}, temporal=False)
        self.assertEqual(base.FakeServer.instances, [])

    def test_frozen_changes_stop_before_starting(self):
        with self.assertRaises(SystemExit):
            base.run(answers(), references=copy.deepcopy(REFERENCES), frozen_override={'plan': {'x': 1}})
        self.assertEqual(base.FakeServer.instances, [])

    def test_global_cost_counts_every_attempt_including_retries(self):
        summary, _ = run(answers())
        phase = summary['ledger']['phases'][0]
        self.assertEqual(phase['attempts'], 9 * 8)
        self.assertEqual(phase['sdk_retries'], 9 * 7)
        self.assertAlmostEqual(summary['ledger']['cost_usd'], 9 * 0.06, places=5)


class SeguimientosPeriodosTests(unittest.TestCase):
    def follow(self, instant='2026-11-08T19:43:03.0Z', **changes):
        return answer_of(internal_for('P3b', instant=instant, **changes))

    def base_answers(self, **replaced):
        data = answers(**replaced)
        return data

    def question_answers(self, p3b, p6=None):
        data = answers()
        data['¿Y de prioridad HIGH?'] = [p3b, p6 or answer_of(internal_for('P6'))]
        return data

    def test_follow_up_passes(self):
        summary, _ = run(self.question_answers(self.follow()))
        self.assertTrue(summary['turns']['P3b']['passes'], summary['turns']['P3b']['checks'])
        self.assertEqual(summary['turns']['P3b']['route'], 'directa')

    def test_lost_filter_fails(self):
        internal = internal_for('P3b', generated_sql=sql_for(CASE['P3']))
        summary, _ = run(self.question_answers(answer_of(internal)))
        self.assertFalse(summary['turns']['P3b']['checks']['filtros_conservados'])

    def test_lost_period_fails(self):
        internal = internal_for('P3b', generated_sql='SELECT COUNT(*) AS count\nFROM support.cases\nWHERE ("priority" = \'HIGH\');')
        summary, _ = run(self.question_answers(answer_of(internal)))
        self.assertFalse(summary['turns']['P3b']['checks']['sql_forma_exacta'])

    def test_limits_must_come_from_a_new_transaction(self):
        summary, _ = run(self.question_answers(self.follow(instant='2026-11-08T19:43:02.0Z')))
        self.assertFalse(summary['turns']['P3b']['checks']['limites_de_una_nueva_transaccion'])

    def clarification(self, message='¿Quieres mantener esta semana y filtrar por prioridad HIGH?', labels=('Mantener esta semana con prioridad HIGH', 'Otra')):
        internal = {'status': 'clarification_required', 'steps': {}, 'answer': message, 'error': None, 'question': 'x',
                    'clarification': {'id': 'c1', 'message': message, 'options': [{'id': str(i), 'label': label} for i, label in enumerate(labels, 1)]}}
        return ({**base.published(internal), 'clarification': internal['clarification']}, internal, 0.02, 3, '')

    def test_clarification_route_is_recorded_separately_and_counts(self):
        data = self.question_answers(self.clarification())
        data[CASE['P3b']['fixed_reply']] = self.follow()
        summary, script = run(data)
        self.assertEqual(summary['turns']['P3b']['route'], 'aclaracion')
        self.assertIn('P3b_aclaracion', summary['turns'])
        self.assertEqual(summary['ledger']['requests'], 10)
        reply = next(p for p in script.payloads if p['question'] == CASE['P3b']['fixed_reply'])
        self.assertEqual(reply['clarification_id'], 'c1')

    def test_irrelevant_clarification_gets_no_reply(self):
        data = self.question_answers(self.clarification(message='¿Qué necesitas?', labels=('Otra cosa',)))
        data[CASE['P3b']['fixed_reply']] = self.follow()
        summary, script = run(data)
        self.assertFalse(summary['turns']['P3b_aclaracion']['checks']['aclaracion_pertinente'])
        self.assertNotIn(CASE['P3b']['fixed_reply'], [p['question'] for p in script.payloads])
        self.assertFalse(summary['passes'])

    def test_two_clarifications_stay_within_the_request_limit(self):
        data = self.question_answers(self.clarification(), self.clarification(message='¿Mantener el periodo y filtrar por prioridad HIGH?', labels=('Mantener antes de hoy con prioridad HIGH', 'Otra')))
        data[CASE['P3b']['fixed_reply']] = self.follow()
        data[CASE['P6']['fixed_reply']] = answer_of(internal_for('P6'))
        summary, _ = run(data)
        self.assertEqual(summary['ledger']['requests'], 11)
        self.assertTrue(summary['passes'], {k: [n for n, v in t['checks'].items() if not v] for k, t in summary['turns'].items()})


if __name__ == '__main__':
    unittest.main(verbosity=1)
