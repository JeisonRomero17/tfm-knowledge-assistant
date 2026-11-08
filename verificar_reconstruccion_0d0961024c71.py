"""E6, revisión 15: reconstrucción de la ejecución real 0d0961024c71 y
correcciones generales del recorrido SQL documental.

Tres clases de prueba, separadas:
- Registradas: las salidas REALES del revisor y los candidatos del registro
  (docs/revisiones/ETIQUETAS_SALIDA/revision_15/registro) por el recorrido de
  producción completo (SQLService.ask, barrera, P4a, única reparación).
- Deterministas: barrera, cobertura posicional, hechos de linaje y de tiempo,
  contradicciones y agrupamiento de defectos, sin revisor.
- Cadena con revisor simulado: el revisor devuelve una clasificación
  EXPLÍCITA y veraz de cada unidad documental (la implementación de cada
  elemento se localiza por la línea exacta del candidato) y el veredicto lo
  decide el backend. Una prueba muestra el límite: un revisor que afirma una
  condición falsa no lo detecta el backend.
La ejecución real del SQL (matriz, complementos, identidad) no está aquí: va en
revision_15/herramientas, en solo lectura.
"""
from verificar_citas_salida import *  # noqa: F401,F403

import contextlib
import copy
import importlib.util
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import backend.app.services.sql_semantic_validator_service as vm
import backend.app.services.sql_service as sm
from backend.app.models.sql_models import SQLGenerationResult
from backend.app.services.documentary_reference_service import (
    DocumentRef, MIN_OVERLAP, documentary_fragments, fragment_overlap,
)
from backend.app.services.sql_operation_facts_service import operation_facts
from verificar_condiciones_documentales import CLASSIFICATION as CLASSIFICATION_0001_0002
from backend.app.services.documentary_reference_service import overlapping_units
from soporte_citas_sql import validating, with_unit_classification  # revisión 16 (M16)
from backend.app.services.documentary_rule_check_service import CHECK_PROMPT as CHECK_PROMPT_R18  # revisión 18

R15 = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_15')
_spec = importlib.util.spec_from_file_location('reconstruccion_0d0961024c71',
                                               R15 / 'herramientas' / 'reconstruccion_0d0961024c71.py')
REPLAY = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(REPLAY)
BY, STEP_QUERY, CONTEXT = REPLAY.recorded()
SCHEMA_SNAPSHOT = json.loads((R15 / 'registro' / 'esquema_cobalto.json').read_text(encoding='utf-8'))
CAND_1 = BY['SQL CANDIDATE'][0]['json']['sql']
CAND_2 = BY['SQL CANDIDATE'][1]['json']['sql']
RAW_REVIEW_1, RAW_REVIEW_2 = (REPLAY.raw_review(item['json']) for item in BY['SQL OPERATION REVIEW'])
LOG_FRAGMENTS = documentary_fragments([], CONTEXT)
LF0, LF1, LF2 = LOG_FRAGMENTS[:3]
VARIANT = {name: (R15 / 'variantes' / f'{name}.sql').read_text(encoding='utf-8').rstrip('\n')
           for name in ('correcta', 'sin_utc', 'sin_cierre_futuro', 'resolved_contado', 'umbral_mayor_igual',
                        'agrupa_por_etiqueta', 'orden_por_alias')}


@contextlib.contextmanager
def offline_schema():
    with patch.object(vm, 'get_domain_schema', return_value=SCHEMA_SNAPSHOT), \
            patch.object(vm, 'build_sql_context', return_value='Texto'):
        yield


def replay(**kwargs):
    with offline_schema():
        return REPLAY.replay(**kwargs)


def lines_of(log, tag):
    return [line.split('] ', 1)[1] for line in log.splitlines() if line.startswith(f'[{tag}] ')]


def ref(fragment, start, end):
    return {"fragment_id": fragment['fragment_id'], "fragment_hash": fragment['fragment_hash'],
            "sentence_from": start, "sentence_to": end}


def line_ref(sql, line):
    return {"candidate_id": vm.sql_candidate(sql)['sql_candidate_id'], "line_from": line, "line_to": line,
            "code": sql.split('\n')[line - 1].strip()}


def by_review(raw):
    """Única comprobación documental de una revisión grabada (contrato anterior)."""
    return raw['documentary_applicability_checks'][0]


