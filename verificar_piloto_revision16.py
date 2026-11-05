"""E6, revisión 16: correcciones tras el piloto real (fase 1, ejecucion_1).

El revisor real rechazó el SQL correcto (1_correcta): cobertura por rangos
incompleta (18 unidades), default_behavior rechazado sin condición incumplida
y apoyado en unidades que el propio revisor clasificó como no condición, y el
hecho de propagación de NULL salía unknown (alias usado en un CTE posterior).

Correcciones generales:
- clasificación OBLIGATORIA por unidad (unit_classification): el esquema
  estricto impide omitir unidades; sustituye a non_condition_refs;
- coherencia posicional entre esa clasificación y las conditions, y ningún
  aspecto apoyado en unidades no condición (bloquean como defectos de la
  revisión);
- null_propagation a través de un único CTE consumidor y con AT TIME ZONE.

Lo que sigue dependiendo del LLM: clasificar bien cada unidad y no rechazar
un aspecto correcto. Un revisor simulado prueba cómo responde el backend al
veredicto recibido; no demuestra que el revisor real lo detecte.
"""
from verificar_reconstruccion_0d0961024c71 import *  # noqa: F401,F403

import contextlib
import copy
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from pydantic import ValidationError

import backend.app.services.sql_semantic_validator_service as vm
import backend.app.services.sql_service as sm
from backend.app.services.documentary_reference_service import (
    DocumentRef, overlapping_units,
)
from backend.app.services.sql_operation_facts_service import operation_facts
from soporte_citas_sql import criteria_for_contract, to_rule_checks, validating, with_unit_classification
from verificar_reconstruccion_0d0961024c71 import (
    BY, CONTEXT, LOG_FRAGMENTS, REPLAY, SCHEMA_SNAPSHOT, STEP_QUERY, offline_schema, truthful_review,
)
from backend.app.services.documentary_rule_check_service import CHECK_PROMPT as CHECK_PROMPT_R18  # revisión 18

R16 = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_16/piloto')
PILOT_CALLS = [json.loads(line) for line in (R16 / 'ejecucion_1' / 'llamadas.jsonl').read_text(encoding='utf-8')
               .splitlines()]
PILOT_SQL = {name: (R16 / 'sql' / f'{name}.sql').read_text(encoding='utf-8').rstrip('\n')
             for name in ('1_correcta', '2_regla_temporal', '3_zona_horaria', '4_fusion_nombre', '5_sin_agente')}
CORRECT = PILOT_SQL['1_correcta']
LF0, LF1, LF2 = LOG_FRAGMENTS[:3]


def pilot_replay(outputs):
    """_execute_checked de producción con las salidas dadas, en orden. Las
    salidas grabadas del piloto son del contrato anterior: se migran con M16."""
    pending = list(outputs)
    formats = []

    def parse(**kwargs):
        formats.append(getattr(kwargs['text_format'], '__name__', ''))
        return SimpleNamespace(output_parsed=validating(kwargs['text_format'], kwargs).model_validate(
            copy.deepcopy(pending.pop(0))))
    service = sm.SQLService.__new__(sm.SQLService)
    service.text_to_sql = SimpleNamespace(model='replay', client=SimpleNamespace(responses=SimpleNamespace(
        parse=Mock(side_effect=parse))))
    log, error = io.StringIO(), None
    with offline_schema(), contextlib.redirect_stdout(log), \
            unittest.mock.patch.object(sm, 'execute_read_only_sql', return_value={'rows': []}) as database:
        try:
            service._execute_checked(generation=REPLAY.generation(CORRECT, BY), question=STEP_QUERY,
                                     domain='cobalto', dependency_context=CONTEXT)
        except ValueError as exc:
            error = str(exc)
    return error, log.getvalue(), formats, database


class R16PilotRecordedRejectionTests(unittest.TestCase):
    """Salidas REALES grabadas del piloto (ejecucion_1) por el recorrido de producción."""

    def test_recorded_pilot_outputs_are_the_ones_reviewed(self):
        self.assertEqual([call['format'] for call in PILOT_CALLS],
                         ['SQLCriteriaReview', 'AuthorizedDocumentaryOperationReview'])
        self.assertEqual(vm.sql_candidate(CORRECT)['sql_candidate_id'],
                         PILOT_CALLS[1]['output_parsed']['entity_grouping_checks'][0]['identity_sql_lines'][0]
                         ['candidate_id'])

    def test_the_correct_sql_is_still_rejected_and_every_review_defect_is_named(self):
        # Reproduce ejecucion_1 (salida REAL, contrato de la revisión 15) migrada con M17, que
        # conserva sus errores: el falso rechazo de default_behavior («no implementa un valor
        # residual») queda como unidades not_implemented con el motivo del revisor, y lo que
        # el revisor no clasificó queda undetermined. El SQL correcto sigue rechazado.
        error, log, formats, database = pilot_replay([call['output_parsed'] for call in PILOT_CALLS])
        database.assert_not_called()
        self.assertEqual(formats, ['SQLCriteriaReview', 'SQLOperationReview'])
        sql_side, review_side = error.split('Revisión no concluyente', 1)
        # Revisión 17 (opción 2): la salida real no citaba código al rechazar; su negación
        # se conserva con su motivo, pero como revisión no concluyente, no como defecto del SQL.
        self.assertNotIn('Condición documental no implementada', sql_side)
        self.assertIn('Negación documental sin evidencia SQL verificable para sla_rule: «Estados sin regla de '
                      'cálculo.', review_side)
        self.assertIn('El SQL no implementa un valor residual para estados sin regla de cálculo', review_side)
        self.assertIn('Condición documental indeterminada para sla_rule', review_side)
        self.assertIn('omitida en la salida original', review_side)
        # Revisión 18: registro de la comprobación por regla; las negaciones sin código y las omitidas son
        # defectos de la revisión (no concluyente) y ninguno se atribuye al SQL.
        [logged] = [json.loads(item.split('] ', 1)[1]) for item in log.splitlines()
                    if item.startswith('[SQL DOCUMENTARY RULE CHECK]')]
        self.assertGreater(logged['rules'], 0)
        self.assertGreater(logged['review_errors'], 0)
        self.assertEqual(logged['sql_errors'], 0)

    def test_recorded_false_not_implemented_of_ejecucion_4_is_preserved(self):
        # Reproduce ejecucion_4 (salida REAL): el revisor marcó como no implementadas las
        # reglas de fechas ausentes e inconsistentes, que el SQL sí implementa (referencia
        # independiente: 30/30 y 7/7). Se conserva como error de juicio del revisor: bloquea.
        calls = [json.loads(line) for line in (R16 / 'ejecucion_4' / 'llamadas.jsonl').read_text(encoding='utf-8')
                 .splitlines()]
        error, _, formats, database = pilot_replay([call['output_parsed'] for call in calls])
        database.assert_not_called()
        self.assertEqual(formats, ['SQLCriteriaReview', 'SQLOperationReview'])
        # Revisión 17 (opción 2): sin código citado, la negación es revisión no concluyente.
        self.assertIn('Negación documental sin evidencia SQL verificable para sla_rule: «Fechas necesarias.', error)
        self.assertNotIn('Condición documental no implementada', error)
        self.assertIn('[other] Aplicabilidad documental rechazada', error)

    def test_null_propagation_fact_now_reaches_the_reviewer_for_the_pilot_sql(self):
        captured = {}

        def parse(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output_parsed=None)
        reviewer = SimpleNamespace(model='m', client=SimpleNamespace(responses=SimpleNamespace(parse=parse)))
        scope = json.loads(STEP_QUERY.rsplit('\n', 1)[1])
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            vm.validate_sql_operation(reviewer, STEP_QUERY, scope, SCHEMA_SNAPSHOT, CORRECT, [], 'cobalto',
                                      dependency_context=CONTEXT)
        developer = next(item['content'] for item in captured['input'] if item['role'] == 'developer')
        contract = json.loads(developer[developer.index('{"domain_entity_binding"'):])
        propagation = contract['verified_facts']['filter_contexts'][0]['null_propagation']
        self.assertEqual(propagation['status'], 'verified')
        self.assertIn('no exijas un valor residual', CHECK_PROMPT_R18)
        self.assertNotIn('units: decide CADA unidad numerada de CADA fragmento', developer)  # retirado (revisión 18)
        # Revisión 17: el hecho es informativo; la prueba Q4 que lo usaba para refutar
        # rechazos se retiró con formula_checks.
        self.assertFalse(hasattr(vm, '_missing_data_proof'))

    def test_a_coherent_review_of_the_same_sql_is_accepted(self):
        # Mismo SQL y mismas entradas con una clasificación completa y veraz:
        # el backend lo acepta (el piloto falló por el revisor, no por el SQL).
        error, _, _, database = pilot_replay([PILOT_CALLS[0]['output_parsed'], truthful_review(CORRECT)])
        self.assertIsNone(error)
        database.assert_called_once()


