"""E6, revisión 12: contradicciones del revisor de operación refutadas por pruebas.

Q1: issues tipados; solo se resuelve la afirmación que coincide exactamente
con el aspecto demostrado. Q2: la prueba de identidad prevalece únicamente
sobre «esa agrupación fusiona identidades». Q4: null_propagation acredita
solo la propagación de NULL (missing_data), nunca inconsistent_data.

Se prueban tanto contradicciones falsas (resueltas, con su prueba registrada)
como rechazos legítimos que deben seguir bloqueando. Revisores simulados.
"""
from verificar_hechos_operacion import *  # noqa: F401,F403

import contextlib
import copy
import io
import json
import re
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import backend.app.services.sql_semantic_validator_service as vm
from backend.app.services.sql_operation_facts_service import operation_facts
from soporte_citas_sql import document_fragments, with_document_refs
from soporte_citas_sql import validating, with_unit_classification  # revisión 16 (M16)
from backend.app.services.documentary_rule_check_service import CHECK_PROMPT as CHECK_PROMPT_R18  # revisión 18

R10 = json.loads(Path('docs/revisiones/ETIQUETAS_SALIDA/revision_10/herramientas/registro_16d17b837188.json')
                 .read_text(encoding='utf-8'))
SCHEMA, DEPENDENCY, QUESTION = R10['schema'], R10['dependency_context'], R10['question']
DOC_SCOPE = {"scope_id": "s", "domain": "cobalto", "entity": "support.cases", "criteria": {
    "population": {"statement": "Casos de soporte de Cobalto.", "origin": "user",
                   "evidence_quote": "casos de prioridad HIGH han incumplido su SLA por cada agente asignado"},
    "priority": {"statement": "Casos de prioridad HIGH.", "origin": "user", "evidence_quote": "casos de prioridad HIGH"},
    "sla_rule": {"statement": "Casos que han incumplido su SLA documentado de Cobalto.", "origin": "documentation",
                 "evidence_quote": "han incumplido su SLA"}}}
USER_SCOPE = copy.deepcopy(DOC_SCOPE)
del USER_SCOPE['criteria']['sla_rule']

# Candidato reparado de la ejecución real 0c09a753accd (sql-3c8789f2fee567cc).
REPAIRED = ("WITH cases_with_sla AS (\n  SELECT\n    c.case_id,\n    c.assigned_agent_id,\n    c.priority,\n"
            "    c.status,\n    CASE\n"
            "      WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0\n"
            "      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at))"
            " / 3600.0\n      ELSE NULL\n    END AS elapsed_hours\n  FROM support.cases c\n"
            "  WHERE c.priority = 'HIGH'\n)\nSELECT\n  CASE\n    WHEN cw.assigned_agent_id IS NULL THEN 'Sin asignar'\n"
            "    ELSE a.agent_name\n  END AS agent_display_name,\n  COUNT(*) AS case_count\nFROM cases_with_sla cw\n"
            "LEFT JOIN support.agents a\n  ON a.agent_id = cw.assigned_agent_id\nWHERE cw.elapsed_hours > 8\n"
            "GROUP BY cw.assigned_agent_id, a.agent_name\nORDER BY a.agent_name ASC NULLS FIRST;")
WHERE_LINE = 'WHERE cw.elapsed_hours > 8\n'
FORMULA = ("CASE\n      WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0\n"
           "      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at))"
           " / 3600.0\n      ELSE NULL\n    END AS elapsed_hours")
RULE_QUOTE = "Un caso incumple el SLA cuando el tiempo transcurrido es estrictamente mayor al SLA objetivo de su prioridad."
MISSING_QUOTE = ("Si faltan las fechas necesarias o son inconsistentes, no puede determinarse el cumplimiento "
                 "del SLA de ese caso.")


def with_where(where):
    """Variante que solo cambia la línea del WHERE principal (las líneas citadas no cambian)."""
    assert REPAIRED.count(WHERE_LINE) == 1
    return REPAIRED.replace(WHERE_LINE, where + '\n')