class R15RecordedRunTests(unittest.TestCase):
    """Salidas reales registradas por el recorrido de producción."""

    def test_recorded_run_is_still_rejected_with_the_same_calls(self):
        run = replay()
        self.assertIsInstance(run['result'], ValueError)
        # P4a: dos revisiones documentales; la de criterios no se consume. Una sola reparación.
        self.assertEqual(run['formats'], ['SQLOperationReview'] * 2)
        self.assertEqual(run['repair'].call_count, 1)
        run['database'].assert_not_called()

    def test_first_repair_request_names_every_label_defect(self):
        # Antes solo se nombraba la forma del residuo: el ORDER BY por el alias quedó sin corregir.
        sent = replay()['repair'].call_args.kwargs['database_error']
        first = sent.split('[2]', 1)[0]
        self.assertIn('residuo no es la columna evaluada', first)
        self.assertIn('Además, etiqueta de valor nulo cuyo resultado se reutiliza (su alias agent_name aparece '
                      'sin cualificar fuera del elemento)', first)
        self.assertIn('[2] `CASE WHEN a . agent_id IS NULL', sent)
        self.assertIn('fuera de un elemento completo de la proyección principal', sent.split('[2]', 1)[1])

    def test_first_review_defects_are_reported_as_review_defects(self):
        run = replay()
        sent = run['repair'].call_args.kwargs['database_error']
        review = sent.split('Revisión no concluyente', 1)[1]
        # Revisión 16: las dos referencias 16-22 (el code acaba en la línea 23 y aparece una
        # sola vez) se normalizan; ya no son defectos de la revisión.
        self.assertNotIn('sin evidencia verificable para sla_rule/inconsistent_data', review)
        self.assertNotIn('sin implementación verificable para sla_rule/inconsistent_data', review)
        normalized = [json.loads(line.split('] ', 1)[1]) for line in run['log'].splitlines()
                      if line.startswith('[SQL REFERENCE NORMALIZED]')]
        self.assertTrue(any(n['declared_lines'] == [16, 22] and n['resolved_lines'] == [16, 23]
                            for n in normalized))
        # Revisión 17: la salida grabada (contrato anterior) se migra con M17, que conserva
        # sus errores: las 18 unidades SLA que el revisor no clasificó quedan undetermined y
        # siguen bloqueando como defecto de la revisión.
        self.assertIn('Condición documental indeterminada para sla_rule', review)
        self.assertIn('omitida en la salida original', review)
        # Revisión 18: las 18 unidades omitidas son reglas indeterminadas (defectos de la revisión).
        first = json.loads(lines_of(run['log'], 'SQL DOCUMENTARY RULE CHECK')[0])
        self.assertGreaterEqual(first['review_errors'], 18)

    def test_recorded_reference_is_off_by_one_line(self):
        # La condición cita 16-22, pero su code termina con el paréntesis de la línea 23.
        condition = next(c for c in RAW_REVIEW_1['documentary_applicability_checks'][0]['conditions']
                         if c['aspect'] == 'inconsistent_data')
        item = condition['sql_lines'][0]
        self.assertIsNotNone(vm.resolve_sql_refs([vm.SQLLineRef(**item)], CAND_1, normalize=False)[1])
        self.assertIsNone(vm.resolve_sql_refs([vm.SQLLineRef(**{**item, 'line_to': 23})], CAND_1)[1])
        # Revisión 16: el code aparece una sola vez en el candidato -> se normaliza a 16-23.
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            fragments, error = vm.resolve_sql_refs([vm.SQLLineRef(**item)], CAND_1)
        self.assertIsNone(error)
        self.assertTrue(fragments[0].endswith('c.closed_at <= CURRENT_TIMESTAMP\n      )'))
        logged = json.loads(log.getvalue().split('[SQL REFERENCE NORMALIZED] ', 1)[1])
        self.assertEqual((logged['declared_lines'], logged['resolved_lines']), ([16, 22], [16, 23]))

    def test_second_review_contradictions_are_detected_and_logged(self):
        run = replay()
        logged = [json.loads(item) for item in lines_of(run['log'], 'SQL DOCUMENTARY RULE CHECK')]
        self.assertEqual(len(logged), 2)
        # Revisión 17: la segunda revisión grabada rechazaba default_behavior, missing_data e
        # inconsistent_data (falsos rechazos del SQL) y declaraba valid=false. M17 conserva esos
        # errores: los aspectos rechazados pasan a unidades not_implemented con su motivo y
        # valid=false a un issue; nada se convierte en aceptación.
        self.assertGreater(logged[1]['sql_errors'], 0)  # revisión 18
        final = str(run['result'])
        recorded = by_review(RAW_REVIEW_2)
        for check in recorded['formula_checks']:
            if check['assessment'] == 'rejected':
                self.assertIn(' '.join(check['reason'].split())[:40], final)
        sql_side = final.split('Revisión no concluyente', 1)[0]
        for claim in ('[operation]', '[schema]', '[other] Aplicabilidad documental rechazada',
                      'Condición documental no implementada para sla_rule'):
            self.assertIn(claim, sql_side)

    def test_recorded_reviewer_outputs_are_unchanged(self):
        # Las salidas crudas reconstruidas reproducían exactamente los errores
        # registrados con el código anterior (registro/reconstruccion_antes.json).
        before = json.loads((R15 / 'registro' / 'reconstruccion_antes.json').read_text(encoding='utf-8'))
        self.assertEqual(before['review_errors_equal'], [True, True])
        self.assertTrue(before['repair_request_equal'] and before['repair_failed_equal'])
        self.assertEqual(RAW_REVIEW_1['errors'], [])
        self.assertEqual(RAW_REVIEW_2['errors'], [])