class R16UnitChecklistContractTests(unittest.TestCase):
    """Revisión 17: contrato por unidad. El esquema exige una decisión por unidad;
    el backend no decide ninguna."""

    @unittest.skip("ARCHIVADA (revisión 18): lista de decisiones por unidad retirada; una decisión por regla; sustituta: ReglasCheckFormatTests")
    def test_schema_requires_a_decision_for_every_unit_of_every_fragment(self):
        from openai.lib._pydantic import to_strict_json_schema
        model = unit_checklist_model(LOG_FRAGMENTS)
        schema = to_strict_json_schema(model)
        self.assertEqual(len(schema['required']), len(LOG_FRAGMENTS))
        total = 0
        for position, fragment in enumerate(LOG_FRAGMENTS, start=1):
            definition = schema['$defs'][f'UnitsFragment{position}']
            self.assertEqual(definition['required'], [f'u{n}' for n in range(1, len(fragment['units']) + 1)])
            total += len(definition['required'])
        self.assertEqual(total, 117)
        self.assertEqual(schema['$defs']['UnitDecision']['properties']['status']['enum'],
                         ['non_condition', 'implemented', 'not_implemented', 'not_applicable', 'undetermined'])
        decision = {'status': 'non_condition', 'evidence_ids': [], 'reason': ''}
        complete = {f'fragment_{p}': {f'u{n}': dict(decision) for n in range(1, len(f['units']) + 1)}
                    for p, f in enumerate(LOG_FRAGMENTS, start=1)}
        model.model_validate(complete)
        missing = copy.deepcopy(complete)
        del missing['fragment_2']['u29']
        wrong = copy.deepcopy(complete)
        wrong['fragment_1']['u1']['status'] = 'condition'
        for name, data in (('omitida', missing), ('estado ajeno', wrong)):
            with self.subTest(name), self.assertRaises(ValidationError):
                model.model_validate(data)

    @unittest.skip("ARCHIVADA (revisión 18): la revisión de la operación ya no tiene parte documental; sustituta: ReglasOperationContractTests")
    def test_old_contract_fields_are_not_in_the_review_schema(self):
        schema = json.dumps(review_schema())
        for field in ('formula_checks', 'conditions', 'unit_classification', 'non_condition_refs', 'document_refs'):
            self.assertNotIn(f'"{field}"', schema)
        for field in ('documentary_rule_checks', 'units', 'evidence', 'evidence_ids'):
            self.assertIn(field, schema)

    def test_migration_preserves_errors_and_never_invents_non_conditions(self):
        captured = {'input': [{'role': 'user', 'content': json.dumps({'dependency_context': CONTEXT, 'sql': CORRECT})}]}
        legacy = {'valid': False, 'errors': [], 'issues': [], 'documentary_applicability_checks': [{
            'key': 'sla_rule', 'valid': False, 'reason': 'Aplicabilidad dudosa.',
            'conditions': [{'document_ref': ref(LF0, 8, 11), 'aspect': 'branches', 'status': 'implemented',
                            'sql_lines': [line_ref(CORRECT, 30)], 'reason': 'umbral'}],
            'non_condition_refs': [ref(LF0, 1, 2)],
            'formula_checks': [{'aspect': 'missing_data', 'assessment': 'rejected', 'reason': 'Rechazo grabado.',
                                'document_refs': [ref(LF1, 17, 20)], 'sql_lines': [], 'claim': 'other'}]}]}
        migrated = to_rule_checks(legacy, captured)
        check = migrated['documentary_rule_checks'][0]
        units = check['units']
        self.assertEqual(units['fragment_1']['u8']['status'], 'implemented')
        self.assertEqual(units['fragment_1']['u1']['status'], 'non_condition')
        self.assertEqual(units['fragment_1']['u12']['status'], 'undetermined')  # omitida: nunca non_condition
        self.assertEqual(units['fragment_2']['u18'], {'status': 'not_implemented', 'evidence_ids': [],
                                                       'reason': 'Rechazo grabado.'})
        self.assertIn('Aplicabilidad documental rechazada: Aplicabilidad dudosa.',
                      [issue['reason'] for issue in migrated['issues']])
        self.assertNotIn('documentary_applicability_checks', migrated)
        # Migración de la revisión de criterios: un sla_rule cubierto se retira; uno rechazado se conserva.
        developer = {'role': 'developer', 'content': '"documentary_criteria_reviewed_elsewhere": ["sla_rule"]'}
        kwargs = {'input': [developer, captured['input'][0]]}
        covered = {'checks': [{'key': 'sla_rule', 'covered': True}, {'key': 'priority', 'covered': True}]}
        rejected = {'checks': [{'key': 'sla_rule', 'covered': False}]}
        self.assertEqual(criteria_for_contract(covered, kwargs)['checks'], [{'key': 'priority', 'covered': True}])
        self.assertEqual(criteria_for_contract(rejected, kwargs), rejected)


