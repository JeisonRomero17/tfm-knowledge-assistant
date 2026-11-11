"""Regresión SIN red, LLM ni base del evaluador de E6 por nombre de columna, con los SQL guardados de los dos brazos (sql_guardados_e6.json).

Portada de mejora/m2-b (comparacion_m2/prueba_evaluador_e6_offline.py). Se quitan las pruebas propias de M2 (servidor del brazo, congelación y
veredicto de la fase 2) y se añaden las del cableado sobre el arnés de la base.
"""
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ev = load('evaluador_e6_prueba', HERE / 'evaluador_e6.py')
FIXTURE = json.loads((HERE / 'sql_guardados_e6.json').read_text(encoding='utf-8'))
REFERENCE = FIXTURE['referencia_e6']


def response(arm, answer=''):
    item = json.loads(json.dumps(FIXTURE['brazos'][arm]))
    return {'question': item['question'], 'status': 'success', 'answer': answer,
            'steps': {item['step_id']: {'step_id': item['step_id'], 'tool': item['tool'], 'domain': item['domain'], 'status': 'success', 'result': item['result']}}}


def data_of(arm):
    return response(arm)['steps'][FIXTURE['brazos'][arm]['step_id']]['result']


class E6FixtureOrigenTests(unittest.TestCase):
    def test_fixture_comes_from_the_recorded_outputs(self):
        for arm, blob in (('control', '04ef08528dd3b9ca55b492954f21c8fe85452d89'), ('m2', 'da0027cbaa6a36bd5479599668a8051ad80c1515')):
            with self.subTest(arm=arm):
                origin = FIXTURE['brazos'][arm]['origen']
                self.assertEqual(origin['blob_git'], blob)
                self.assertTrue(origin['ruta'].endswith(f'E6_p1_{arm}/E6_p1_{arm}/resultado_interno.json'))

    def test_fixture_matches_the_branch_when_it_is_available(self):
        done = subprocess.run(['git', 'cat-file', '-e', FIXTURE['brazos']['m2']['origen']['blob_git']], capture_output=True)
        if done.returncode != 0:
            self.skipTest('el blob de mejora/m2-b no está en este repositorio')
        for arm, item in FIXTURE['brazos'].items():
            with self.subTest(arm=arm):
                raw = subprocess.run(['git', 'cat-file', '-p', item['origen']['blob_git']], capture_output=True, check=True).stdout
                self.assertEqual(hashlib.sha256(raw).hexdigest(), item['origen']['sha256'])
                full = json.loads(raw)
                step = full['steps'][item['step_id']]
                self.assertEqual(step['tool'], 'sql_query')
                for key, value in item['result'].items():
                    self.assertEqual(step['result'][key], value, key)
                self.assertEqual(full['answer'], item['answer'])

    def test_the_m2_arm_contains_assigned_agent_id(self):
        self.assertEqual(data_of('m2')['columns'], ['assigned_agent_id', 'agente_asignado', 'casos_sla_incumplido'])
        self.assertIn('c.assigned_agent_id', data_of('m2')['generated_sql'])
        self.assertEqual(data_of('control')['columns'], ['nombre_agente', 'casos_sla_incumplido'])