class R15BarrierTests(unittest.TestCase):
    """Etiqueta de ausencia y reutilización del alias."""

    def barrier(self, sql):
        try:
            vm.assert_documentary_case_residuals(sql)
        except ValueError as exc:
            return str(exc)
        return None

    def test_accepted_and_blocked_label_forms(self):
        self.assertIsNone(self.barrier(VARIANT['correcta']))
        # Alias igual a un nombre de columna sin reutilización: no se reutiliza.
        same_name = VARIANT['correcta'].replace('END AS agente,', 'END AS agent_name,')
        self.assertIsNone(self.barrier(same_name))
        blocked = {
            'candidato_1': (CAND_1, 'residuo no es la columna evaluada'),
            'candidato_2': (CAND_2, 'su alias agent_name aparece sin cualificar'),
            'orden_por_alias': (VARIANT['orden_por_alias'], 'su alias agente aparece sin cualificar'),
            'agrupa_por_etiqueta': (VARIANT['agrupa_por_etiqueta'], 'fuera de un elemento completo'),
            'posicion': (VARIANT['correcta'].replace('ORDER BY\n  a.agent_name;', 'ORDER BY\n  1;'),
                         'posición numérica en ORDER BY'),
        }
        for name, (sql, reason) in blocked.items():
            with self.subTest(name):
                error = self.barrier(sql)
                self.assertIsNotNone(error)
                self.assertIn(reason, error)

    def test_every_reason_of_one_label_is_reported(self):
        error = self.barrier(CAND_1)
        first = error.split('[2]', 1)[0]
        self.assertIn('residuo no es la columna evaluada', first)
        self.assertIn('su alias agent_name aparece sin cualificar', first)
        self.assertEqual(first.count('Conserva la etiqueta como elemento del SELECT'), 1)
        # Un único motivo sigue dando un único motivo.
        single = self.barrier(CAND_2)
        self.assertNotIn('Además', single)

    def test_generation_guidance_does_not_ask_to_group_by_the_label(self):
        from backend.app.services.text_to_sql_service import SYSTEM_PROMPT
        self.assertNotIn('y la expresión del nombre', SYSTEM_PROMPT)
        self.assertIn('nunca la expresión\nde la etiqueta', SYSTEM_PROMPT)


def fragment(text, page_id='P', fragment_id='f'):
    return documentary_fragments([], json.dumps([{'result': [{'chunk_id': fragment_id, 'page_id': page_id,
                                                               'text': text}]}]))[0]


class R15PositionalCoverageTests(unittest.TestCase):
    """La cobertura identifica posiciones, no textos iguales."""

    def uncovered(self, refs, fragments, scope=None):
        scope = scope or {f['fragment_hash'] for f in fragments}
        return [(f_id[-4:], number) for f_id, number, _ in
                uncovered_units(scope, [DocumentRef(**item) for item in refs], fragments)]

    @unittest.skip("ARCHIVADA (revisión 18): cobertura posicional entre fragmentos retirada; filas de tabla con su contexto; sustituta: ReglasStructureTests")
    def test_repeated_table_labels_are_not_covered_by_equal_text(self):
        # «Prioridad:» y «SLA objetivo:» se repiten en 0000; citar 3-11 no cubre 12, 14, 16 ni 18.
        missing = self.uncovered([ref(LF0, 3, 11)], [LF0])
        self.assertEqual(missing, [('0000', n) for n in (1, 2) + tuple(range(12, 21))])

    @unittest.skip("ARCHIVADA (revisión 18): cobertura posicional entre fragmentos retirada; sustituta: ReglasStructureTests")
    def test_overlap_is_positional_and_directional(self):
        self.assertEqual(fragment_overlap(LF1, LF2), 444)
        self.assertEqual(fragment_overlap(LF2, LF1), 0)
        both = [LF1, LF2]
        scope = {LF2['fragment_hash']}
        # La unidad cortada 0002:1 queda cubierta por la completa 0001:26.
        self.assertNotIn(('0002', 1), self.uncovered([ref(LF1, 26, 26)], both, scope))
        # La unidad cortada 0001:32 («No sustituye a») no cubre la completa 0002:7.
        self.assertIn(('0002', 7), self.uncovered([ref(LF1, 32, 32)], both, scope))
        # La completa 0002:7 sí cubre la cortada 0001:32.
        self.assertNotIn(('0001', 32), self.uncovered([ref(LF2, 7, 7)], both, {LF1['fragment_hash']}))

    @unittest.skip("ARCHIVADA (revisión 18): cobertura posicional entre fragmentos (uncovered_units) retirada; la estructura de página no tiene copias; sustituta: ReglasStructureTests")
    def test_no_overlap_across_pages_or_below_the_minimum(self):
        text = 'Primera frase con contenido suficiente para el solape. Segunda frase compartida exactamente igual.'
        tail = text.split('. ', 1)[1]
        a, b = fragment(text, 'P1', 'a'), fragment(tail + ' Tercera frase.', 'P2', 'b')
        self.assertGreaterEqual(len(tail), MIN_OVERLAP)
        self.assertEqual(fragment_overlap(a, b), 0)  # páginas distintas
        same_page = fragment(tail + ' Tercera frase.', 'P1', 'b')
        self.assertEqual(fragment_overlap(a, same_page), len(tail))
        short_a, short_b = fragment('Frase larga de inicio. Corta.', 'P1', 'a'), fragment('Corta. Otra.', 'P1', 'b')
        self.assertEqual(fragment_overlap(short_a, short_b), 0)
        # Mismo texto en otra posición de la misma página, sin solape: no cubre.
        self.assertIn(('b'[-4:], 1), self.uncovered([ref(a, 2, 2)], [a, fragment('Tercera. ' + tail, 'P1', 'b')],
                                                    {fragment('Tercera. ' + tail, 'P1', 'b')['fragment_hash']}))