class R16UnitChecklistRuleTests(unittest.TestCase):
    """Reglas deterministas del contrato por unidad, con el revisor de referencia
    (simulado) y una mutación por caso. Prueban cómo responde el backend a la
    decisión recibida, no que el revisor real decida así."""

    def review_error(self, mutate=None, sql=None):
        reply = truthful_review(sql or CORRECT)
        if mutate:
            mutate(reply['documentary_rule_checks'][0])
        return R15RejectionGroupingTests.review_error(self, reply, sql or CORRECT)

    def test_reference_review_of_the_correct_sql_is_accepted(self):
        self.assertIsNone(self.review_error())

    @unittest.skip("ARCHIVADA (revisión 18): _documentary_rule_errors retirado; sustituta: ReglasDecideTests")
    def test_each_defect_blocks_on_its_side(self):
        def unit(fragment, number, **decision):
            def mutate(item):
                item['units'][f'fragment_{fragment}'][f'u{number}'] = {
                    'status': 'implemented', 'evidence_ids': [], 'reason': 'x', **decision}
            return mutate

        def no_implemented(item):
            for fragment in item['units'].values():
                for name in fragment:
                    fragment[name] = {'status': 'non_condition', 'evidence_ids': [], 'reason': ''}
        cases = {
            'no implementada (SQL)': (unit(1, 3, status='not_implemented', reason='falta', evidence_ids=['e1']),
                                      'sql', 'Condición documental no implementada para sla_rule: «El SLA depende'),
            'no implementada sin evidencia': (unit(1, 3, status='not_implemented', reason='falta'), 'review',
                                              'Negación documental sin evidencia SQL verificable para sla_rule: '
                                              '«El SLA depende'),
            'no implementada con evidencia desconocida': (
                unit(1, 3, status='not_implemented', reason='falta', evidence_ids=['e99']), 'review',
                'Negación documental sin evidencia SQL verificable'),
            'no implementada sin motivo': (unit(1, 3, status='not_implemented', reason=' ', evidence_ids=['e1']),
                                           'review', 'Negación documental sin evidencia SQL verificable'),
            'indeterminada': (unit(1, 3, status='undetermined', reason='no sé'),
                              'review', 'Condición documental indeterminada para sla_rule: «El SLA depende'),
            'implementada sin evidencia': (unit(1, 3, evidence_ids=[]), 'review',
                                           'implementada sin evidencia verificable para sla_rule: «El SLA depende'),
            'evidencia desconocida': (unit(1, 3, evidence_ids=['e99']), 'review',
                                      'implementada sin evidencia verificable'),
            'no aplicable sin motivo': (unit(1, 3, status='not_applicable', reason=' '), 'review',
                                        'no aplicable sin motivo'),
            'solape incoherente': (unit(3, 4, status='non_condition', reason=''), 'review',
                                   'Decisión documental incoherente en el solape para sla_rule: '
                                   'confluence_524330_0001:29=implemented y confluence_524330_0002:4=non_condition'),
            'ninguna implementada': (no_implemented, 'review',
                                     'Ningún texto documental acreditado como implementado para sla_rule'),
        }
        for name, (mutate, side, message) in cases.items():
            with self.subTest(name):
                error = self.review_error(mutate)
                self.assertIsNotNone(error)
                parts = error.split('Revisión no concluyente', 1)
                where = parts[0] if side == 'sql' else (parts[1] if len(parts) > 1 else '')
                self.assertIn(message, where)

    @unittest.skip("ARCHIVADA (revisión 18): evidencia compartida por id retirada; cada regla cita su código; sustituta: ReglasDecideTests")
    def test_invalid_evidence_blocks_even_when_units_cite_it(self):
        def invented(item):
            item['evidence'][0]['sql_lines'] = [line_ref(PILOT_SQL['3_zona_horaria'], 9)]
        error = self.review_error(invented)
        self.assertIn('Evidencia documental no verificable para sla_rule/e1: referencia de otro candidato SQL', error)

    @unittest.skip("ARCHIVADA (revisión 18): una comprobación por criterio en la operación retirada; comprobación por regla obligatoria; sustituta: ReglasValidatorIntegrationTests")
    def test_where_the_sla_rule_is_now_verified(self):
        # B1: sla_rule ya no se revisa en la revisión de criterios. Se verifica unidad por
        # unidad en la revisión documental, obligatoria: sin ella el SQL no se acepta.
        captured = {}

        def parse(**kwargs):
            captured.setdefault('formats', []).append(kwargs['text_format'])
            captured.setdefault('inputs', []).append(kwargs['input'])
            if kwargs['text_format'] is vm.SQLCriteriaReview:
                return SimpleNamespace(output_parsed=validating(kwargs['text_format'], kwargs).model_validate(
                    criteria_review(CORRECT)))
            data = truthful_review(CORRECT)
            data['documentary_rule_checks'] = []
            return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(data))
        generator = SimpleNamespace(model='m', client=SimpleNamespace(responses=SimpleNamespace(parse=parse)))
        with offline_schema(), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError) as raised:
            vm.validate_sql_semantics(generator=generator, question=STEP_QUERY, domain='cobalto', sql=CORRECT,
                                      dependency_context=CONTEXT,
                                      documentary_predicate_reviews=BY['SQL PREDICATE REVIEW'][0]['json'])
        # El backend exige la comprobación documental de cada criterio documental.
        self.assertIn('Falta una revisión exacta de aplicabilidad por criterio documental', str(raised.exception))
        developer = next(item['content'] for item in captured['inputs'][0] if item['role'] == 'developer')
        self.assertIn('"documentary_criteria_reviewed_elsewhere": ["sla_rule"]', developer)
        self.assertNotIn('"sla_rule": {', developer.split('"all_required_criteria":', 1)[1].split(
            '"documentary_criteria_reviewed_elsewhere"', 1)[0])
        self.assertEqual([getattr(f, '__name__', '') for f in captured['formats']],
                         ['SQLCriteriaReview', 'SQLOperationReview'])

    @unittest.skip("ARCHIVADA (revisión 18): _documentary_rule_errors retirado; sustituta: ReglasPriorApplicabilityTests")
    def test_prior_applicability_does_not_prove_the_sql(self):
        # La aplicabilidad (selection por priority) viene de la revisión de predicados, pero
        # un SQL con otro umbral se bloquea por las unidades, no por la aplicabilidad.
        error = self.review_error(sql=PILOT_SQL['1_correcta'].replace('elapsed_hours > 8', 'elapsed_hours > 24'))
        self.assertIn('Condición documental no implementada para sla_rule: «Prioridad: HIGH SLA objetivo: 8 horas»',
                      error)


class R16NullPropagationFactTests(unittest.TestCase):
    """El hecho se acredita solo en la forma demostrable; contraejemplos -> unknown."""

    def propagation(self, sql):
        contexts = operation_facts(sql, SCHEMA_SNAPSHOT)['filter_contexts']
        return contexts[0]['null_propagation'] if isinstance(contexts, list) and contexts else contexts

    def test_single_consumer_cte_and_at_time_zone_are_verified(self):
        for name, sql in PILOT_SQL.items():
            with self.subTest(name):
                self.assertEqual(self.propagation(sql)['status'], 'verified')

    def test_counterexamples_stay_unknown(self):
        cases = {
            'CTE leído también en la consulta principal': CORRECT.replace(
                'LEFT JOIN support.agents a', 'LEFT JOIN sla_cases s ON s.case_id = bc.case_id\nLEFT JOIN support.agents a'),
            # El resultado sale de all_cases, que lee sla_cases SIN el filtro de breached_cases.
            'CTE leído por dos CTE; resultado del que no filtra': CORRECT.replace(
                'WHERE elapsed_hours > 8\n)',
                'WHERE elapsed_hours > 8\n), all_cases AS (\n  SELECT\n    case_id,\n    assigned_agent_id\n'
                '  FROM sla_cases\n)').replace('FROM breached_cases bc', 'FROM all_cases bc'),
            'consumidor con JOIN': CORRECT.replace(
                '  FROM sla_cases\n', '  FROM sla_cases s JOIN support.customers x ON x.customer_id = s.case_id\n'),
            'uso negado': CORRECT.replace('WHERE elapsed_hours > 8', 'WHERE NOT (elapsed_hours <= 8)'),
            'uso con OR': CORRECT.replace('WHERE elapsed_hours > 8', 'WHERE elapsed_hours > 8 OR case_id IS NULL'),
            'COALESCE sobre el alias': CORRECT.replace('WHERE elapsed_hours > 8', 'WHERE COALESCE(elapsed_hours, 9) > 8'),
            'zona no literal': CORRECT.replace("(c.created_at AT TIME ZONE 'UTC'))) / 3600.0",
                                               '(c.created_at AT TIME ZONE c.status))) / 3600.0'),
            'alias proyectado por el consumidor': CORRECT.replace('    case_id,\n    assigned_agent_id\n  FROM sla_cases',
                                                                  '    case_id,\n    assigned_agent_id,\n    elapsed_hours\n  FROM sla_cases'),
        }
        for name, sql in cases.items():
            with self.subTest(name):
                self.assertNotEqual(sql, CORRECT)
                self.assertNotEqual(self.propagation(sql).get('status'), 'verified')