def refs(sql, line_from, line_to, code):
    return [{"candidate_id": vm.sql_candidate(sql)['sql_candidate_id'], "line_from": line_from,
             "line_to": line_to, "code": code}]


def formula(sql, aspect, assessment, claim=None, quote=MISSING_QUOTE):
    lines = refs(sql, 10, 10, 'ELSE NULL') if aspect == 'default_behavior' else refs(sql, 7, 11, FORMULA)
    return {"aspect": aspect, "assessment": assessment, "reason": f"{aspect} simulado", "claim": claim,
            "document_quotes": [quote], "sql_lines": lines}


def sla_conditions(sql, missing, inconsistent):
    """Revisión 13 (P1): clasificación explícita de cada unidad del fragmento
    SLA del que el revisor simulado extrae condiciones. La unidad «Si faltan…»
    solo se declara como condición de los aspectos que el revisor verifica."""
    formula_lines = refs(sql, 7, 11, FORMULA)
    threshold = refs(sql, 24, 24, 'cw.elapsed_hours > 8')

    def condition(quote, aspect, lines, status="implemented"):
        return {"document_quote": quote, "aspect": aspect, "status": status, "sql_lines": lines,
                "reason": "simulado" if status == "implemented" else "Rama de otra prioridad: la selección es HIGH."}
    items = [
        condition("El SLA mide el tiempo transcurrido desde la creación del caso hasta su cierre, en horas corridas.",
                  'branches', formula_lines),
        condition("Para casos abiertos ( OPEN o IN_PROGRESS ), el tiempo transcurrido se calcula desde la fecha de "
                  "creación hasta la fecha y hora actual de la consulta.", 'branches', formula_lines),
        condition("Para casos cerrados ( CLOSED ), se calcula desde la fecha de creación hasta la fecha de cierre.",
                  'branches', formula_lines),
        condition(RULE_QUOTE, 'branches', threshold),
        condition("Si ambos tiempos son iguales, todavía no existe incumplimiento.", 'branches', threshold),
        condition("La fecha de última actualización registra cambios en el caso.", 'calculation', formula_lines),
        condition("No detiene ni reinicia el plazo del SLA y no debe utilizarse como sustituto de la fecha de cierre "
                  "ni del momento actual.", 'calculation', formula_lines),
        condition("El SLA objetivo aplicable a cada prioridad corresponde a la tabla de niveles de servicio de esta "
                  "página.", 'calculation', threshold),
    ]
    # Revisión 16: tabla de niveles (fragment-2), clasificada explícitamente.
    items += [condition("El SLA depende de la prioridad asignada al caso.", 'branches', threshold),
              condition("Prioridad: HIGH SLA objetivo: 8 horas", 'branches', threshold)]
    items += [condition(quote, 'branches', [], "not_applicable") for quote in (
        "Prioridad: CRITICAL SLA objetivo: 2 horas", "Prioridad: MEDIUM SLA objetivo: 24 horas",
        "Prioridad: LOW SLA objetivo: 48 horas",
        "Los casos de prioridad CRITICAL deben recibir atención prioritaria y tienen un SLA objetivo de 2 horas.")]
    # El residuo (ELSE NULL) es la condición del aspecto default_behavior, que el revisor verifica.
    items.append(condition(MISSING_QUOTE, 'default_behavior', refs(sql, 10, 10, 'ELSE NULL')))
    items += [condition(MISSING_QUOTE, aspect, formula_lines)
              for aspect, (assessment, _) in (('missing_data', missing), ('inconsistent_data', inconsistent))
              if assessment == 'verified']
    return items


SLA_NON_CONDITIONS = ["Los casos que superan el tiempo objetivo deben identificarse como casos con SLA vencido "
                      "para facilitar su seguimiento.",
                      # Revisión 16: título e introducción de la tabla de niveles (fragment-2).
                      "Niveles de servicio Cobalto utiliza niveles de servicio para establecer el tiempo objetivo "
                      "de atención de las solicitudes."]