class E6ColumnasPorNombreTests(unittest.TestCase):
    def test_recorded_columns_of_every_e6_form(self):
        for names, expected in ((['agente', 'casos_sla_incumplido'], ('agente', 'casos_sla_incumplido')), (['agente_asignado', 'casos_sla_incumplido'], ('agente_asignado', 'casos_sla_incumplido')),
                                (['nombre_agente', 'casos_sla_incumplido'], ('nombre_agente', 'casos_sla_incumplido')), (['agente_asignado', 'casos_con_sla_incumplido'], ('agente_asignado', 'casos_con_sla_incumplido')),
                                (['assigned_agent_id', 'agente_asignado', 'casos_sla_incumplido'], ('agente_asignado', 'casos_sla_incumplido')), (['etiqueta', 'recuento'], ('etiqueta', 'recuento'))):
            with self.subTest(names=names):
                self.assertEqual(ev.resolve_columns(names), expected)

    def test_position_does_not_matter(self):
        self.assertEqual(ev.resolve_columns(['casos_sla_incumplido', 'assigned_agent_id', 'agente_asignado']), ('agente_asignado', 'casos_sla_incumplido'))
        rows = [{'casos_sla_incumplido': 4, 'assigned_agent_id': 2, 'agente_asignado': 'Luis Mendoza'}]
        self.assertEqual(ev.by_label(rows), {'Luis Mendoza': 4})

    def test_missing_count_is_an_explicit_error(self):
        for names in (['agente', 'assigned_agent_id'], ['agente', 'importe']):
            with self.subTest(names=names), self.assertRaisesRegex(ev.E6ColumnError, 'Falta la columna de recuento'):
                ev.resolve_columns(names)

    def test_missing_label_is_an_explicit_error(self):
        with self.assertRaisesRegex(ev.E6ColumnError, 'Falta la columna de etiqueta'):
            ev.resolve_columns(['assigned_agent_id', 'casos_sla_incumplido'])

    def test_ambiguous_columns_are_explicit_errors(self):
        with self.assertRaisesRegex(ev.E6ColumnError, 'recuento ambigua'):
            ev.resolve_columns(['agente', 'casos_sla_incumplido', 'total_casos'])
        with self.assertRaisesRegex(ev.E6ColumnError, 'etiqueta ambigua'):
            ev.resolve_columns(['agente', 'nombre_agente', 'casos_sla_incumplido'])

    def test_identifier_never_counts_even_with_a_recognized_word(self):
        with self.assertRaisesRegex(ev.E6ColumnError, 'Falta la columna de recuento'):
            ev.resolve_columns(['agente', 'case_count_id'])
        self.assertEqual(ev.resolve_columns(['agente', 'casos', 'codigo_caso']), ('agente', 'casos'))

    def test_non_integer_count_is_an_explicit_error(self):
        for value in ('4', 4.5, None, True):
            with self.subTest(value=value), self.assertRaisesRegex(ev.E6ColumnError, 'no es entero'):
                ev.by_label([{'agente': 'A', 'casos': value}])

    def test_repeated_label_is_an_explicit_error(self):
        with self.assertRaisesRegex(ev.E6ColumnError, 'repetida'):
            ev.by_label([{'agente': 'A', 'casos': 1}, {'agente': 'A', 'casos': 2}])


class E6SqlGuardadoTests(unittest.TestCase):
    def test_saved_sql_with_assigned_agent_id_is_read_by_name(self):
        self.assertEqual(ev.by_label(data_of('m2')['rows']), REFERENCE)

    def test_the_positional_reading_of_the_base_was_wrong(self):
        rv_by_label = load('revalidacion_r8_original', HERE.parent.parent / 'cierre_pre_mediciones' / 'revalidacion_r8' / 'revalidacion_r8.py').by_label
        # El primer entero es assigned_agent_id: la base toma los identificadores como recuentos.
        self.assertEqual(rv_by_label(data_of('m2')['rows']), {'Luis Mendoza': 2, 'Diego Salazar': 4, 'José Castro': 6})
        self.assertNotEqual(rv_by_label(data_of('m2')['rows']), REFERENCE)
        self.assertEqual(rv_by_label(data_of('control')['rows']), REFERENCE)

    def test_saved_control_is_read_identically(self):
        self.assertEqual(ev.by_label(data_of('control')['rows']), REFERENCE)

    def test_normalized_sql_only_exposes_the_named_columns_in_fixed_order(self):
        data = data_of('m2')
        sql = ev.normalized_sql(data['generated_sql'], 'agente_asignado', 'casos_sla_incumplido')
        self.assertTrue(sql.startswith('SELECT "agente_asignado" AS etiqueta, "casos_sla_incumplido" AS recuento\nFROM (\nSELECT'))
        self.assertTrue(sql.endswith(') AS resultado_e6'))
        self.assertNotIn(';', sql)
        self.assertIn(data['generated_sql'].strip().rstrip(';'), sql)

    def test_quoted_names_cannot_break_the_projection(self):
        self.assertIn('"a""b" AS etiqueta', ev.normalized_sql('SELECT 1', 'a"b', 'c'))