PILOT_2_CALLS = [json.loads(line) for line in (R16 / 'ejecucion_2' / 'llamadas.jsonl').read_text(encoding='utf-8')
                 .splitlines()]


class R16CriteriaReferenceTests(unittest.TestCase):
    """ejecucion_2: el revisor REAL de criterios citó 9-10 para un código que va de
    CASE (línea 8) a END AS elapsed_hours (línea 12). El resolvedor lo rechaza
    con razón; la revisión de operación ni se alcanza."""

    def recorded_criteria(self):
        return copy.deepcopy(PILOT_2_CALLS[0]['output_parsed'])

    def test_recorded_reference_is_strictly_invalid_and_uniquely_normalized(self):
        self.assertEqual([call['format'] for call in PILOT_2_CALLS], ['SQLCriteriaReview'])
        reference = vm.SQLLineRef(**self.recorded_criteria()['checks'][2]['sql_lines'][0])
        # Modo estricto (primera comprobación): 9-10 no contiene el code.
        self.assertIn('no aparece como código en las líneas 9-10',
                      vm.resolve_sql_refs([reference], CORRECT, normalize=False)[1])
        # Normalización: el code aparece una sola vez, en 8-12.
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            fragments, error = vm.resolve_sql_refs([reference], CORRECT)
        self.assertIsNone(error)
        self.assertTrue(fragments[0].startswith('CASE') and fragments[0].endswith('END AS elapsed_hours'))
        logged = json.loads(log.getvalue().split('[SQL REFERENCE NORMALIZED] ', 1)[1])
        self.assertEqual((logged['declared_lines'], logged['resolved_lines']), ([9, 10], [8, 12]))
        self.assertIn('no aparece como código en las líneas 9-10', logged['reason'])
        self.assertIn('no respaldo semántico', logged['guarantee'])

    def test_recorded_criteria_review_now_reaches_the_operation_review(self):
        # Salida REAL de ejecucion_2 + revisión de operación de clasificación veraz.
        error, log, formats, database = pilot_replay([self.recorded_criteria(), truthful_review(CORRECT)])
        self.assertIsNone(error)
        self.assertEqual(formats, ['SQLCriteriaReview', 'SQLOperationReview'])
        database.assert_called_once()
        # Revisión 17 (B1): la comprobación grabada de sla_rule (cubierta, cita 9-10) ya no
        # pertenece a la revisión de criterios; la migración M17 la retira y el criterio se
        # verifica en la revisión documental. Su normalización se prueba arriba, directamente.
        reviewed = json.loads(log.split('[SQL SEMANTIC REVIEW] ', 1)[1].split('\n', 1)[0])
        self.assertEqual([check['key'] for check in reviewed['checks']], ['population', 'priority'])

    def test_with_the_correct_range_the_same_review_reaches_the_operation_review(self):
        criteria = self.recorded_criteria()
        criteria['checks'][2]['sql_lines'][0].update(line_from=8, line_to=12)
        error, _, formats, database = pilot_replay([criteria, truthful_review(CORRECT)])
        self.assertIsNone(error)
        self.assertEqual(formats, ['SQLCriteriaReview', 'SQLOperationReview'])
        database.assert_called_once()

    def test_reference_rule_reaches_every_reviewer(self):
        for text in ('PRIMER lexema de code', 'ÚLTIMO lexema de code'):
            self.assertIn(text, json.dumps(vm.SQLCriteriaReview.model_json_schema(), ensure_ascii=False))
            self.assertIn(text, json.dumps(vm.SQLOperationReview.model_json_schema(), ensure_ascii=False))
        self.assertIn('line_from es la línea del primer lexema de code y line_to la de su último lexema',
                      vm.CRITERION_REVIEW_PROMPT)


MIXED = ("SELECT c.case_id\nFROM support.cases c\n"
         "WHERE c.priority = 'HIGH' AND c.title <> 'c.status = ''OPEN''' -- AND c.status = 'CLOSED'\n"
         "/* bloque\nAND c.status = 'OPEN'\n*/\nAND c.created_at <= CURRENT_TIMESTAMP\n"
         "AND c.closed_at <= CURRENT_TIMESTAMP")


def normalized(sql, line_from, line_to, code, candidate=None):
    ref_ = vm.SQLLineRef(candidate_id=candidate or vm.sql_candidate(sql)['sql_candidate_id'],
                         line_from=line_from, line_to=line_to, code=code)
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        fragments, error = vm.resolve_sql_refs([ref_], sql)
    logged = [json.loads(line.split('] ', 1)[1]) for line in log.getvalue().splitlines()
              if line.startswith('[SQL REFERENCE NORMALIZED]')]
    return fragments, error, logged


class R16ReferenceNormalizationTests(unittest.TestCase):
    """Normalización determinista de referencias con líneas incorrectas: solo
    coincidencia exacta, contigua, ejecutable y ÚNICA en el mismo candidato."""

    def test_strict_validation_runs_first(self):
        fragments, error, logged = normalized(CORRECT, 30, 30, 'WHERE elapsed_hours > 8')
        self.assertEqual((fragments, error, logged), (['WHERE elapsed_hours > 8'], None, []))

    def test_location_failures_are_normalized_with_a_unique_match(self):
        total = len(CORRECT.split('\n'))
        for name, (start, end, reason) in {
            'expresión fuera de las líneas': (1, 3, 'no aparece como código en las líneas 1-3'),
            'fuera del candidato': (total + 1, total + 4, 'fuera del candidato'),
            'invertida': (31, 30, 'fuera del candidato'),
        }.items():
            with self.subTest(name):
                fragments, error, logged = normalized(CORRECT, start, end, 'WHERE elapsed_hours > 8')
                self.assertIsNone(error)
                self.assertEqual(fragments, ['WHERE elapsed_hours > 8'])
                self.assertEqual(logged[0]['resolved_lines'], [30, 30])
                self.assertEqual(logged[0]['declared_lines'], [start, end])
                self.assertIn(reason, logged[0]['reason'])
        # Líneas sin código (comentario) también son un fallo de localización.
        fragments, error, logged = normalized(MIXED, 4, 4, "c.priority = 'HIGH'")
        self.assertIsNone(error)
        self.assertIn('sin código SQL', logged[0]['reason'])
        self.assertEqual(logged[0]['resolved_lines'], [3, 3])
        # Expresión de varias líneas: líneas reales desde el primer y el último lexema.
        _, _, logged = normalized(MIXED, 1, 1, 'c.created_at <= CURRENT_TIMESTAMP\nAND c.closed_at')
        self.assertEqual(logged[0]['resolved_lines'], [7, 8])

    def test_adversarial_references_are_rejected(self):
        cases = {
            'otro candidato': (CORRECT, 1, 1, 'WHERE elapsed_hours > 8', vm.sql_candidate(MIXED)['sql_candidate_id'],
                               'otro candidato'),
            'varias coincidencias': (CORRECT, 1, 1, '<= CURRENT_TIMESTAMP', None, 'aparece 3 veces'),
            'solo en un comentario de línea': (MIXED, 1, 1, "AND c.status = 'CLOSED'", None,
                                               'no aparece como código en el candidato'),
            'solo en un comentario de bloque': (MIXED, 1, 1, "AND c.status = 'OPEN'", None,
                                                'no aparece como código en el candidato'),
            'solo dentro de un literal': (MIXED, 1, 1, 'c.status =', None, 'no aparece como código en el candidato'),
            'operador distinto (aproximado)': (CORRECT, 1, 1, 'WHERE elapsed_hours >= 8', None,
                                               'no aparece como código en el candidato'),
            'identificador parcial': (CORRECT, 1, 1, 'WHERE elapsed_hour > 8', None,
                                      'no aparece como código en el candidato'),
            'sin lexemas ejecutables': (CORRECT, 1, 1, "'Sin asignar'", None, 'no contiene código ejecutable'),
        }
        for name, (sql, start, end, code, candidate, reason) in cases.items():
            with self.subTest(name):
                fragments, error, logged = normalized(sql, start, end, code, candidate)
                self.assertIsNone(fragments)
                self.assertIn(reason, error)
                self.assertEqual(logged, [])

    def test_limit_normalization_proves_provenance_not_support(self):
        # LÍMITE: un ORDER BY citado (con líneas erróneas) como evidencia del SLA se
        # resuelve: existe una sola vez en el candidato. La referencia no dice que ese
        # código implemente el criterio; eso sigue dependiendo del revisor.
        fragments, error, logged = normalized(CORRECT, 9, 10, 'ORDER BY\n  a.agent_name')
        self.assertIsNone(error)
        self.assertEqual(fragments, ['ORDER BY\n  a.agent_name'])
        self.assertIn('no respaldo semántico', logged[0]['guarantee'])