class R15FactsTests(unittest.TestCase):
    """Linaje por CTE encadenados y semántica temporal (hechos informativos)."""

    def test_identity_lineage_through_chained_ctes(self):
        identity = operation_facts(CAND_2, SCHEMA_SNAPSHOT)['grouping_identity']
        self.assertEqual(identity['status'], 'verified')
        key = identity['group_by'][0]
        self.assertEqual((key['base_column'], key['entity'], key['via']),
                         ('support.cases.assigned_agent_id', 'support.agents', 'breached_cases.assigned_agent_id'))
        self.assertEqual(identity['joins'][0]['cardinality'], 'to_one')
        self.assertIsNotNone(vm._identity_proof(operation_facts(CAND_2, SCHEMA_SNAPSHOT), 'support.agents'))

    def test_lineage_is_not_invented(self):
        transformed = CAND_2.replace('    case_id,\n    assigned_agent_id\n  FROM sla_cases',
                                     '    case_id,\n    assigned_agent_id + 0 AS assigned_agent_id\n  FROM sla_cases')
        joined = CAND_2.replace('  FROM sla_cases\n', '  FROM sla_cases s JOIN support.customers x ON x.customer_id = '
                                                        's.case_id\n')
        for name, sql in (('transformada', transformed), ('cte_con_join', joined)):
            with self.subTest(name):
                self.assertNotEqual(sql, CAND_2)
                identity = operation_facts(sql, SCHEMA_SNAPSHOT)['grouping_identity']
                self.assertNotEqual(identity.get('status'), 'verified')

    def test_reference_instant_semantics(self):
        temporal = operation_facts(CAND_1, SCHEMA_SNAPSHOT)['temporal_context']
        # Migrada (preparación de la 2.ª E3): los hechos añaden `conversions` (conversión del instante actual y tipo
        # resultante). Se conserva la comparación exacta de los campos anteriores y se fija el nuevo.
        self.assertEqual([{k: v for k, v in f.items() if k != 'conversions'} for f in temporal['current_time_functions']], [{
            'function': 'CURRENT_TIMESTAMP', 'semantics': 'transaction_start', 'type': 'timestamp with time zone',
            'occurrences': 4}])
        self.assertEqual(temporal['current_time_functions'][0]['conversions'], [
            {'form': None, 'zone': None, 'result_type': 'timestamp with time zone', 'occurrences': 4}])
        # Cierre previo a mediciones: el ejecutor fija la sesión en UTC; el hecho debe decirlo.
        self.assertTrue(temporal['executor']['session_time_zone_fixed_by_executor'])
        cases = {
            "SELECT now() FROM support.cases c": ('now()', 'transaction_start'),
            "SELECT clock_timestamp() FROM support.cases c": ('clock_timestamp()', 'wall_clock_changes_during_execution'),
            "SELECT statement_timestamp() FROM support.cases c": ('statement_timestamp()', 'statement_start'),
            "SELECT CURRENT_DATE FROM support.cases c": ('CURRENT_DATE', 'transaction_start_date_in_session_time_zone'),
            "SELECT LOCALTIMESTAMP FROM support.cases c": ('LOCALTIMESTAMP', 'transaction_start_in_session_time_zone'),
        }
        for sql, (function, semantics) in cases.items():
            with self.subTest(sql):
                found = operation_facts(sql, SCHEMA_SNAPSHOT)['temporal_context']['current_time_functions']
                self.assertEqual([(f['function'], f['semantics']) for f in found], [(function, semantics)])
        rounded = operation_facts("SELECT CURRENT_TIMESTAMP(0) FROM support.cases c",
                                  SCHEMA_SNAPSHOT)['temporal_context']['current_time_functions']
        self.assertEqual(rounded[0]['precision'], 0)
        # Una columna o un literal con ese nombre no es la función.
        self.assertEqual(operation_facts("SELECT c.now, 'now()' FROM support.cases c", SCHEMA_SNAPSHOT)
                         ['temporal_context']['current_time_functions'], [])

    def test_naive_timestamp_references(self):
        def refs(sql):
            return {(item['reference'], item['followed_by_at_time_zone']) for item in
                    operation_facts(sql, SCHEMA_SNAPSHOT)['temporal_context']['naive_timestamp_references']}
        self.assertEqual(refs(CAND_1), {('c . created_at', False), ('c . closed_at', False)})
        self.assertEqual(refs(VARIANT['correcta']), {('c . created_at', True), ('c . closed_at', True),
                                                    ('c . created_at', False), ('c . closed_at', False)})
        # Las dos sin conversión de 'correcta' son proyecciones del CTE que nadie compara.
        self.assertEqual(refs("SELECT x AS created_at, 'c.closed_at' FROM support.cases c"), set())

    def test_facts_reach_the_reviewer(self):
        captured = {}

        def parse(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output_parsed=None)
        reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=parse)))
        scope = json.loads(STEP_QUERY.rsplit('\n', 1)[1])
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            vm.validate_sql_operation(reviewer, STEP_QUERY, scope, SCHEMA_SNAPSHOT, CAND_2, [], 'cobalto',
                                      dependency_context=CONTEXT, barrier_checked=True)
        developer = next(item['content'] for item in captured['input'] if item['role'] == 'developer')
        contract = json.loads(developer[developer.index('{"domain_entity_binding"'):])
        self.assertEqual(contract['verified_facts']['temporal_context']['current_time_functions'][0]['semantics'],
                         'transaction_start')
        # Revisión 17: pauta del contrato por unidad.
        for text in ('line_from es la línea del primer lexema de code y line_to la de su último lexema',
                     'verified_facts.temporal_context',
                     'no exijas un valor residual'):
            self.assertIn(text, CHECK_PROMPT_R18)  # revisión 18: en la comprobación por regla


