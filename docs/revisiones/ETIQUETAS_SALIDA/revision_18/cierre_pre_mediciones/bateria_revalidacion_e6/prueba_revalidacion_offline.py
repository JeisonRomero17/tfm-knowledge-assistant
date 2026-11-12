"""Pruebas SIN red, LLM ni base del ejecutor de la revalidación centrada en E6.

Reutiliza los ayudantes de reproducción de la batería (bateria_mediciones/prueba_bateria_offline.py, sin modificarlo): salidas
reales grabadas de E3b y E6, servidor y contrastes simulados. Sus clases de prueba suponen los 17 casos y 3 rondas de la
batería, así que aquí no se importan: se prueban el plan, los límites, la reproducción y las paradas de esta revalidación.
"""
import copy
import importlib.util
import json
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


rev = load('ejecutar_revalidacion_e6_prueba', HERE / 'ejecutar_revalidacion.py')
base = load('prueba_bateria_base_e6', HERE.parent / 'bateria_mediciones' / 'prueba_bateria_offline.py')
base.eb, base.vh = rev.eb, rev.eb.vh  # los ayudantes usan el ejecutor de esta revalidación
original = load('ejecutar_bateria_original_e6', HERE.parent / 'bateria_mediciones' / 'ejecutar_bateria.py')
E6_IDS = [f'E6_{n}' for n in range(1, 7)]
SLA = 'Según el SLA'


class RevalidacionE6PlanTests(unittest.TestCase):
    def test_cases_rounds_dependencies_and_limits(self):
        plan = rev.eb.plan()
        self.assertEqual(plan['orden'], ['E3b', *E6_IDS])
        self.assertEqual(plan['rondas'], 1)
        self.assertEqual(plan['dependencias'], {})
        self.assertEqual(plan['limites_globales'], {'budget_usd': 3.50, 'max_attempts': 110, 'max_requests': 10})
        self.assertEqual(plan['limites_por_ronda'], {'budget_usd': 3.50, 'max_attempts': 110})
        self.assertIs(rev.eb.rv.GLOBAL_LIMITS, rev.eb.GLOBAL_LIMITS)

    def test_same_questions_kinds_and_criteria_as_the_battery(self):
        cases = {case['case']: case for case in rev.eb.CASES}
        self.assertEqual({k: v for k, v in cases['E3b'].items()}, original.BY_CASE['E3b'])
        for case_id in E6_IDS:
            with self.subTest(case_id):
                case = cases[case_id]
                self.assertEqual(case['turn']['id'], case_id)
                self.assertEqual({**case, 'case': 'E6', 'turn': {**case['turn'], 'id': 'E6'}}, original.BY_CASE['E6'])
        self.assertEqual(original.BY_CASE['E6']['case'], 'E6')  # las copias no alteran el ejecutor original

    def test_paths_frozen_files_and_code_reference(self):
        self.assertEqual(rev.eb.FROZEN, HERE / 'congelado' / 'indice.json')
        self.assertEqual(rev.eb.SPEC, HERE / 'bateria.json')
        names = [path.name for path in rev.eb.harness_files()]
        self.assertIn('ejecutar_revalidacion.py', names)
        self.assertIn('ejecutar_bateria.py', names)
        self.assertEqual(rev.eb.vh.codigo.REFERENCE.parent.name, 'referencia_r20')
        reference = json.loads(rev.eb.vh.codigo.REFERENCE.read_text(encoding='utf-8'))
        self.assertEqual(reference['code'], rev.eb.vh.codigo.backend_code())

    def test_earlier_evidence_is_untouched(self):
        for folder in ('bateria_mediciones', 'bateria_revalidacion_2', 'bateria_revalidacion_3'):
            self.assertTrue((HERE.parent / folder / 'salida' / 'resumen.json').exists())
            self.assertNotEqual(rev.eb.FROZEN, HERE.parent / folder / 'congelado' / 'indice.json')

    def test_spec_file_matches_the_plan_when_present(self):
        if rev.eb.SPEC.exists():
            self.assertEqual(json.loads(rev.eb.SPEC.read_text(encoding='utf-8'))['plan'], rev.eb.plan())

    def test_frozen_index_matches_when_present(self):
        if rev.eb.FROZEN.exists():
            frozen = json.loads(rev.eb.FROZEN.read_text(encoding='utf-8'))
            self.assertEqual(frozen['plan'], rev.eb.plan())
            self.assertEqual(frozen['code_sha256'], rev.eb.vh.codigo.backend_digest())
            self.assertEqual(frozen['harness_sha256'], rev.eb.harness_sha256())