PILOT_3_CALLS = [json.loads(line) for line in (R16 / 'ejecucion_3' / 'llamadas.jsonl').read_text(encoding='utf-8')
                 .splitlines()]


def review_schema():
    from openai.lib._pydantic import to_strict_json_schema
    captured = {}

    def parse(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(output_parsed=None)
    reviewer = SimpleNamespace(model='m', client=SimpleNamespace(responses=SimpleNamespace(parse=parse)))
    scope = json.loads(STEP_QUERY.rsplit('\n', 1)[1])
    with contextlib.redirect_stdout(io.StringIO()), unittest.mock.patch.object(vm, 'get_domain_schema',
                                                                               return_value=SCHEMA_SNAPSHOT):
        try:
            vm.validate_sql_operation(reviewer, STEP_QUERY, scope, SCHEMA_SNAPSHOT, CORRECT, [], 'cobalto',
                                      dependency_context=CONTEXT)
        except ValueError:
            pass
    return to_strict_json_schema(captured['text_format'])


class R16EvidenceBeforeVerdictTests(unittest.TestCase):
    """ejecucion_3: el revisor REAL marcó casi todo el texto SLA como condición pero solo
    desglosó 5 condiciones (una por aspecto), emitió un issue que dice no haber defecto
    y tipó un orden no pedido como ordering_claim='other'. El esquema pedía la
    clasificación por unidad al final y el veredicto al principio."""

    @unittest.skip("ARCHIVADA (revisión 18): orden de propiedades del contrato documental de la operación retirado; sustituta: ReglasCheckFormatTests")
    def test_schema_asks_for_evidence_before_the_verdict(self):
        schema = review_schema()
        self.assertEqual(list(schema['properties'])[-3:], ['issues', 'errors', 'valid'])
        self.assertEqual(schema['required'], list(schema['properties']))
        # Revisión 17: evidencia SQL, después la decisión de cada unidad y al final el resumen.
        variant = next(value for key, value in schema['$defs'].items() if key.endswith('selection'))
        order = list(variant['properties'])
        self.assertEqual(order, ['key', 'mode', 'applicability_columns', 'selection_criterion_keys', 'evidence',
                                 'units', 'summary'])
        self.assertEqual(variant['required'], order)

    def test_ordering_claim_other_is_no_longer_producible(self):
        recorded = copy.deepcopy(PILOT_3_CALLS[1]['output_parsed'])
        self.assertEqual(recorded['issues'][0]['ordering_claim'], 'other')
        with self.assertRaises(ValidationError):
            vm.OperationIssue.model_validate(recorded['issues'][0])

    @unittest.skip("ARCHIVADA (revisión 18): incoherencia entre clasificación de unidades y veredicto: contrato por unidad retirado; sustituta: ReglasDecideTests")
    def test_recorded_review_is_rejected_by_its_own_incoherence(self):
        recorded = copy.deepcopy(PILOT_3_CALLS[1]['output_parsed'])
        # Con el tipo que corresponde a su propio motivo («no hay exigencia que imponga
        # ese orden»), la política Q3 existente resuelve el orden; lo demás sigue bloqueando.
        recorded['issues'][0]['ordering_claim'] = 'unrequested_order'
        error, log, formats, database = pilot_replay([PILOT_3_CALLS[0]['output_parsed'], recorded])
        database.assert_not_called()
        self.assertIn('[SQL OPERATION RESOLVED BY INTERPRETATION POLICY]', log)
        self.assertNotIn('[ordering]', error)
        self.assertIn('[schema] La consulta usa funciones de fecha', error)  # issue sin defecto: bloquea
        # Revisión 17 (M17): las 41 unidades que el revisor marcó como condición sin desglosar
        # quedan undetermined y bloquean como defecto de la revisión.
        [logged] = [json.loads(item.split('] ', 1)[1]) for item in log.splitlines()
                    if item.startswith('[SQL DOCUMENTARY CONDITIONS]')]
        self.assertEqual(logged['units']['undetermined'], 41)
        self.assertIn('Condición documental indeterminada para sla_rule', error)


_SELF_JOIN_BASE = """WITH sla_cases AS (
  SELECT c.case_id, c.assigned_agent_id,
    CASE WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0 ELSE NULL END AS elapsed_hours
  FROM support.cases c
)
"""


class R16SingleReadFactTests(unittest.TestCase):
    """Defecto abierto que reveló la aclaración del contraejemplo (anterior a la
    revisión 16, ruta de la consulta principal de Q4): con el CTE leído dos veces
    se acreditaba la propagación de NULL y se concedía la prueba de missing_data,
    aunque las filas contadas salieran de la lectura sin filtro."""

    def facts(self, main):
        return operation_facts(_SELF_JOIN_BASE + main, SCHEMA_SNAPSHOT)

    def test_self_join_counting_the_unfiltered_copy_is_not_accredited(self):
        facts = self.facts("SELECT COUNT(DISTINCT s2.case_id) AS n\nFROM sla_cases s1\n"
                           "JOIN sla_cases s2 ON s2.assigned_agent_id = s1.assigned_agent_id\n"
                           "WHERE s1.elapsed_hours > 8")
        self.assertNotEqual(facts['filter_contexts'][0]['null_propagation']['status'], 'verified')

    def test_other_extra_reads_are_not_accredited(self):
        for name, main in {
            'LEFT JOIN de otra copia': "SELECT COUNT(*) AS n\nFROM sla_cases s1\n"
                                       "LEFT JOIN sla_cases s2 ON s2.case_id = s1.case_id\nWHERE s1.elapsed_hours > 8",
            'subconsulta que lee el CTE': "SELECT COUNT(*) AS n\nFROM sla_cases s1\nWHERE s1.elapsed_hours > 8 "
                                          "AND s1.case_id IN (SELECT case_id FROM sla_cases)",
        }.items():
            with self.subTest(name):
                self.assertNotEqual(self.facts(main)['filter_contexts'][0]['null_propagation']['status'], 'verified')

    def test_single_read_is_still_accredited(self):
        for name, main in {
            'alias de tabla': "SELECT COUNT(*) AS n\nFROM sla_cases s1\nWHERE s1.elapsed_hours > 8",
            'nombre del CTE como calificador': "SELECT COUNT(*) AS n\nFROM sla_cases\nWHERE sla_cases.elapsed_hours > 8",
        }.items():
            with self.subTest(name):
                facts = self.facts(main)
                self.assertEqual(facts['filter_contexts'][0]['null_propagation']['status'], 'verified')


class R17SelectionApplicabilityTests(unittest.TestCase):
    """Revisión 17: la aplicabilidad «selection» (de la revisión de predicados o
    declarada) se contrasta con el alcance vigente después de generar el SQL. Una
    clave inexistente, no elegible (population, output, el propio criterio) o que
    no sea un criterio activo no acredita la selección. Control negativo:
    seleccion_sin_contraste."""

    BAD_KEYS = {'vacía': [], 'propio criterio': ['sla_rule'], 'population': ['population'],
                'output': ['output'], 'criterio no activo': ['agent_filter'],
                'una válida y una inexistente': ['priority', 'no_existe']}
    MESSAGE = 'Condición de aplicabilidad no acreditada por selección para sla_rule'

    def setUp(self):
        from backend.app.services.documentary_reference_service import documentary_fragments
        self.fragments = documentary_fragments([], CONTEXT)
        check = truthful_review(CORRECT)['documentary_rule_checks'][0]
        self.item = SimpleNamespace(
            key='sla_rule', evidence=[vm.DocumentaryEvidence.model_validate(e) for e in check['evidence']],
            units=unit_checklist_model(self.fragments).model_validate(check['units']))
        scope = json.loads(STEP_QUERY.rsplit('\n', 1)[1])
        # 'output' presente en el alcance: elegible por existir, no por su naturaleza.
        self.criteria = {**scope['criteria'], 'output': {'statement': 'nombre del agente', 'origin': 'user'}}
        self.prior = copy.deepcopy(BY['SQL PREDICATE REVIEW'][0]['json'][0])

    def errors(self, keys):
        prior = {**self.prior, 'selection_criterion_keys': keys}
        with contextlib.redirect_stdout(io.StringIO()):
            return vm._documentary_rule_errors(self.item, self.fragments, CORRECT, self.criteria,
                                               SCHEMA_SNAPSHOT, prior)

    @unittest.skip("ARCHIVADA (revisión 18): _documentary_rule_errors retirado; sustituta: ReglasPriorApplicabilityTests")
    def test_valid_selection_key_is_accepted(self):
        self.assertEqual(self.errors(['priority']), [])

    @unittest.skip("ARCHIVADA (revisión 18): _documentary_rule_errors retirado; sustituta: ReglasPriorApplicabilityTests")
    def test_ineligible_or_inactive_keys_do_not_accredit_the_selection(self):
        for name, keys in self.BAD_KEYS.items():
            with self.subTest(name):
                self.assertIn(self.MESSAGE + '.', self.errors(keys))

    @unittest.skip("ARCHIVADA (revisión 18): construía la revisión con DocumentaryEvidence (retirado); sustituta: ReglasPriorApplicabilityTests")
    def test_production_path_blocks_a_prior_with_an_inactive_key(self):
        # Ruta real (validate_sql_operation): la revisión de predicados previa trae una
        # clave que no es criterio activo; el revisor de operación, veraz, no la corrige.
        priors = copy.deepcopy(BY['SQL PREDICATE REVIEW'][0]['json'])
        priors[0]['selection_criterion_keys'] = ['agent_filter']
        reply = truthful_review(CORRECT)
        reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(
            side_effect=lambda **kw: SimpleNamespace(
                output_parsed=validating(kw['text_format'], kw).model_validate(copy.deepcopy(reply)))))))
        scope = json.loads(STEP_QUERY.rsplit('\n', 1)[1])
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError) as raised:
            vm.validate_sql_operation(reviewer, STEP_QUERY, scope, SCHEMA_SNAPSHOT, CORRECT, [], 'cobalto',
                                      dependency_context=CONTEXT, documentary_predicate_reviews=priors)
        self.assertIn(self.MESSAGE, str(raised.exception))