def reply(sql=REPAIRED, *, valid=False, errors=(), issues=(), preserved=False, entity='support.agents',
          branches='verified', missing=('rejected', 'missing_not_excluded'), inconsistent=('verified', None),
          doc_valid=True, documentary=True):
    review = {"valid": valid, "errors": list(errors), "issues": [dict(item) for item in issues],
              "grouping_kind": "entity",
              "entity_grouping_checks": [{"entity": entity, "identity_columns": ["support.cases.assigned_agent_id"],
                                          "identity_sql_lines": [], "preserved": preserved,
                                          "reason": "la partición visible depende del nombre (simulado)"}]}
    if documentary:
        review["documentary_applicability_checks"] = [{
            "key": "sla_rule", "valid": doc_valid, "reason": "simulado", "mode": "selection",
            "document_quotes": [RULE_QUOTE, "Prioridad: HIGH", "SLA objetivo: 8 horas"],
            "sql_lines": refs(sql, 7, 11, FORMULA), "applicability_columns": ["support.cases.priority"],
            "selection_criterion_keys": ["priority"],
            "formula_checks": [formula(sql, 'branches', branches, quote=RULE_QUOTE),
                               formula(sql, 'default_behavior', 'verified'),
                               formula(sql, 'missing_data', missing[0], missing[1]),
                               formula(sql, 'inconsistent_data', inconsistent[0], inconsistent[1])],
            "conditions": sla_conditions(sql, missing, inconsistent),
            "non_condition_quotes": SLA_NON_CONDITIONS}]
    else:
        review["documentary_rule_checks"] = []
    return review


def identity_issue(entity='support.agents'):
    return {"aspect": "identity_merge", "entity": entity, "reason": "homónimos fusionados (simulado)"}


def review_operation(test, review, sql=REPAIRED, scope=DOC_SCOPE):
    """(error o None, líneas registradas de contradicciones resueltas)."""
    # Revisión 13 (P2): citas documentales por referencia (soporte_citas_sql).
    review = with_document_refs(review, document_fragments(scope, DEPENDENCY))
    reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(
        side_effect=lambda **kwargs: SimpleNamespace(output_parsed=validating(kwargs['text_format'], kwargs).model_validate(review))))))
    log = io.StringIO()
    error = None
    with contextlib.redirect_stdout(log):
        try:
            vm.validate_sql_operation(reviewer, QUESTION, scope, SCHEMA, sql, [], 'cobalto',
                                      dependency_context=DEPENDENCY)
        except ValueError as exc:
            error = str(exc)
    resolved = [json.loads(line.split('] ', 1)[1]) for line in log.getvalue().splitlines()
                if line.startswith('[SQL OPERATION CONTRADICTION RESOLVED]')]
    return error, resolved


class FalseContradictionTests(unittest.TestCase):
    """Afirmaciones refutadas por una prueba: se resuelven y se registran."""

    def test_identity_and_missing_data_contradictions_are_resolved_with_their_proof(self):
        # Revisión 17: la identidad sigue refutándose con su prueba (Q2). La prueba Q4
        # de missing_data se retira con formula_checks (solo servía para ACEPTAR): el
        # rechazo de missing_data, conservado como unidad not_implemented, bloquea.
        error, resolved = review_operation(self, reply(issues=[identity_issue()]))
        self.assertIn('Condición documental no implementada para sla_rule', error)
        self.assertIn('missing_data simulado', error)
        self.assertEqual([(item['source'], item['aspect']) for item in resolved],
                         [('issues', 'identity_merge'), ('entity_grouping_checks', 'identity_merge')])
        identity = resolved[0]['proof']['group_by_key']
        self.assertEqual((identity['base_column'], identity['references'], identity['via']),
                         ('support.cases.assigned_agent_id', 'support.agents.agent_id',
                          'cases_with_sla.assigned_agent_id'))
        # El hecho de propagación sigue siendo el mismo (informativo para el revisor).
        propagation = operation_facts(REPAIRED, SCHEMA)['filter_contexts'][0]['null_propagation']
        self.assertEqual(propagation['branch_columns'], [['c.closed_at', 'c.created_at'], ['c.created_at']])
        self.assertEqual(propagation['branch_columns_used_elsewhere'], [])

    def test_identity_only_scope_without_documentary_criteria(self):
        error, resolved = review_operation(self, reply(documentary=False), scope=USER_SCOPE)
        self.assertIsNone(error)
        self.assertEqual([item['source'] for item in resolved], ['entity_grouping_checks'])

    def test_other_left_conjunct_does_not_break_the_missing_data_proof(self):
        # Revisión 17: sin Q4, el rechazo de missing_data no se refuta y bloquea.
        sql = with_where("WHERE cw.elapsed_hours > 8 AND COALESCE(cw.status, 'x') <> 'y'")
        error, resolved = review_operation(self, reply(sql), sql=sql)
        self.assertIn('missing_data simulado', error)
        self.assertNotIn('missing_data', [item['aspect'] for item in resolved])