# Clasificación EXPLÍCITA de las 20 unidades de 0000; 0001 y 0002 usan la de la
# revisión 13 (verificar_condiciones_documentales). 'NA': rama no seleccionada.
CLASSIFICATION_0000 = [
    (0, 1, 2, None, None), (0, 3, 3, 'branches', 'priority_high'), (0, 4, 7, 'branches', 'NA'),
    (0, 8, 11, 'branches', 'target_high'), (0, 12, 20, 'branches', 'NA'),
]
FULL_CLASSIFICATION = ([(LOG_FRAGMENTS[f], s, e, a, el) for f, s, e, a, el in CLASSIFICATION_0000]
                       + [(LF1 if item[0]['fragment_hash'] == LF1['fragment_hash'] else LF2, *item[1:])
                          for item in CLASSIFICATION_0001_0002]
                       # Revisión 16: el esquema exige clasificar TODOS los fragmentos recibidos.
                       # Páginas ajenas, leídas una a una: solo 98518:12 («El SLA objetivo se
                       # determina según la prioridad del caso.») condiciona el cálculo; 98518:8
                       # es una regla de integridad de datos; 524322 describe el proyecto.
                       + [(LOG_FRAGMENTS[3], 1, 11, None, None), (LOG_FRAGMENTS[3], 12, 12, 'branches', 'priority_high'),
                          (LOG_FRAGMENTS[3], 13, 32, None, None), (LOG_FRAGMENTS[4], 1, 12, None, None),
                          (LOG_FRAGMENTS[5], 1, 2, None, None)])
# Línea que implementa cada elemento: línea exacta (sin sangría) del candidato,
# en cualquiera de sus formas; si no aparece, el elemento no está implementado.
OPEN = "WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - "
CLOSED_BRANCH = "WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM ("
ELEMENT_LINES = {
    'priority_high': ["WHERE c.priority = 'HIGH'"], 'target_high': ["WHERE elapsed_hours > 8"],
    'threshold': ["WHERE elapsed_hours > 8"],
    'open_elapsed': [OPEN + "(c.created_at AT TIME ZONE 'UTC'))) / 3600.0", OPEN + "c.created_at)) / 3600.0"],
    'reference_instant': [OPEN + "(c.created_at AT TIME ZONE 'UTC'))) / 3600.0", OPEN + "c.created_at)) / 3600.0"],
    'utc': [OPEN + "(c.created_at AT TIME ZONE 'UTC'))) / 3600.0"],
    'closed_elapsed': [CLOSED_BRANCH + "(c.closed_at AT TIME ZONE 'UTC') - (c.created_at AT TIME ZONE 'UTC'))) "
                       "/ 3600.0", CLOSED_BRANCH + "c.closed_at - c.created_at)) / 3600.0"],
    'residual': ["c.status = 'CLOSED'"],
    'open_not_future': ["(c.status IN ('OPEN', 'IN_PROGRESS') AND (c.created_at AT TIME ZONE 'UTC') <= "
                        "CURRENT_TIMESTAMP)", "(c.status IN ('OPEN', 'IN_PROGRESS') AND c.created_at <= "
                        "CURRENT_TIMESTAMP)"],
    'open_needs_date': ["(c.status IN ('OPEN', 'IN_PROGRESS') AND (c.created_at AT TIME ZONE 'UTC') <= "
                        "CURRENT_TIMESTAMP)", "(c.status IN ('OPEN', 'IN_PROGRESS') AND c.created_at <= "
                        "CURRENT_TIMESTAMP)"],
    'closed_order': ["AND (c.created_at AT TIME ZONE 'UTC') <= (c.closed_at AT TIME ZONE 'UTC')",
                     "AND c.created_at <= c.closed_at"],
    'closed_not_future': ["AND (c.closed_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP",
                          "AND c.closed_at <= CURRENT_TIMESTAMP"],
    'created_not_future': ["AND (c.created_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP",
                           "AND c.created_at <= CURRENT_TIMESTAMP"],
    'closed_needs_date': ["AND (c.closed_at AT TIME ZONE 'UTC') IS NOT NULL", "AND c.closed_at IS NOT NULL"],
}