PILOT_5_CALLS = [json.loads(line) for line in (R16 / 'ejecucion_5' / 'llamadas.jsonl').read_text(encoding='utf-8')
                 .splitlines()]


class R17PilotExecution5Tests(unittest.TestCase):
    """ejecucion_5 (salida REAL, contrato de la revisión 17, sin migrar): el revisor
    rechazó el SQL correcto. Se conserva su error: estas pruebas reproducen el
    rechazo por el recorrido de producción y documentan que contradice su propia
    evidencia. No convierten el veredicto en correcto."""

    def check(self):
        return PILOT_5_CALLS[1]['output_parsed']['documentary_rule_checks'][0]

    def test_recorded_outputs_are_the_new_contract_for_the_correct_sql(self):
        self.assertEqual([call['format'] for call in PILOT_5_CALLS],
                         ['SQLCriteriaReview', 'AuthorizedDocumentaryOperationReview'])
        self.assertNotIn('documentary_applicability_checks', PILOT_5_CALLS[1]['output_parsed'])
        self.assertEqual(self.check()['evidence'][1]['sql_lines'][1]['candidate_id'],
                         vm.sql_candidate(CORRECT)['sql_candidate_id'])

    def test_the_false_rejection_is_reproduced_and_blocks(self):
        error, log, formats, database = pilot_replay([call['output_parsed'] for call in PILOT_5_CALLS])
        database.assert_not_called()
        sql_side, review_side = error.split('Revisión no concluyente', 1)
        # Las negaciones (falsas según la referencia v6: 30/30, 7/7) no citaban código: desde la
        # opción 2 bloquean como revisión no concluyente, nunca como defecto demostrado del SQL.
        self.assertNotIn('Condición documental no implementada', sql_side)
        self.assertIn('Negación documental sin evidencia SQL verificable para sla_rule: «Si falta una fecha '
                      'necesaria', review_side)
        self.assertIn('la consulta solo filtra por prioridad y por elapsed_hours', review_side)
        # Defecto de la revisión: la misma unidad, decidida distinto en las dos copias solapadas.
        # Revisión 18: sin copias solapadas que decidir (la estructura de página no las tiene).
        self.assertNotIn('Decisión documental incoherente en el solape', review_side)
        # El orden no pedido se resolvió por la política Q3 (no es la causa del rechazo).
        self.assertIn('[SQL OPERATION RESOLVED BY INTERPRETATION POLICY]', log)
        self.assertNotIn('[ordering]', error)

    def test_the_rejection_contradicts_the_reviewers_own_evidence(self):
        # e2 cita las líneas 16-23 (filtro de fechas ausentes e inconsistentes); el revisor
        # solo la usa para la prioridad y declara que esa comprobación no existe.
        lines = [ref for ref in self.check()['evidence'][1]['sql_lines'] if ref['line_from'] == 16]
        self.assertEqual(len(lines), 1)
        self.assertIn("(c.created_at AT TIME ZONE 'UTC') <= (c.closed_at AT TIME ZONE 'UTC')", lines[0]['code'])
        self.assertIn("(c.closed_at AT TIME ZONE 'UTC') IS NOT NULL", lines[0]['code'])
        self.assertIsNone(vm.resolve_sql_refs([vm.SQLLineRef.model_validate(ref) for ref in lines], CORRECT,
                                              normalize=False)[1])
        denied = [decision for fragment in self.check()['units'].values() for decision in fragment.values()
                  if decision['status'] == 'not_implemented']
        self.assertEqual(len(denied), 8)
        self.assertTrue(all(not decision['evidence_ids'] for decision in denied))
        self.assertTrue(any('No hay comprobación específica de que closed_at sea posterior a created_at'
                            in decision['reason'] for decision in denied))