class LegitimateRejectionTests(unittest.TestCase):
    """Rechazos que ninguna prueba refuta: siguen bloqueando."""

    def test_typed_shape_of_the_real_run_still_blocks(self):
        # Los defectos de la ejecución real, tipados: identidad (refutable),
        # orden (presentation, Q3 no implementado) e inconsistentes (Q5 no implementado).
        error, resolved = review_operation(self, reply(
            issues=[identity_issue(), {"aspect": "presentation", "entity": None, "reason": "orden por la etiqueta"}],
            inconsistent=('rejected', 'other')))
        self.assertIn('[presentation] orden por la etiqueta', error)
        self.assertIn('inconsistent_data simulado', error)
        self.assertNotIn('homónimos fusionados', error)
        self.assertIn('identity_merge', [item['aspect'] for item in resolved])

    def test_every_other_aspect_blocks_even_with_identity_proof(self):
        for aspect in ('requested_entity', 'output_fields', 'cardinality', 'selection', 'presentation',
                       'operation', 'schema', 'other'):
            with self.subTest(aspect):
                entity = 'support.agents' if aspect == 'requested_entity' else None
                error, _ = review_operation(self, reply(issues=[{"aspect": aspect, "entity": entity,
                                                                 "reason": "defecto simulado"}]))
                self.assertIn(f'[{aspect}', error)

    def test_identity_merge_without_a_matching_proof_blocks(self):
        grouped_by_name = REPAIRED.replace('GROUP BY cw.assigned_agent_id, a.agent_name', 'GROUP BY a.agent_name')
        distinct = REPAIRED.replace('SELECT\n  CASE\n    WHEN cw', 'SELECT DISTINCT\n  CASE\n    WHEN cw')
        cases = {
            'otra_entidad': (REPAIRED, reply(documentary=False, issues=[identity_issue('support.customers')],
                                             preserved=True), '[identity_merge support.customers]'),
            'sin_entidad': (REPAIRED, reply(documentary=False, issues=[identity_issue(None)], preserved=True),
                            '[identity_merge]'),
            'solo_nombre': (grouped_by_name, reply(grouped_by_name, documentary=False),
                            'Agrupación sin identidad preservada para support.agents'),
            'distinct_principal': (distinct, reply(distinct, documentary=False),
                                   'Agrupación sin identidad preservada para support.agents'),
            'entidad_del_check_distinta': (REPAIRED, reply(documentary=False, entity='support.customers'),
                                           'Agrupación sin identidad preservada para support.customers'),
        }
        for name, (sql, review, expected) in cases.items():
            with self.subTest(name):
                # preserved=True sin evidencia también bloquea: se comprueba solo el mensaje esperado.
                error, _ = review_operation(self, review, sql=sql, scope=USER_SCOPE)
                self.assertIn(expected, error)
        self.assertEqual(operation_facts(distinct, SCHEMA)['grouping_identity']['output_dedup'], ['distinct'])

    def test_untyped_errors_and_unexplained_rejection_block(self):
        error, _ = review_operation(self, reply(errors=['defecto sin tipar'], missing=('verified', None)))
        self.assertIn('defecto sin tipar', error)
        error, _ = review_operation(self, reply(documentary=False, preserved=True), scope=USER_SCOPE)
        self.assertIsNotNone(error)  # preserved=True sin evidencia de identidad
        bare = reply(documentary=False)
        bare['entity_grouping_checks'] = []
        bare['grouping_kind'] = 'none'
        error, resolved = review_operation(self, bare, scope=USER_SCOPE)
        self.assertEqual((error, resolved), ('Operación SQL rechazada: Operación no validada.', []))

    def test_missing_data_claims_other_than_the_proven_one_block(self):
        for claim in ('treatment_differs', 'other', None):
            with self.subTest(claim=claim):
                error, resolved = review_operation(self, reply(missing=('rejected', claim)))
                self.assertIn('missing_data simulado', error)
                self.assertNotIn('missing_data', [item['aspect'] for item in resolved])

    def test_missing_data_needs_branches_verified_by_the_reviewer(self):
        error, _ = review_operation(self, reply(branches='not_applicable'))
        self.assertIn('missing_data simulado', error)

    def test_missing_data_blocks_when_propagation_is_not_proven(self):
        subquery = ("WHERE cw.elapsed_hours > 8 AND cw.case_id IN (SELECT x.case_id FROM support.cases x "
                    "WHERE COALESCE(x.closed_at, CURRENT_TIMESTAMP) > x.created_at)")
        for name, where in {
            'coalesce_en_el_uso': 'WHERE COALESCE(cw.elapsed_hours, 9) > 8',
            'negacion': 'WHERE NOT cw.elapsed_hours <= 8',
            'or': 'WHERE cw.elapsed_hours > 8 OR cw.case_id = 1',
            'columna_usada_en_otra_condicion': subquery,
        }.items():
            with self.subTest(name):
                sql = with_where(where)
                error, resolved = review_operation(self, reply(sql), sql=sql)
                self.assertIn('missing_data simulado', error)
                self.assertNotIn('missing_data', [item['aspect'] for item in resolved])

    def test_inconsistent_data_rejection_always_blocks(self):
        for claim in ('missing_not_excluded', 'treatment_differs', 'other', None):
            with self.subTest(claim=claim):
                error, _ = review_operation(self, reply(missing=('verified', None),
                                                        inconsistent=('rejected', claim)))
                self.assertIn('inconsistent_data simulado', error)

    def test_rejected_documentary_applicability_still_blocks(self):
        error, resolved = review_operation(self, reply(doc_valid=False))
        self.assertIn('Aplicabilidad documental rechazada', error)