def element_line(sql, element):
    stripped = [line.strip() for line in sql.split('\n')]
    return next((stripped.index(form) + 1 for form in ELEMENT_LINES[element] if form in stripped), None)


def truthful_review(sql, false_claims=()):
    """Revisor de referencia (simulado) en el contrato por unidad (revisión 17):
    decide EXPLÍCITAMENTE cada unidad según FULL_CLASSIFICATION; un elemento está
    implementado si su línea exacta está en el candidato. false_claims marca
    implementados elementos ausentes, citando la línea del cálculo abierto. Las
    unidades repetidas por solape toman la decisión de su original. Prueba cómo
    responde el backend a un veredicto dado; no demuestra que el revisor real
    decida así."""
    evidence, decided = {}, {}
    for frag, start, end, aspect, element in FULL_CLASSIFICATION:
        if aspect is None:
            decision = {'status': 'non_condition', 'evidence_ids': [], 'reason': ''}
        elif element == 'NA':
            decision = {'status': 'not_applicable', 'evidence_ids': [],
                        'reason': 'Rama de otra prioridad: la selección es HIGH.'}
        else:
            line = element_line(sql, element) or (element_line(sql, 'open_elapsed')
                                                  if element in false_claims else None)
            if line:
                evidence.setdefault(line, f'e{len(evidence) + 1}')
                decision = {'status': 'implemented', 'evidence_ids': [evidence[line]],
                            'reason': 'clasificación explícita'}
            else:
                # Revisión 17 (opción 2): la negación cita el código examinado, el cálculo
                # del tiempo abierto (o la primera línea si falta), donde tendría que aplicarse.
                examined = element_line(sql, 'open_elapsed') or 1
                evidence.setdefault(examined, f'e{len(evidence) + 1}')
                decision = {'status': 'not_implemented', 'evidence_ids': [evidence[examined]],
                            'reason': 'clasificación explícita: el SQL examinado no la aplica'}
        for number in range(start, end + 1):
            decided[(frag['fragment_hash'], number)] = dict(decision)
    for first, first_number, second, second_number in overlapping_units(LOG_FRAGMENTS):
        key = (second['fragment_hash'], second_number)
        decided.setdefault(key, dict(decided[(first['fragment_hash'], first_number)]))
    units = {}
    for position, fragment in enumerate(LOG_FRAGMENTS, start=1):
        units[f'fragment_{position}'] = {
            f'u{number}': decided[(fragment['fragment_hash'], number)]  # KeyError: unidad sin decisión explícita
            for number in range(1, len(fragment['units']) + 1)}
    stripped = [line.strip() for line in sql.split('\n')]
    return {"valid": True, "errors": [], "issues": [], "grouping_kind": "entity",
            "entity_grouping_checks": [{
                "entity": "support.agents", "identity_columns": ["support.cases.assigned_agent_id"],
                # Primera línea del GROUP BY (en las variantes con clave, bc.assigned_agent_id).
                "identity_sql_lines": [line_ref(sql, stripped.index('GROUP BY') + 2)],
                "preserved": True, "reason": "clave de asignación en GROUP BY"}],
            "documentary_rule_checks": [{
                "key": "sla_rule", "mode": "selection",
                "applicability_columns": ["support.cases.priority"], "selection_criterion_keys": ["priority"],
                "evidence": [{"evidence_id": evidence_id, "sql_lines": [line_ref(sql, line)]}
                             for line, evidence_id in evidence.items()],
                "units": units, "summary": "clasificación explícita"}]}


def criteria_review(sql):
    stripped = [line.strip() for line in sql.split('\n')]
    return {"checks": [
        {"key": "population", "covered": True, "reason": "tabla de casos",
         "sql_lines": [line_ref(sql, stripped.index('FROM support.cases c') + 1)]},
        {"key": "priority", "covered": True, "reason": "HIGH",
         "sql_lines": [line_ref(sql, element_line(sql, 'priority_high'))]},
        {"key": "sla_rule", "covered": True, "reason": "umbral",
         "sql_lines": [line_ref(sql, element_line(sql, 'threshold') or element_line(sql, 'priority_high'))]}]}