def row_filters(sql):
    return operation_facts(sql, SCHEMA_SNAPSHOT)['row_filters']


def scope_of(facts, label):
    return next(scope for scope in facts['scopes'] if scope['scope'].startswith(label))


def leaf_nodes(node):
    if 'condition' in node:
        return [node]
    key = next(iter(node))
    children = node[key] if isinstance(node[key], list) else [node[key]]
    return [leaf for child in children for leaf in leaf_nodes(child)]


def leaves(node, path=()):
    """{texto de la condición: camino lógico desde la raíz} de cada hoja."""
    if 'condition' in node:
        return {node['condition']: path}
    key = next(iter(node))
    children = node[key] if isinstance(node[key], list) else [node[key]]
    found = {}
    for child in children:
        found.update(leaves(child, path + (key,)))
    return found


def top_level_conjuncts(node):
    """Condiciones que se cumplen para TODA fila conservada: hojas alcanzadas solo por and/group."""
    return [text for text, path in leaves(node).items() if all(step in ('and', 'group') for step in path)]


class R17RowFilterInventoryTests(unittest.TestCase):
    """Opción 1 (revisión 17): inventario determinista de filtros por fila. Conserva el
    contexto lógico, el nivel y la cláusula; NO acredita que una condición implemente una
    regla. Estas pruebas impiden que una condición se presente fuera de su contexto."""

    def test_pilot_sql_inventory_keeps_branches_levels_and_lines(self):
        facts = row_filters(CORRECT)
        self.assertEqual(facts['status'], 'verified')
        self.assertIn('No acredita que una condición implemente una regla documental', facts['guarantee'])
        cte = scope_of(facts, 'CTE sla_cases')
        self.assertIs(cte['consumed'], True)
        [where] = cte['filters']
        self.assertEqual(where['clause'], 'WHERE')
        # Solo la prioridad se cumple para toda fila; las fechas dependen de la rama de estado.
        self.assertEqual(top_level_conjuncts(where['condition']), ["c.priority = 'HIGH'"])
        self.assertEqual(leaves(where['condition'])["(c.created_at AT TIME ZONE 'UTC') <= (c.closed_at AT TIME ZONE 'UTC')"],
                         ('and', 'group', 'or', 'group', 'and'))
        lines = vm.sql_candidate(CORRECT)['sql_lines']
        for leaf in leaf_nodes(where['condition']):
            first, last = leaf['lines']
            self.assertEqual(first, last)
            self.assertIn(leaf['condition'], lines[first - 1]['text'])
        main = scope_of(facts, 'consulta principal')
        [on] = main['filters']
        self.assertEqual((on['clause'], on['join']), ('ON', 'left join'))
        self.assertIn('No descarta filas de la relación izquierda', on['effect'])

    def test_filters_in_different_branches_are_not_global(self):
        sql = ("SELECT c.case_id FROM support.cases c\nWHERE (c.status = 'CLOSED' AND c.closed_at IS NOT NULL)\n"
               "   OR (c.status = 'OPEN' AND c.created_at <= now())")
        [where] = scope_of(row_filters(sql), 'consulta principal')['filters']
        self.assertEqual(top_level_conjuncts(where['condition']), [])
        self.assertEqual(leaves(where['condition'])['c.closed_at IS NOT NULL'], ('or', 'group', 'and'))

    def test_or_without_parentheses_keeps_precedence(self):
        # AND liga más que OR: «a AND b OR c» es (a AND b) OR c; ninguna hoja es global.
        sql = "SELECT 1 FROM support.cases c WHERE c.priority = 'HIGH' AND c.status = 'OPEN' OR c.closed_at IS NULL"
        [where] = scope_of(row_filters(sql), 'consulta principal')['filters']
        self.assertIn('or', where['condition'])
        self.assertEqual(top_level_conjuncts(where['condition']), [])
        self.assertEqual(leaves(where['condition'])["c.priority = 'HIGH'"], ('or', 'and'))

    def test_unconsumed_cte_filters_are_marked_as_not_reaching_the_result(self):
        sql = ("WITH valid AS (SELECT * FROM support.cases c WHERE c.closed_at >= c.created_at),\n"
               "copy AS (SELECT * FROM valid),\nall_cases AS (SELECT * FROM support.cases)\n"
               "SELECT COUNT(*) FROM all_cases")
        facts = row_filters(sql)
        self.assertIs(scope_of(facts, 'CTE valid')['consumed'], False)  # solo lo lee un CTE no consumido
        self.assertIs(scope_of(facts, 'CTE copy')['consumed'], False)
        self.assertIs(scope_of(facts, 'CTE all_cases')['consumed'], True)
        self.assertIn('consumed=false no llega al resultado', facts['guarantee'])
        # Una aparición del nombre que no es FROM/JOIN no se clasifica: consumed=null, nunca true.
        odd = ("WITH valid AS (SELECT * FROM support.cases c WHERE c.n > 1)\n"
               "SELECT c.n AS valid FROM support.cases c ORDER BY valid")
        self.assertIsNone(scope_of(row_filters(odd), 'CTE valid')['consumed'])

    def test_left_join_on_condition_is_not_a_row_filter_of_the_left_side(self):
        on_sql = ("SELECT c.case_id FROM support.cases c LEFT JOIN support.agents a\n"
                  "  ON a.agent_id = c.assigned_agent_id AND c.closed_at >= c.created_at")
        where_sql = ("SELECT c.case_id FROM support.cases c LEFT JOIN support.agents a\n"
                     "  ON a.agent_id = c.assigned_agent_id WHERE c.closed_at >= c.created_at")
        [on] = scope_of(row_filters(on_sql), 'consulta principal')['filters']
        self.assertEqual((on['clause'], on['join']), ('ON', 'left join'))
        self.assertIn('c.closed_at >= c.created_at', leaves(on['condition']))
        self.assertIn('No descarta filas de la relación izquierda', on['effect'])
        _, where = scope_of(row_filters(where_sql), 'consulta principal')['filters']
        self.assertEqual(where['clause'], 'WHERE')
        self.assertIn('FALSE y NULL las descartan', where['effect'])
        inner = "SELECT 1 FROM support.cases c JOIN support.agents a ON a.agent_id = c.assigned_agent_id"
        [inner_on] = scope_of(row_filters(inner), 'consulta principal')['filters']
        self.assertIn('Conserva solo las combinaciones', inner_on['effect'])

    def test_subquery_conditions_stay_in_their_own_level(self):
        sql = ("SELECT c.case_id FROM support.cases c\nWHERE EXISTS (SELECT 1 FROM support.agents a\n"
               "  WHERE a.agent_id = c.assigned_agent_id AND a.agent_name IS NOT NULL)\n"
               "  AND NOT (c.status = 'OPEN' OR c.status = 'IN_PROGRESS')")
        facts = row_filters(sql)
        [where] = scope_of(facts, 'consulta principal')['filters']
        texts = leaves(where['condition'])
        self.assertNotIn('a.agent_name IS NOT NULL', texts)  # no se aplana en el nivel principal
        exists = next(node for node in leaf_nodes(where['condition']) if node['condition'].startswith('EXISTS'))
        self.assertTrue(exists['contains_subquery'])
        self.assertEqual(texts["c.status = 'OPEN'"], ('and', 'not', 'group', 'or'))
        sub = scope_of(facts, 'subconsulta en WHERE de consulta principal')
        self.assertIn('a.agent_name IS NOT NULL', leaves(sub['filters'][0]['condition']))

    def test_set_operation_branches_and_atomic_expressions(self):
        union = ("SELECT case_id FROM support.cases WHERE status = 'OPEN'\nUNION ALL\n"
                 "SELECT case_id FROM support.cases WHERE status = 'CLOSED'")
        scopes = [scope['scope'] for scope in row_filters(union)['scopes']]
        self.assertEqual(scopes, ['consulta principal [rama 1 de 2 de una operación de conjuntos]',
                                  'consulta principal [rama 2 de 2 de una operación de conjuntos]'])
        atomic = ("SELECT 1 FROM support.cases c WHERE c.n BETWEEN 1 AND 5\n"
                  "  AND CASE WHEN c.status = 'OPEN' AND c.n > 0 THEN true ELSE false END")
        [where] = scope_of(row_filters(atomic), 'consulta principal')['filters']
        self.assertEqual(top_level_conjuncts(where['condition']),
                         ['c.n BETWEEN 1 AND 5', "CASE WHEN c.status = 'OPEN' AND c.n > 0 THEN true ELSE false END"])

    def test_literals_and_comments_are_not_conditions(self):
        sql = ("SELECT 1 FROM support.cases c -- WHERE c.closed_at IS NOT NULL\n"
               "WHERE c.note = 'x WHERE y OR z' /* OR c.n > 1 */ AND c.n = 2")
        [where] = scope_of(row_filters(sql), 'consulta principal')['filters']
        self.assertEqual(top_level_conjuncts(where['condition']), ["c.note = 'x WHERE y OR z'", 'c.n = 2'])

    def test_unreliable_reconstruction_is_unknown_and_never_blocks(self):
        for sql in ("SELECT 1 FROM support.cases c, LATERAL (SELECT 1) l",
                    "WITH RECURSIVE r AS (SELECT 1) SELECT * FROM r",
                    "SELECT 1 FROM support.cases WHERE (a = 1",
                    "SELECT 1 FROM support.cases WHERE a = 1 OR"):
            with self.subTest(sql):
                facts = operation_facts(sql, SCHEMA_SNAPSHOT)['row_filters']
                self.assertEqual(facts['status'], 'unknown')
                self.assertTrue(facts['reason'])
        # Una parte vacía se declara por su causa (no por un fallo incidental) y nunca da una hoja.
        for sql in ("SELECT 1 FROM support.cases WHERE a = 1 OR",
                    "SELECT 1 FROM support.cases WHERE a = 1 OR OR b = 2",
                    "SELECT 1 FROM support.cases WHERE (a = 1 AND ) AND b = 2"):
            with self.subTest(sql):
                facts = operation_facts(sql, SCHEMA_SNAPSHOT)['row_filters']
                self.assertEqual(facts, {'status': 'unknown', 'reason': facts['reason']})
                self.assertIn('condición vacía', facts['reason'])

    def test_inventory_reaches_the_reviewer_contract(self):
        captured = {}

        def parse(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output_parsed=None)
        reviewer = SimpleNamespace(model='m', client=SimpleNamespace(responses=SimpleNamespace(parse=parse)))
        scope = json.loads(STEP_QUERY.rsplit('\n', 1)[1])
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            vm.validate_sql_operation(reviewer, STEP_QUERY, scope, SCHEMA_SNAPSHOT, CORRECT, [], 'cobalto',
                                      dependency_context=CONTEXT)
        developer = next(item['content'] for item in captured['input'] if item['role'] == 'developer')
        contract = json.loads(developer[developer.index('{"domain_entity_binding"'):])
        self.assertEqual(contract['verified_facts']['row_filters'], row_filters(CORRECT))
        self.assertIn('verified_facts.row_filters reconstruye del texto', CHECK_PROMPT_R18)
        self.assertIn('Es estructura, no prueba de que una condición implemente la regla', CHECK_PROMPT_R18)