class RevalidacionE6ReproduccionTests(unittest.TestCase):
    def test_every_recorded_case_passes_once(self):
        summary, replay, files = base.run()
        self.assertIsNone(summary['stopped'])
        self.assertEqual(base.outcomes(summary), {case: 'pasa_directa' for case in ['E3b', *E6_IDS]})
        self.assertEqual(len(replay.servers), 1)
        self.assertEqual(sum(1 for p in replay.posts if p['question'].startswith(SLA)), 6)
        self.assertEqual(len(replay.posts), 7)
        self.assertTrue(all('conversation_id' not in p for p in replay.posts))  # cada ejecución, su propia conversación
        self.assertEqual({k: v['exitos_sobre_planificadas'] for k, v in summary['recuento'].items()},
                         {case: '1/1' for case in ['E3b', *E6_IDS]})
        self.assertEqual(files, ['salida/resumen.json'])

    def test_a_failed_e6_is_counted_and_the_rest_continue(self):
        def mutate(question, occurrence, recording):
            if question.startswith(SLA) and occurrence == 1:
                recording['internal']['answer'] = recording['body']['answer'] = 'Sin datos.'
        summary, _, _ = base.run(base.Replay(mutate))
        result = base.outcomes(summary)
        self.assertEqual(result['E6_2'], 'no_pasa')
        self.assertEqual({result[c] for c in E6_IDS if c != 'E6_2'}, {'pasa_directa'})
        self.assertEqual(summary['recuento']['E6_2']['exitos_sobre_planificadas'], '0/1')

    def test_request_limit_stops_and_the_rest_is_not_run(self):
        with patch.dict(rev.eb.GLOBAL_LIMITS, {'max_requests': 3}):
            summary, replay, _ = base.run()
        self.assertEqual(len(replay.posts), 3)
        result = base.outcomes(summary)
        self.assertEqual([result[c] for c in ('E3b', 'E6_1', 'E6_2')], ['pasa_directa'] * 3)
        self.assertEqual({result[c] for c in E6_IDS[2:]}, {'no_ejecutado_parada'})
        self.assertIn('Máximo global de peticiones', summary['stopped'])

    def test_recorder_limit_stops_after_the_case(self):
        def mutate(question, occurrence, recording):
            if question.startswith(SLA) and occurrence == 0:
                recording['log'] += '[REGISTRADOR LIMITE] presupuesto (prueba)\n'
        summary, replay, _ = base.run(base.Replay(mutate))
        result = base.outcomes(summary)
        self.assertEqual({result[c] for c in E6_IDS[1:]}, {'no_ejecutado_parada'})
        self.assertIn('límite del registrador en E6_1', summary['stopped'])
        self.assertEqual(len(replay.posts), 2)

    def test_pre_checks_stop_before_the_server(self):
        for overrides, message in (({'free': lambda: False}, '8001'), ({'temporal_check': lambda out: False}, 'zona'),
                                   ({'frozen': {**base.frozen(), 'plan': {'otro': 1}}}, 'plan'),
                                   ({'code_problems': lambda models: ['el backend no es referencia_r20']}, 'referencia_r20')):
            with self.subTest(message):
                replay = base.Replay()
                with self.assertRaisesRegex(SystemExit, message):
                    base.run(replay, **overrides)
                self.assertEqual(replay.servers, [])

    def test_no_run_near_utc_midnight(self):
        import datetime as dt
        summary, replay, _ = base.run(clock=lambda: dt.datetime(2026, 11, 9, 23, 30, tzinfo=dt.timezone.utc))
        self.assertEqual(replay.servers, [])
        self.assertEqual(set(base.outcomes(summary).values()), {'no_ejecutado_parada'})

    def test_a_used_output_folder_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'x').write_text('x', encoding='utf-8')
            with self.assertRaisesRegex(SystemExit, 'una sola ejecución'):
                rev.eb.ejecutar(folder, frozen=base.frozen())


if __name__ == '__main__':
    unittest.main(verbosity=1)