INLINE_BASE = ("SELECT COUNT(*) FROM support.cases c WHERE c.priority = 'HIGH' AND {use}")
BRANCH = "CASE WHEN c.status = 'CLOSED' THEN {branch} ELSE NULL END"
STRICT = "EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0"


def propagation(sql):
    contexts = operation_facts(sql, SCHEMA)['filter_contexts']
    return contexts, [entry['null_propagation'] for entry in contexts]


class NullPropagationFactsTests(unittest.TestCase):
    """Q4: solo la propagación de NULL en el subconjunto soportado."""

    def test_supported_forms_are_verified(self):
        for name, sql in {
            'candidato_reparado': REPAIRED,
            'en_linea_con_parentesis': INLINE_BASE.format(use='(' + BRANCH.format(branch=STRICT) + ') > 8'),
            'constante_a_la_izquierda': INLINE_BASE.format(use='8 < ' + BRANCH.format(branch=STRICT)),
            'sin_else': INLINE_BASE.format(use=BRANCH.format(branch=STRICT).replace(' ELSE NULL', '') + ' >= 8'),
        }.items():
            with self.subTest(name):
                _, [item] = propagation(sql)
                self.assertEqual(item['status'], 'verified', item)

    def test_unsupported_forms_are_unknown(self):
        cte = REPAIRED.replace(WHERE_LINE, '{where}\n')
        for name, sql in {
            'coalesce_en_rama': INLINE_BASE.format(use=BRANCH.format(
                branch='EXTRACT(EPOCH FROM (COALESCE(c.closed_at, CURRENT_TIMESTAMP) - c.created_at))') + ' > 8'),
            'funcion': INLINE_BASE.format(use=BRANCH.format(branch="date_part('epoch', c.closed_at)") + ' > 8'),
            'intervalo': INLINE_BASE.format(use=BRANCH.format(branch="c.created_at + INTERVAL '8 hours'") + ' > 8'),
            'columna_sin_calificar': INLINE_BASE.format(use=BRANCH.format(branch='closed_at') + ' > 8'),
            'case_anidado': INLINE_BASE.format(use=BRANCH.format(
                branch='CASE WHEN c.closed_at IS NULL THEN 9 ELSE 1 END') + ' > 8'),
            'residuo_false': INLINE_BASE.format(use=BRANCH.format(branch=STRICT).replace('ELSE NULL', 'ELSE FALSE')),
            'comparacion_con_columna': INLINE_BASE.format(use=BRANCH.format(branch=STRICT) + ' > c.case_id'),
            'numero_negativo': INLINE_BASE.format(use=BRANCH.format(branch=STRICT) + ' > -8'),
            'is_null': cte.format(where='WHERE cw.elapsed_hours IS NULL'),
            'negacion': cte.format(where='WHERE NOT cw.elapsed_hours > 8'),
            'or': cte.format(where='WHERE cw.elapsed_hours > 8 OR cw.case_id = 1'),
            'proyectado_y_filtrado': cte.replace('COUNT(*) AS case_count', 'MAX(cw.elapsed_hours) AS h')
                                        .format(where=WHERE_LINE.strip()),
            'alias_de_otra_relacion': cte.format(where='WHERE a.elapsed_hours > 8'),
        }.items():
            with self.subTest(name):
                _, items = propagation(sql)
                self.assertTrue(items, name)
                self.assertTrue(all(item['status'] == 'unknown' and item['reason'] for item in items), items)

    def test_non_null_residual_is_not_a_filter_context(self):
        sql = INLINE_BASE.format(use=BRANCH.format(branch=STRICT).replace('ELSE NULL', 'ELSE 0') + ' > 8')
        self.assertEqual(propagation(sql)[0], [])

    def test_column_used_elsewhere_is_reported(self):
        sql = with_where("WHERE cw.elapsed_hours > 8 AND cw.case_id IN (SELECT x.case_id FROM support.cases x "
                         "WHERE COALESCE(x.closed_at, CURRENT_TIMESTAMP) > x.created_at)")
        _, [item] = propagation(sql)
        self.assertEqual((item['status'], item['branch_columns_used_elsewhere']),
                         ('verified', ['closed_at', 'created_at']))