class E6EvaluacionCableadaTests(unittest.TestCase):
    def call(self, arm, mutate=None):
        recorded = response(arm)
        if mutate:
            mutate(next(step['result'] for step in recorded['steps'].values() if step['tool'] == 'sql_query'))
        seen = {}

        def base(result, out):
            seen['sql'] = next(step['result']['generated_sql'] for step in result['response']['steps'].values() if step['tool'] == 'sql_query')
            return {'sql_ejecutado': bool(seen['sql'])}, {}, {'generated_sql': seen['sql']}
        before = json.loads(json.dumps(recorded))
        with tempfile.TemporaryDirectory() as folder:
            checks, _, data = ev.evaluate_e3a_by_name(base, {'response': recorded, 'error': None}, Path(folder))
            files = {path.name: path.read_text(encoding='utf-8') for path in Path(folder).iterdir()}
        return checks, data, seen, files, recorded, before

    def test_saved_m2_reaches_the_tools_normalized(self):
        checks, data, seen, files, _, _ = self.call('m2')
        self.assertTrue(checks['columnas_identificadas_por_nombre'])
        self.assertTrue(seen['sql'].startswith('SELECT "agente_asignado" AS etiqueta'))
        self.assertEqual(data['generated_sql'], seen['sql'])
        self.assertIn('c.assigned_agent_id', files['sql_original.sql'])

    def test_the_recorded_result_is_not_mutated(self):
        _, _, _, _, recorded, before = self.call('m2')
        self.assertEqual(recorded, before)

    def test_saved_control_reaches_the_tools_normalized(self):
        checks, _, seen, _, _, _ = self.call('control')
        self.assertTrue(checks['columnas_identificadas_por_nombre'])
        self.assertTrue(seen['sql'].startswith('SELECT "nombre_agente" AS etiqueta'))

    def test_unidentifiable_columns_block_the_contrast_with_an_explicit_error(self):
        def mutate(data):
            data['rows'] = [{'x': 1, 'y': 2}]
        checks, _, seen, files, _, _ = self.call('m2', mutate)
        self.assertFalse(checks['columnas_identificadas_por_nombre'])
        self.assertFalse(checks['sql_ejecutado'])
        self.assertIsNone(seen['sql'])
        self.assertIn('Falta la columna', files['error_columnas.txt'])

    def test_no_rows_is_an_explicit_error(self):
        def mutate(data):
            data['rows'] = []
        checks, _, _, files, _, _ = self.call('m2', mutate)
        self.assertFalse(checks['columnas_identificadas_por_nombre'])
        self.assertIn('no tiene filas', files['error_columnas.txt'])