class R17NegationEvidenceTests(unittest.TestCase):
    """Opción 2 (revisión 17): un not_implemented solo es defecto del SQL si cita código
    examinado resoluble y da su motivo. Si no, revisión no concluyente: bloquea igual,
    nunca acepta y nunca se atribuye al SQL."""

    def review_error(self, decision, reply=None):
        reply = reply or truthful_review(CORRECT)
        reply['documentary_rule_checks'][0]['units']['fragment_2']['u20'] = decision
        return R15RejectionGroupingTests.review_error(self, reply, CORRECT)

    def test_without_linked_evidence_the_review_is_inconclusive_not_an_sql_defect(self):
        for name, ids in {'sin evidencia': [], 'evidencia desconocida': ['e99']}.items():
            with self.subTest(name):
                error = self.review_error({'status': 'not_implemented', 'evidence_ids': ids,
                                           'reason': 'No excluye las fechas ausentes.'})
                self.assertTrue(error.startswith('Operación SQL rechazada: Revisión no concluyente'), error)
                self.assertIn('Negación documental sin evidencia SQL verificable para sla_rule: «Si falta una fecha '
                              'necesaria', error)
                self.assertNotIn('Condición documental no implementada', error)

    def test_without_reason_the_review_is_inconclusive(self):
        error = self.review_error({'status': 'not_implemented', 'evidence_ids': ['e1'], 'reason': '  '})
        self.assertTrue(error.startswith('Operación SQL rechazada: Revisión no concluyente'), error)
        self.assertIn('Negación documental sin evidencia SQL verificable', error)

    def test_linked_negation_is_attributed_to_the_sql(self):
        error = self.review_error({'status': 'not_implemented', 'evidence_ids': ['e1'],
                                   'reason': 'El código examinado no excluye las fechas ausentes.'})
        sql_side = error.split('Revisión no concluyente', 1)[0]
        self.assertIn('Condición documental no implementada para sla_rule: «Si falta una fecha necesaria', sql_side)

    def test_evidence_with_a_stale_reference_does_not_link(self):
        reply = truthful_review(CORRECT)
        reply['documentary_rule_checks'][0]['evidence'].append(
            {'evidence_id': 'e_stale', 'sql_lines': [line_ref(PILOT_SQL['3_zona_horaria'], 9)]})
        error = self.review_error({'status': 'not_implemented', 'evidence_ids': ['e_stale'], 'reason': 'No excluye.'},
                                  reply)
        self.assertNotIn('Condición documental no implementada', error)
        self.assertIn('Negación documental sin evidencia SQL verificable', error)

    def test_recorded_responses_are_kept_unaltered(self):
        # Las salidas reales de ejecucion_4 y ejecucion_5 se leen tal cual del registro.
        import hashlib
        for name, digest in {'ejecucion_4': '351e8bed45082f3fd99436cbe36d2f2553eaee86f612966422c3fd9639dfbb67', 'ejecucion_5': '6dc1325bdf77cd71e7fcecb5289a536b6bc47f403ff46f1ffc73c7b77f58fdb1'}.items():
            data = (R16 / name / 'llamadas.jsonl').read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest, name)


if __name__ == '__main__':
    unittest.main(verbosity=2)