DATES = """
CREATE TABLE support.agents(agent_id INTEGER PRIMARY KEY, agent_name TEXT);
CREATE TABLE support.cases(case_id INTEGER PRIMARY KEY, assigned_agent_id INTEGER, priority TEXT, status TEXT,
                           created_at TEXT, closed_at TEXT);
INSERT INTO support.agents VALUES (1, 'Ana');
INSERT INTO support.cases VALUES
 (1, 1, 'HIGH', 'CLOSED', '2026-10-29 00:00:00', NULL),
 (2, 1, 'HIGH', 'CLOSED', NULL, '2026-10-29 10:00:00'),
 (3, 1, 'HIGH', 'OPEN', NULL, NULL),
 (4, 1, 'HIGH', 'CLOSED', '2026-10-29 10:00:00', '2026-10-30 10:00:00'),
 (5, 1, 'HIGH', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 10:00:00'),
 (6, 1, 'HIGH', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 08:00:00');
"""


def dates_sqlite(sql):
    # Segundos enteros: julianday en coma flotante falla en el umbral exacto.
    sql = re.sub(r"EXTRACT\(EPOCH FROM \((.+?) - (\S+?)\)\)",
                 r"((CAST(strftime('%s', \1) AS INTEGER) - CAST(strftime('%s', \2) AS INTEGER)) * 1.0)", sql)
    return sql.replace('CURRENT_TIMESTAMP', "'2026-10-29 12:00:00'").replace(' NULLS FIRST', '').rstrip(';')