def chain(repaired_sql, false_claims=(), first_sql=None):
    """SQLService.ask real: primer candidato registrado con su revisión REAL
    registrada; la reparación devuelve repaired_sql y la revisa el revisor de
    clasificación explícita. El ejecutor se sustituye (sin red)."""
    first_sql = first_sql or CAND_1
    by_candidate = {vm.sql_candidate(CAND_1)['sql_candidate_id']: RAW_REVIEW_1}

    def parse(**kwargs):
        sql = json.loads(kwargs['input'][-1]['content'])['sql']
        if kwargs['text_format'] is vm.SQLCriteriaReview:
            return SimpleNamespace(output_parsed=validating(vm.SQLCriteriaReview, kwargs).model_validate(criteria_review(sql)))
        reply = (by_candidate.get(vm.sql_candidate(sql)['sql_candidate_id'])
                 or truthful_review(sql, false_claims))
        return SimpleNamespace(output_parsed=validating(kwargs['text_format'], kwargs).model_validate(copy.deepcopy(reply)))
    client = SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse)))
    service = sm.SQLService.__new__(sm.SQLService)
    service.text_to_sql = SimpleNamespace(model='mock', client=client,
                                          generate=Mock(return_value=REPLAY.generation(first_sql, BY)),
                                          repair=Mock(return_value=REPLAY.generation(repaired_sql, BY)))
    log = io.StringIO()
    with offline_schema(), patch.object(sm, 'execute_read_only_sql', side_effect=lambda sql, domain: {
            'columns': ['agente', 'breached_case_count'], 'rows': [], 'row_count': 0, 'returned_row_count': 0,
            'total_row_count': 0, 'truncated': False, 'tables_used': []}) as database, \
            contextlib.redirect_stdout(log):
        try:
            result = service.ask(STEP_QUERY, 'cobalto', dependency_context=CONTEXT)
        except ValueError as exc:
            result = exc
    return result, database, service, log.getvalue()


class R15ChainTests(unittest.TestCase):
    """Cadena completa con revisión registrada del primer candidato y revisor de
    clasificación explícita para la reparación: correctas aceptadas, incorrectas bloqueadas."""

    def test_correct_repair_is_accepted_and_executed_once(self):
        result, database, service, log = chain(VARIANT['correcta'])
        self.assertNotIsInstance(result, Exception, result)
        database.assert_called_once()
        self.assertEqual(database.call_args.kwargs['sql'], VARIANT['correcta'])
        sent = service.text_to_sql.repair.call_args.kwargs['database_error']
        self.assertIn('su alias agent_name aparece sin cualificar', sent)
        # Revisión 18: una comprobación por regla de las páginas de los fragmentos recibidos, sin defectos.
        checks = [json.loads(item) for item in lines_of(log, 'SQL DOCUMENTARY RULE CHECK')]
        self.assertEqual(set(checks[-1]['pages']), {str(f['page_id']) for f in LOG_FRAGMENTS})
        self.assertEqual((checks[-1]['sql_errors'], checks[-1]['review_errors']), (0, 0))

    def test_incorrect_repairs_are_blocked_by_their_unmet_condition(self):
        expected = {
            # Revisión 17: mensajes por unidad (sin aspecto), con el texto exacto incumplido.
            'sin_utc': 'Condición documental no implementada para sla_rule: «La fecha de creación y la '
                       'fecha de cierre registradas se interpretan en UTC.»',
            'sin_cierre_futuro': 'Condición documental no implementada para sla_rule: «en un caso '
                                 'cerrado, la fecha de cierre es posterior al instante de referencia;»',
            'resolved_contado': 'Condición documental no implementada para sla_rule: «Los casos RESOLVED',
            # Revisión 18 (M18): cada unidad de la fila es una regla; se exige la del valor del objetivo.
            'umbral_mayor_igual': 'Condición documental no implementada para sla_rule: «8 horas»',
        }
        for name, message in expected.items():
            with self.subTest(name):
                result, database, service, _ = chain(VARIANT[name])
                self.assertIsInstance(result, ValueError)
                self.assertIn(message, str(result))
                database.assert_not_called()
                service.text_to_sql.repair.assert_called_once()

    def test_label_defects_in_the_repair_are_blocked_by_the_barrier(self):
        for name in ('orden_por_alias', 'agrupa_por_etiqueta'):
            with self.subTest(name):
                result, database, _, _ = chain(VARIANT[name])
                self.assertIsInstance(result, ValueError)
                self.assertIn('Estructura: Cobertura estructural no acreditada', str(result))
                database.assert_not_called()

    def test_limit_a_false_utc_claim_is_not_detected(self):
        # LÍMITE: si el revisor afirma implementada la regla UTC citando código
        # existente, el backend solo comprueba procedencia: sin_utc se ejecuta.
        # temporal_context le da el hecho contrario, pero la decisión es suya.
        result, database, _, _ = chain(VARIANT['sin_utc'], false_claims=('utc',))
        self.assertNotIsInstance(result, Exception, result)
        database.assert_called_once()
        facts = operation_facts(VARIANT['sin_utc'], SCHEMA_SNAPSHOT)['temporal_context']
        self.assertFalse(any(item['followed_by_at_time_zone'] for item in facts['naive_timestamp_references']))