class E6CableadoBaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cab = load('cableado_e6_prueba', HERE / 'cableado.py')
        cls.rv = cls.cab.cargar('revalidacion_r8_cableada_prueba')
        cls.original = load('revalidacion_r8_sin_cablear', HERE.parent.parent / 'cierre_pre_mediciones' / 'revalidacion_r8' / 'revalidacion_r8.py')

    def test_harness_reads_rows_by_name(self):
        self.assertEqual(self.rv.by_label(data_of('m2')['rows']), REFERENCE)
        with self.assertRaises(self.cab.evaluador.E6ColumnError):
            self.rv.by_label([{'x': 2, 'y': 4}])

    def test_the_new_check_is_part_of_the_e6_and_e3b_criteria_only(self):
        for kind in ('e6', 'e3b'):
            self.assertEqual(self.rv.CRITERIA[kind], [*self.original.CRITERIA[kind], 'columnas_identificadas_por_nombre'])
        self.assertEqual({k: v for k, v in self.rv.CRITERIA.items() if k not in ('e6', 'e3b')},
                         {k: v for k, v in self.original.CRITERIA.items() if k not in ('e6', 'e3b')})

    def test_the_evaluator_is_part_of_the_frozen_files(self):
        names = [path.name for path in self.rv.harness_files()]
        self.assertIn('evaluador_e6.py', names)
        self.assertIn('evaluador_por_nombre.py', names)
        self.assertIn('cableado.py', names)
        self.assertEqual(names[:len(self.original.harness_files())], [path.name for path in self.original.harness_files()])

    def test_the_plan_changes_so_a_previous_freeze_is_invalid(self):
        self.assertNotEqual(json.dumps(self.rv.plan(), ensure_ascii=False, sort_keys=True), json.dumps(self.original.plan(), ensure_ascii=False, sort_keys=True))

    def test_evaluate_e6_uses_the_named_by_label(self):
        """evaluate_e6 del arnés llama al by_label de su módulo: con el cableado, la fila con assigned_agent_id pasa; sin él, no."""
        rows = data_of('m2')['rows']
        deps = {'evaluate_e3a': lambda result, out: ({'sql_ejecutado': True}, {}, {'generated_sql': 'SELECT 1'}),
                'e2_under_contract': lambda sql: {}, 'executor': lambda sql, zone: rows}
        reference = {'E6_reference_by_label': REFERENCE}
        result = {'response': {'answer': ''}, 'error': None}
        for module, expected in ((self.rv, True), (self.original, False)):
            with self.subTest(cableado=module is self.rv), tempfile.TemporaryDirectory() as folder:
                checks, _ = module.evaluate_e6(result, Path(folder), reference, deps)
                self.assertIs(checks['ejecutor_utc_igual_referencia'], expected)

    def test_dependencies_wrap_the_base_e3a(self):
        seen = {}

        def fake(result, out):
            seen['sql'] = next(step['result']['generated_sql'] for step in result['response']['steps'].values() if step['tool'] == 'sql_query')
            return {}, {}, {}
        previous = self.rv.e3.evaluate_e3a
        self.rv.e3.evaluate_e3a = fake
        try:
            with tempfile.TemporaryDirectory() as folder:
                checks, _, _ = self.rv.EVALUATION_DEPENDENCIES['evaluate_e3a']({'response': response('m2'), 'error': None}, Path(folder))
        finally:
            self.rv.e3.evaluate_e3a = previous
        self.assertTrue(checks['columnas_identificadas_por_nombre'])
        self.assertTrue(seen['sql'].startswith('SELECT "agente_asignado" AS etiqueta'))

    def test_loading_the_wiring_does_not_change_the_original_module(self):
        self.assertIsNot(self.original.by_label, self.cab.evaluador.by_label)
        self.assertNotIn('columnas_identificadas_por_nombre', self.original.CRITERIA['e6'])
        self.assertIsNot(self.original.e3.evaluate_e3b, self.rv.e3.evaluate_e3b)

    def test_e3b_of_the_harness_reads_by_name(self):
        reference = [['CLOSED', 2], ['IN_PROGRESS', 4], ['OPEN', 4]]
        rows = [{'status_id': 2, 'status': 'CLOSED', 'case_count': 5}, {'status_id': 4, 'status': 'IN_PROGRESS', 'case_count': 4},
                {'status_id': 4, 'status': 'OPEN', 'case_count': 4}]
        result = {'response': {'status': 'success', 'answer': '', 'steps': {'s': {'tool': 'sql_query', 'status': 'success', 'result': {'rows': rows}}}}, 'error': None}
        guard = type('G', (), {'records': []})()
        named, _ = self.rv.e3.evaluate_e3b(result, reference, guard)
        positional, _ = self.original.e3.evaluate_e3b(result, reference, guard)
        self.assertTrue(positional['resultado_igual_referencia'])  # la base toma status_id = 2 como recuento de CLOSED
        self.assertFalse(named['resultado_igual_referencia'])
        self.assertTrue(named['columnas_identificadas_por_nombre'])

    def test_e6_dependencies_check_the_association(self):
        def fake(result, out):
            return {'sql_ejecutado': True, 'respuesta_contiene_cada_fila': True}, {}, {}
        previous = self.rv.e3.evaluate_e3a
        self.rv.e3.evaluate_e3a = fake
        wrong = 'Luis Mendoza: 2 casos. Diego Salazar: 4 casos. José Castro: 6 casos.'
        try:
            with tempfile.TemporaryDirectory() as folder:
                good, _, _ = self.rv.EVALUATION_DEPENDENCIES['evaluate_e3a']({'response': response('m2', FIXTURE['brazos']['m2']['answer']), 'error': None}, Path(folder))
            with tempfile.TemporaryDirectory() as folder:
                bad, _, _ = self.rv.EVALUATION_DEPENDENCIES['evaluate_e3a']({'response': response('m2', wrong), 'error': None}, Path(folder))
        finally:
            self.rv.e3.evaluate_e3a = previous
        self.assertTrue(good['respuesta_contiene_cada_fila'])
        self.assertFalse(bad['respuesta_contiene_cada_fila'])