class NullPropagationDataTests(unittest.TestCase):
    """Con datos: qué acredita null_propagation y qué no."""

    def counted(self, sql):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute("ATTACH DATABASE ':memory:' AS support")
        db.executescript(DATES)
        body = sql.split('SELECT\n  CASE\n    WHEN cw', 1)[0]
        where = re.search(r'\nWHERE (.*)\n', sql).group(1)
        return {row[0] for row in db.execute(dates_sqlite(
            body + 'SELECT cw.case_id FROM cases_with_sla cw WHERE ' + where))}

    def test_verified_propagation_excludes_missing_dates(self):
        self.assertEqual(propagation(REPAIRED)[1][0]['status'], 'verified')
        counted = self.counted(REPAIRED)
        self.assertFalse(counted & {1, 2, 3})  # fechas ausentes
        self.assertEqual(counted, {4, 5})  # 6: exactamente 8 h no incumple

    def test_unproven_variant_counts_a_missing_closing_date(self):
        variant = REPAIRED.replace('EXTRACT(EPOCH FROM (c.closed_at - c.created_at))',
                                   'EXTRACT(EPOCH FROM (COALESCE(c.closed_at, CURRENT_TIMESTAMP) - c.created_at))')
        self.assertEqual(propagation(variant)[1][0]['status'], 'unknown')
        self.assertIn(1, self.counted(variant))  # el cierre ausente se cuenta como incumplido

    def test_propagation_says_nothing_about_inconsistent_dates(self):
        # Caso 4: cierre posterior al momento de la consulta. La documentación no
        # define si es inconsistente; la prueba de NULL no lo cubre y se cuenta.
        self.assertIn(4, self.counted(REPAIRED))


class OperationIssueContractTests(unittest.TestCase):
    """El contrato tipado llega al revisor."""

    def test_schema_and_prompt(self):
        schema = json.dumps(vm.SQLOperationReview.model_json_schema())
        for value in ('issues', 'identity_merge', 'requested_entity', 'presentation'):
            self.assertIn(value, schema)
        # Revisión 17: los claim de formula_checks se retiran con ellos.
        self.assertNotIn('missing_not_excluded', schema)
        prompt = vm.OPERATION_REVIEW_PROMPT
        self.assertIn('identity_merge\nes solo la afirmación', prompt)
        # Batería r18: errors ya no forma parte del esquema del modelo (lo rellena el backend); los defectos van en issues.
        self.assertIn('issues contiene exclusivamente incumplimientos', prompt)
        self.assertNotIn('"errors"', json.dumps(vm.SQLOperationReview.model_json_schema()['properties']))
        captured = {}

        def parse(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output_parsed=None)
        reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(
            parse=Mock(side_effect=parse))))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            vm.validate_sql_operation(reviewer, QUESTION, DOC_SCOPE, SCHEMA, REPAIRED, [], 'cobalto',
                                      dependency_context=DEPENDENCY)
        developer = next(item['content'] for item in captured['input'] if item['role'] == 'developer')
        self.assertIn('null_propagation tiene status=verified', CHECK_PROMPT_R18)
        # Revisión 17: misma advertencia, reformulada en la pauta por unidad.
        self.assertIn('eso no acredita los datos inconsistentes', CHECK_PROMPT_R18)
        self.assertIn('claim', json.dumps(captured['text_format'].model_json_schema()))


if __name__ == '__main__':
    unittest.main(verbosity=2)