class R15RejectionGroupingTests(unittest.TestCase):
    """Contradicciones del revisor y agrupamiento de defectos (mismos motivos, mismo bloqueo)."""

    def review_error(self, reply, sql=None):
        sql = sql or VARIANT['correcta']
        reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(
            side_effect=lambda **kw: SimpleNamespace(output_parsed=validating(kw['text_format'], kw).model_validate(reply))))))
        scope = json.loads(STEP_QUERY.rsplit('\n', 1)[1])
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                vm.validate_sql_operation(reviewer, STEP_QUERY, scope, SCHEMA_SNAPSHOT, sql, [], 'cobalto',
                                          dependency_context=CONTEXT)
            except ValueError as exc:
                return str(exc)
        return None

    def test_complete_truthful_review_of_the_correct_sql_is_accepted(self):
        self.assertIsNone(self.review_error(truthful_review(VARIANT['correcta'])))

    def test_rejection_without_unmet_condition_is_a_contradiction(self):
        # Revisión 17: sin veredictos por aspecto no hay contradicciones aspecto/condición.
        # Su equivalente: una unidad sin decisión concluyente (undetermined) es un defecto
        # de la revisión, no del SQL, y sigue bloqueando.
        reply = truthful_review(VARIANT['correcta'])
        reply['documentary_rule_checks'][0]['units']['fragment_2']['u20'] = {
            'status': 'undetermined', 'evidence_ids': [], 'reason': 'No demuestra la exclusión.'}
        error = self.review_error(reply)
        self.assertTrue(error.startswith('Operación SQL rechazada: Revisión no concluyente'))
        self.assertIn('Condición documental indeterminada para sla_rule: «Si falta una fecha necesaria', error)

    def test_rejection_with_an_unmet_condition_is_attributed_to_the_sql(self):
        reply = truthful_review(VARIANT['correcta'])
        reply['documentary_rule_checks'][0]['units']['fragment_1']['u3'] = {
            'status': 'not_implemented', 'evidence_ids': ['e1'], 'reason': 'Falta la rama.'}  # código examinado
        error = self.review_error(reply)
        sql_side, review_side = error.split('Revisión no concluyente', 1) if 'Revisión no concluyente' in error \
            else (error, '')
        self.assertIn('Condición documental no implementada para sla_rule: «El SLA depende de la prioridad '
                      'asignada al caso.» (motivo del revisor: Falta la rama.)', sql_side)
        self.assertNotIn('no implementada', review_side)

    @unittest.skip("ARCHIVADA (revisión 18): registro [SQL DOCUMENTARY CONDITIONS] retirado; sustituta: ReglasValidatorIntegrationTests")
    def test_invalid_applicability_still_checks_and_logs_conditions(self):
        # Revisión 17: la aplicabilidad la fija la revisión de predicados; un rechazo del
        # revisor de operación se expresa como issue. Bloquea y las unidades se revisan igual.
        reply = truthful_review(VARIANT['correcta'])
        reply['issues'] = [{'aspect': 'selection', 'entity': None, 'reason': 'Aplicabilidad no acreditada.',
                            'ordering_claim': None, 'request_quote': None}]
        reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(
            side_effect=lambda **kw: SimpleNamespace(output_parsed=validating(kw['text_format'], kw).model_validate(reply))))))
        scope = json.loads(STEP_QUERY.rsplit('\n', 1)[1])
        log = io.StringIO()
        with contextlib.redirect_stdout(log), self.assertRaises(ValueError) as raised:
            vm.validate_sql_operation(reviewer, STEP_QUERY, scope, SCHEMA_SNAPSHOT, VARIANT['correcta'], [],
                                      'cobalto', dependency_context=CONTEXT)
        self.assertIn('[selection] Aplicabilidad no acreditada.', str(raised.exception))
        [logged] = [json.loads(item) for item in lines_of(log.getvalue(), 'SQL DOCUMENTARY CONDITIONS')]
        self.assertEqual((logged['units']['not_implemented'], logged['units']['undetermined']), (0, 0))

    def test_grouping_keeps_every_reason(self):
        errors = ['[schema] x', 'Cobertura del texto documental incompleta para k: 1 unidad(es)',
                  'Condición documental no implementada para k/branches: «t».',
                  'Aspecto branches verificado sin condiciones documentales desglosadas para k.']
        message = vm.rejection_message(errors)
        self.assertTrue(message.startswith('Operación SQL rechazada: [schema] x; Condición documental no implementada'))
        for error in errors:
            self.assertIn(error, message)
        self.assertEqual(vm.rejection_message([]), 'Operación SQL rechazada: Operación no validada.')
        self.assertTrue(vm.rejection_message(errors[1:2]).startswith('Operación SQL rechazada: Revisión no '
                                                                     'concluyente'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