ROOT_R18 = HERE.parent.parent
nombre = load('evaluador_por_nombre_prueba', HERE / 'evaluador_por_nombre.py')
pairs_match = load('validar_e3b_r7_prueba', ROOT_R18 / 'integracion' / 'validacion_e3b' / 'validar_e3b_r7.py').state_total_pairs_match
E3B_REFERENCE = [['CLOSED', 2], ['IN_PROGRESS', 4], ['OPEN', 4]]


def reordered(rows, index):
    import itertools
    return [dict((key, row[key]) for key in list(itertools.permutations(row))[index]) for row in rows]


class E3bPorNombreTests(unittest.TestCase):
    def test_recorded_real_e3b_rows_are_read_by_name(self):
        internal = json.loads((ROOT_R18 / 'cierre_pre_mediciones' / 'revalidacion_r8' / 'salida' / 'F1_e3b' / 'E3b' / 'resultado_interno.json').read_text(encoding='utf-8'))
        rows = nombre.sql_rows(internal)
        self.assertEqual(list(rows[0]), ['status', 'total_casos'])
        self.assertEqual(nombre.e3b_rows_by_name(rows), E3B_REFERENCE)

    def test_recorded_column_names_of_e3b(self):
        for names, label in ((['status', 'case_count'], 'status'), (['status', 'total_casos'], 'status'), (['estado', 'recuento'], 'estado'),
                             (['status_id', 'status', 'total_casos'], 'status')):
            with self.subTest(names=names):
                self.assertEqual(nombre.resolve_e3b_columns(names)[0], label)

    def test_correct_result_is_accepted_whatever_the_column_order(self):
        base = [{'status_id': 7, 'status': s, 'total_casos': n} for s, n in E3B_REFERENCE]
        for index in range(6):
            rows = reordered(base, index)
            with self.subTest(order=list(rows[0])):
                self.assertEqual(nombre.e3b_rows_by_name(rows), E3B_REFERENCE)

    def test_wrong_count_equal_to_another_integer_of_the_row_is_rejected(self):
        rows = [{'status_id': 2, 'status': 'CLOSED', 'total_casos': 9}, {'status_id': 4, 'status': 'IN_PROGRESS', 'total_casos': 4},
                {'status_id': 4, 'status': 'OPEN', 'total_casos': 4}]
        self.assertNotEqual(nombre.e3b_rows_by_name(rows), E3B_REFERENCE)
        checks, _ = nombre.evaluate_e3b_by_name(lambda r, ref, g: ({'resultado_igual_referencia': True}, {'rows': rows}), {}, E3B_REFERENCE, None)
        self.assertFalse(checks['resultado_igual_referencia'])

    def test_unidentifiable_columns_fail_explicitly(self):
        for rows, message in (([{'status': 'OPEN', 'status_id': 4}], 'Falta la columna de recuento'), ([{'case_count': 4, 'status_id': 1}], 'Falta la columna de estado'),
                              ([{'status': 'OPEN', 'case_count': 4, 'total': 4}], 'recuento ambigua'), ([], 'no tiene filas'),
                              ([{'status': 'OPEN', 'case_count': '4'}], 'no es entero')):
            with self.subTest(rows=rows), self.assertRaisesRegex(nombre.ColumnError, message):
                nombre.e3b_rows_by_name(rows)
        checks, _ = nombre.evaluate_e3b_by_name(lambda r, ref, g: ({'resultado_igual_referencia': True}, {'rows': [{'x': 1}]}), {}, E3B_REFERENCE, None)
        self.assertEqual((checks['resultado_igual_referencia'], checks['columnas_identificadas_por_nombre']), (False, False))


class E6AsociacionRespuestaTests(unittest.TestCase):
    def associates(self, rows, answer):
        return nombre.answer_associates_rows({'answer': answer, 'steps': {'s': {'tool': 'sql_query', 'result': {'rows': rows}}}}, pairs_match)

    def test_saved_answers_of_both_arms_associate_each_agent_with_its_count(self):
        for arm in ('control', 'm2'):
            with self.subTest(arm=arm):
                self.assertTrue(self.associates(data_of(arm)['rows'], FIXTURE['brazos'][arm]['answer']))

    def test_recorded_real_answers_of_r9_associate(self):
        folder = ROOT_R18 / 'cierre_pre_mediciones' / 'revalidacion_r9' / 'salida' / 'F4_e6'
        for run in ('E6_r1', 'E6_r2', 'E6_r3'):
            with self.subTest(run=run):
                internal = json.loads((folder / run / 'resultado_interno.json').read_text(encoding='utf-8'))
                self.assertTrue(nombre.answer_associates_rows(internal, pairs_match))

    def test_correct_answer_is_accepted_whatever_the_column_order(self):
        answer = FIXTURE['brazos']['m2']['answer']
        for index in range(6):
            rows = reordered(data_of('m2')['rows'], index)
            with self.subTest(order=list(rows[0])):
                self.assertTrue(self.associates(rows, answer))
                self.assertEqual(ev.by_label(rows), REFERENCE)

    def test_wrong_count_equal_to_another_integer_of_the_row_is_rejected(self):
        rows = data_of('m2')['rows']
        for answer in ('- **Luis Mendoza: 2 casos.**\n- **Diego Salazar: 3 casos.**\n- **José Castro: 3 casos.**',
                       'Luis Mendoza (agente 2) tiene 4 casos, Diego Salazar 3 y José Castro 3.',
                       '| Luis Mendoza | 2 | 4 |\n| Diego Salazar | 4 | 3 |\n| José Castro | 6 | 3 |'):
            with self.subTest(answer=answer):
                self.assertFalse(self.associates(rows, answer))

    def test_swapped_or_missing_counts_are_rejected(self):
        rows = data_of('control')['rows']
        self.assertFalse(self.associates(rows, 'Luis Mendoza: 3 casos. Diego Salazar: 4 casos. José Castro: 3 casos.'))
        self.assertFalse(self.associates(rows, 'Luis Mendoza: 4 casos. Diego Salazar: 3 casos.'))
        self.assertFalse(self.associates(rows, 'Luis Mendoza, Diego Salazar y José Castro: 4, 3 y 3 casos.'))

    def test_any_format_with_the_right_pairs_is_accepted(self):
        rows = data_of('control')['rows']
        for answer in ('| Agente | Casos |\n|---|---|\n| Luis Mendoza | 4 |\n| Diego Salazar | 3 |\n| José Castro | 3 |',
                       'Luis Mendoza acumula cuatro casos; Diego Salazar tiene 3; José Castro suma 3.'):
            with self.subTest(answer=answer):
                self.assertTrue(self.associates(rows, answer))

    def test_a_comma_between_agent_and_count_is_not_accepted(self):
        """El emparejamiento heredado de E3b separa cláusulas por comas: es conservador y puede dar un falso fallo, nunca un falso aprobado."""
        self.assertFalse(self.associates(data_of('control')['rows'], 'Luis Mendoza, 4; Diego Salazar, 3; José Castro, 3.'))

    def test_unidentifiable_rows_never_associate(self):
        self.assertFalse(self.associates([{'x': 1, 'y': 2}], 'x 1'))
        self.assertFalse(self.associates([], 'Luis Mendoza: 4'))
        self.assertFalse(self.associates([{'agente': None, 'casos': 4}], 'None: 4'))

    def test_the_key_always_exists_after_the_evaluation(self):
        def base(result, out):
            return {'sql_ejecutado': False}, {}, {}
        with tempfile.TemporaryDirectory() as folder:
            checks, _, _ = nombre.evaluate_e3a_with_association(base, pairs_match, {'response': {'answer': 'x', 'steps': {}}, 'error': None}, Path(folder))
        self.assertIs(checks['respuesta_contiene_cada_fila'], False)
        self.assertIs(checks['columnas_identificadas_por_nombre'], False)


if __name__ == '__main__':
    unittest.main(verbosity=1)
