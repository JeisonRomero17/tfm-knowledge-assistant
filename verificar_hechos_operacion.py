"""Regresión acumulada: hechos deterministas para la revisión de operación (E6, revisión 11).

Validación real 16d17b837188: la revisión de operación rechazó un candidato
correcto para la operación con falsos positivos (identidad a través de un CTE,
un orden no pedido, y fechas ausentes o inconsistentes en un conteo con filtro
positivo). Análisis: docs/revisiones/ETIQUETAS_SALIDA/revision_10/.

Corrección (P1–P3): el backend calcula hechos deterministas y los añade al
contrato de la revisión de operación (verified_facts). No deciden ni anulan al
revisor: un preserved=false o un aspecto rejected siguen rechazando.
- P1 grouping_identity: linaje por proyecciones directas hasta la FK
  autorizada y cardinalidad de cada JOIN; lo no soportado es unknown.
- P2 ordering_context: ORDER BY solo de presentación frente a cláusulas que
  seleccionan filas según el orden.
- P3 filter_contexts: equivalencia FALSE/NULL solo en filtro positivo
  (WHERE expr o WHERE expr IS TRUE como conjunción).

Las pruebas con revisores simulados no demuestran que el LLM real cambie su
juicio: solo que recibe los hechos y que el backend no anula su rechazo.

Real: sql_operation_facts_service, validate_sql_operation. Simulado: revisor
LLM. SQLite para la semántica (solo se traduce la aritmética de fechas).
"""
from verificar_revision_predicados_sla import *
import re
import sqlite3
from pathlib import Path
from backend.app.services.sql_operation_facts_service import operation_facts
from soporte_citas_sql import request_fragments, with_document_refs
from soporte_citas_sql import validating, with_unit_classification  # revisión 16 (M16)
from backend.app.services.documentary_rule_check_service import CHECK_PROMPT as CHECK_PROMPT_R18  # revisión 18
import soporte_citas_sql as SOPORTE_R18  # revisión 18: fragmentos y respuesta que recibe la comprobación

RECORD = json.loads(Path('docs/revisiones/ETIQUETAS_SALIDA/revision_10/herramientas/registro_16d17b837188.json')
                    .read_text(encoding='utf-8'))
CAND_A, CAND_B = RECORD['candidate_1'], RECORD['candidate_2']
FACT_SCHEMA = copy.deepcopy(RECORD['schema'])
FACT_SCHEMA['tables'] += [
    {'qualified_name': 'support.case_events', 'columns': [{'name': 'event_id', 'type': 'integer'},
                                                          {'name': 'case_id', 'type': 'integer'}],
     'foreign_keys': [{'column': 'case_id', 'references': 'support.cases.case_id'}]},
    {'qualified_name': 'support.audit', 'columns': [{'name': 'audit_id', 'type': 'integer'},
                                                    {'name': 'assigned_agent_id', 'type': 'integer'}],
     'foreign_keys': []}]
NOW = '2026-10-29 12:00:00'
DATA = """
CREATE TABLE support.agents(agent_id INTEGER PRIMARY KEY, agent_name TEXT NOT NULL);
CREATE TABLE support.cases(case_id INTEGER PRIMARY KEY, assigned_agent_id INTEGER, priority TEXT,
                           status TEXT, created_at TEXT, closed_at TEXT);
CREATE TABLE support.case_events(event_id INTEGER PRIMARY KEY, case_id INTEGER);
INSERT INTO support.agents VALUES (1,'Ana'),(2,'Ana'),(3,'Sin asignar'),(4,'Luis');
INSERT INTO support.cases VALUES
 (1, 1, 'HIGH', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 10:00:00'),
 (2, 2, 'HIGH', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 09:00:00'),
 (3, 2, 'HIGH', 'OPEN', '2026-10-28 00:00:00', NULL),
 (4, NULL, 'HIGH', 'IN_PROGRESS', '2026-10-28 00:00:00', NULL),
 (5, 3, 'HIGH', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 09:00:00'),
 (6, 4, 'HIGH', 'CLOSED', '2026-10-29 00:00:00', NULL),
 (7, 4, 'HIGH', 'CLOSED', '2026-10-29 10:00:00', '2026-10-29 01:00:00'),
 (8, 4, 'HIGH', 'RESOLVED', '2026-10-28 00:00:00', NULL),
 (9, 4, 'HIGH', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 08:00:00'),
 (10, 1, 'MEDIUM', 'CLOSED', '2026-10-28 00:00:00', '2026-10-29 00:00:00'),
 (11, 4, 'HIGH', 'OPEN', '2026-10-29 11:00:00', NULL);
INSERT INTO support.case_events VALUES (1, 1), (2, 1), (3, 3), (4, 3);
"""
# Regla documental escrita a mano: True incumple, False cumple, None indeterminado.
RULE = {1: True, 2: True, 3: True, 4: True, 5: True, 6: None, 7: None, 8: None, 9: False, 11: False}
REFERENCE = {1: 1, 2: 2, 3: 1, None: 1}


def sqlite_db(test):
    db = sqlite3.connect(':memory:')
    test.addCleanup(db.close)
    db.execute("ATTACH DATABASE ':memory:' AS support")
    db.executescript(DATA)
    return db


def to_sqlite(sql):
    sql = re.sub(r"(\w+\.\w+)\s*\+\s*INTERVAL '8 hours'", r"datetime(\1, '+8 hours')", sql)
    return sql.replace('CURRENT_TIMESTAMP', f"'{NOW}'").replace(' NULLS FIRST', '')


def by_key(test, sql, key):
    keyed = sql.replace('SELECT\n  CASE', f'SELECT\n  {key} AS agent_key,\n  CASE', 1)
    return {row[0]: row[2] for row in sqlite_db(test).execute(to_sqlite(keyed)).fetchall()}


def facts(sql, schema=FACT_SCHEMA):
    return operation_facts(sql, schema)


BASE_GROUP = ("SELECT a.agent_name, COUNT(*) AS n FROM support.cases c "
              "LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id")


class GroupingIdentityFactsTests(unittest.TestCase):
    """P1: linaje por proyecciones directas, relación autorizada y cardinalidad."""

    def test_recorded_candidate_key_through_cte(self):
        identity = facts(CAND_B)['grouping_identity']
        self.assertEqual(identity['status'], 'verified')
        key = identity['group_by'][0]
        self.assertEqual((key['via'], key['base_column'], key['references'], key['entity']),
                         ('overdue_cases.assigned_agent_id', 'support.cases.assigned_agent_id',
                          'support.agents.agent_id', 'support.agents'))
        self.assertEqual(identity['joins'], [{'alias': 'a', 'relation': 'support.agents', 'kind': 'left join',
                                              'cardinality': 'to_one', 'keeps_unmatched_in_join': True,
                                              'keeps_unmatched_in_result': True}])
        self.assertIs(identity['joins_multiply_rows'], False)

    def test_direct_key(self):
        identity = facts(CAND_A)['grouping_identity']
        self.assertEqual(identity['status'], 'verified')
        self.assertNotIn('via', identity['group_by'][0])

    def test_unproven_lineage_is_unknown(self):
        cte = "WITH x AS (SELECT {cols} FROM {source}) SELECT COUNT(*) FROM x LEFT JOIN support.agents a ON a.agent_id = x.assigned_agent_id GROUP BY x.assigned_agent_id"
        cases = {
            'solo_nombre': BASE_GROUP + ' GROUP BY a.agent_name',
            'clave_transformada': cte.format(cols='COALESCE(c.assigned_agent_id, 0) AS assigned_agent_id',
                                             source='support.cases c'),
            'cte_con_join': cte.format(cols='c.assigned_agent_id',
                                       source='support.cases c JOIN support.case_events e ON e.case_id = c.case_id'),
            'columna_homonima_sin_fk': cte.format(cols='u.assigned_agent_id', source='support.audit u'),
            'agregado_en_cte': ("WITH x AS (SELECT c.assigned_agent_id FROM support.cases c GROUP BY c.assigned_agent_id) "
                                "SELECT COUNT(*) FROM x GROUP BY x.assigned_agent_id"),
        }
        for name, sql in cases.items():
            with self.subTest(name):
                self.assertEqual(facts(sql)['grouping_identity']['status'], 'unknown')
        for name, sql in {
            'subconsulta': 'SELECT COUNT(*) FROM (SELECT * FROM support.cases) c GROUP BY c.assigned_agent_id',
            'comas': 'SELECT COUNT(*) FROM support.cases c, support.agents a GROUP BY c.assigned_agent_id',
            'tabla_no_autorizada': 'SELECT COUNT(*) FROM public.otra c GROUP BY c.assigned_agent_id',
        }.items():
            with self.subTest(name):
                identity = facts(sql)['grouping_identity']
                self.assertEqual(identity['status'], 'unknown')
                self.assertIn('reason', identity)

    def test_join_cardinality(self):
        cases = {
            'a_uno': (BASE_GROUP + ' GROUP BY c.assigned_agent_id', 'to_one', False),
            'a_muchos': ("SELECT c.assigned_agent_id, COUNT(*) FROM support.cases c "
                         "LEFT JOIN support.case_events e ON e.case_id = c.case_id GROUP BY c.assigned_agent_id",
                         'to_many', True),
            'on_compuesto': (BASE_GROUP.replace('= c.assigned_agent_id', '= c.assigned_agent_id AND a.agent_id > 0')
                             + ' GROUP BY c.assigned_agent_id', 'unknown', None),
            'otra_columna': (BASE_GROUP.replace('= c.assigned_agent_id', '= c.case_id')
                             + ' GROUP BY c.assigned_agent_id', 'unknown', None),
        }
        for name, (sql, cardinality, multiplies) in cases.items():
            with self.subTest(name):
                identity = facts(sql)['grouping_identity']
                self.assertEqual(identity['joins'][0]['cardinality'], cardinality)
                self.assertIs(identity['joins_multiply_rows'], multiplies)

    def test_to_many_join_really_duplicates_counts(self):
        sql = ("SELECT c.assigned_agent_id, COUNT(*) FROM support.cases c "
               "LEFT JOIN support.case_events e ON e.case_id = c.case_id "
               "WHERE c.case_id IN (1, 3) GROUP BY c.assigned_agent_id")
        rows = dict(sqlite_db(self).execute(sql).fetchall())
        self.assertEqual(rows, {1: 2, 2: 2})  # sin el JOIN serían 1 y 1
        self.assertIs(facts(sql)['grouping_identity']['joins_multiply_rows'], True)

    def test_inner_join_drops_cases_without_agent(self):
        inner = CAND_B.replace('LEFT JOIN support.agents a', 'JOIN support.agents a')
        join = facts(inner)['grouping_identity']['joins'][0]
        self.assertEqual((join['keeps_unmatched_in_join'], join['keeps_unmatched_in_result']), (False, False))
        self.assertNotIn(None, by_key(self, inner, 'oc.assigned_agent_id'))
        self.assertIn(None, by_key(self, CAND_B, 'oc.assigned_agent_id'))

    def test_homonyms_and_agent_named_sin_asignar_stay_apart(self):
        for sql, key in ((CAND_A, 'c.assigned_agent_id'), (CAND_B, 'oc.assigned_agent_id')):
            with self.subTest(key=key):
                self.assertEqual(by_key(self, sql, key), REFERENCE)
        labels = [row[0] for row in sqlite_db(self).execute(to_sqlite(CAND_B)).fetchall()]
        self.assertEqual(sorted(labels), ['Ana', 'Ana', 'Sin asignar', 'Sin asignar'])

    def test_reviewer_rejection_is_not_overridden(self):
        recorded = RECORD['operation_review_2']
        captured = {}

        def parse(**kwargs):
            captured['input'] = kwargs['input']
            # Revisión 13 (P2): las citas registradas se traducen a referencias
            # sobre los fragmentos recibidos (soporte_citas_sql).
            captured['parsed'] = validating(kwargs['text_format'], kwargs).model_validate(
                with_document_refs(recorded, request_fragments(kwargs)))
            return SimpleNamespace(output_parsed=captured['parsed'])
        reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(
            parse=Mock(side_effect=parse))))
        # Revisión 12 (Q2): la prueba de identidad refuta solo preserved=false de
        # support.agents; los errores sin tipar y los aspectos de fechas siguen
        # bloqueando, así que el candidato se sigue rechazando.
        log = io.StringIO()
        with contextlib.redirect_stdout(log), self.assertRaises(ValueError) as raised:
            vm.validate_sql_operation(reviewer, RECORD['question'], RECORD['scope'], RECORD['schema'], CAND_B,
                                      [], 'cobalto', dependency_context=RECORD['dependency_context'])
        message = str(raised.exception)
        self.assertIn(recorded['errors'][0], message)
        # Revisión 17: los aspectos rechazados de este registro se conservan, con la
        # migración M17, como unidades not_implemented con el motivo grabado: el
        # rechazo (erróneo o no) del revisor no se convierte en aceptación.
        self.assertIn('Condición documental no implementada para sla_rule', message)
        rejected = [check for item in recorded['documentary_applicability_checks']
                    for check in item['formula_checks'] if check['assessment'] == 'rejected']
        self.assertEqual({check['aspect'] for check in rejected}, {'missing_data', 'inconsistent_data'})
        # Cada motivo grabado sigue en la salida migrada que recibe el backend.
        # Revisión 18: la parte documental la recibe la comprobación por regla (M18), no la operación.
        reasons = json.dumps(SOPORTE_R18._M18['operation_reply'], ensure_ascii=False)
        for check in rejected:
            self.assertIn(check['reason'], reasons)
        self.assertNotIn('Agrupación sin identidad preservada', message)
        self.assertIn('[SQL OPERATION CONTRADICTION RESOLVED]', log.getvalue())
        developer = next(item['content'] for item in captured['input'] if item['role'] == 'developer')
        contract = json.loads(developer[developer.index('{"domain_entity_binding"'):])
        self.assertEqual(contract['verified_facts']['grouping_identity']['status'], 'verified')


UNMATCHED = ("SELECT c.assigned_agent_id, COUNT(*) FROM support.cases c "
             "LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id{where} GROUP BY c.assigned_agent_id")


class UnmatchedRowsFactsTests(unittest.TestCase):
    """Preservación de las filas sin relación: en el JOIN y en el resultado.

    El hecho del resultado se contrasta con SQLite: el caso sin agente
    (assigned_agent_id NULL) debe llegar, o no, al resultado.
    """

    def check(self, sql, in_result, sqlite_sql=None):
        join = facts(sql)['grouping_identity']['joins'][0]
        self.assertTrue(join['keeps_unmatched_in_join'])
        self.assertIs(join['keeps_unmatched_in_result'], in_result)
        if in_result is not None:
            keys = {row[0] for row in sqlite_db(self).execute(to_sqlite(sqlite_sql or sql)).fetchall()}
            self.assertEqual(None in keys, in_result)

    def test_left_join_without_later_filter_keeps_them(self):
        self.check(UNMATCHED.format(where=''), True)

    def test_where_on_the_right_table_removes_them(self):
        for where in (" WHERE a.agent_name <> 'x'", ' WHERE a.agent_id IS NOT NULL',
                      " WHERE c.priority = 'HIGH' AND a.agent_name = 'Ana'"):
            with self.subTest(where=where):
                self.check(UNMATCHED.format(where=where), False)

    def test_null_permitting_condition_keeps_them(self):
        for where in (" WHERE (a.agent_name <> 'x' OR a.agent_id IS NULL)",
                      " WHERE c.priority = 'HIGH' AND (a.agent_name = 'Ana' OR a.agent_id IS NULL)",
                      " WHERE c.priority = 'HIGH'"):
            with self.subTest(where=where):
                self.check(UNMATCHED.format(where=where), True)

    def test_recorded_repaired_candidate_filter_on_is_overdue(self):
        # El filtro solo usa oc.is_overdue (lado izquierdo): no elimina las filas sin agente.
        self.check(CAND_B, True, CAND_B.replace('SELECT\n  CASE', 'SELECT\n  oc.assigned_agent_id,\n  CASE', 1))

    def test_unsupported_forms_are_unknown(self):
        for name, sql in {
            'coalesce': UNMATCHED.format(where=" WHERE COALESCE(a.agent_name, '') <> 'x'"),
            'or_al_nivel_del_where': UNMATCHED.format(where=" WHERE c.priority = 'HIGH' OR a.agent_name = 'x'"),
            'subconsulta': UNMATCHED.format(where=' WHERE EXISTS (SELECT 1 FROM support.audit u '
                                                  'WHERE u.assigned_agent_id = a.agent_id)'),
            'limit': UNMATCHED.format(where='') + ' LIMIT 3',
            'having': UNMATCHED.format(where='') + ' HAVING COUNT(*) > 1',
        }.items():
            with self.subTest(name):
                self.check(sql, None)

    def test_later_inner_join_on_the_alias_removes_them(self):
        sql = UNMATCHED.format(where='').replace(
            ' GROUP BY', ' JOIN support.audit u ON u.assigned_agent_id = a.agent_id GROUP BY')
        join = facts(sql)['grouping_identity']['joins'][0]
        self.assertEqual((join['keeps_unmatched_in_join'], join['keeps_unmatched_in_result']), (True, False))

    def later_join_keys(self, on):
        """Hecho y claves reales con una unión interna posterior sobre support.audit."""
        sql = UNMATCHED.format(where='').replace(' GROUP BY', f' JOIN support.audit u ON {on} GROUP BY')
        db = sqlite_db(self)
        db.executescript("CREATE TABLE support.audit(audit_id INTEGER PRIMARY KEY, assigned_agent_id INTEGER);"
                         "INSERT INTO support.audit VALUES (1, 1), (2, 4);")
        keys = {row[0] for row in db.execute(sql).fetchall()}
        return facts(sql)['grouping_identity']['joins'][0]['keeps_unmatched_in_result'], keys

    def test_later_inner_join_with_or_is_null_is_not_proven(self):
        # Contraejemplo: el OR deja pasar las filas sin agente por la unión interna.
        fact, keys = self.later_join_keys('u.assigned_agent_id = a.agent_id OR a.agent_id IS NULL')
        self.assertIsNone(fact)
        self.assertIn(None, keys)

    def test_later_inner_join_simple_equality_removes_them(self):
        fact, keys = self.later_join_keys('u.assigned_agent_id = a.agent_id')
        self.assertIs(fact, False)
        self.assertNotIn(None, keys)
        self.assertEqual(keys, {1, 4})

    def test_reviewer_description_separates_both_guarantees(self):
        prompt = vm.OPERATION_REVIEW_PROMPT
        self.assertIn('keeps_unmatched_in_join\nindica solo que la operación JOIN (LEFT)', prompt)
        self.assertIn('keeps_unmatched_in_result, que siguen en el resultado final', prompt)
        self.assertIn('true acredita solo que no se eliminan por carecer\nde relación', prompt)
        self.assertIn('no que sobrevivan a cualquier filtro', prompt)
        self.assertNotIn('keeps_unmatched_rows', prompt)


ORDERED = BASE_GROUP + ' GROUP BY c.assigned_agent_id, a.agent_name ORDER BY a.agent_name'


class OrderingFactsTests(unittest.TestCase):
    """P2: agrupar no es ordenar; el orden con LIMIT selecciona filas."""

    def test_presentation_only_and_row_selecting_clauses(self):
        self.assertTrue(facts(CAND_B)['ordering_context']['presentation_only'])
        for name, sql in {
            'limit': ORDERED + ' LIMIT 1',
            'offset': ORDERED + ' OFFSET 1',
            'fetch': ORDERED + ' FETCH FIRST 1 ROWS ONLY',
            'distinct_on': ORDERED.replace('SELECT a.agent_name', 'SELECT DISTINCT ON (a.agent_name) a.agent_name'),
            'limit_anidado': 'WITH t AS (SELECT * FROM support.cases c ORDER BY c.created_at LIMIT 3) '
                             'SELECT COUNT(*) FROM t c ORDER BY 1',
        }.items():
            with self.subTest(name):
                context = facts(sql)['ordering_context']
                self.assertFalse(context['presentation_only'])
                self.assertTrue(context['row_selecting_clauses'])
        without = facts(BASE_GROUP + ' GROUP BY c.assigned_agent_id')['ordering_context']
        self.assertEqual((without['order_by'], without['presentation_only']), (False, False))

    def test_order_changes_selected_rows_only_with_limit(self):
        db = sqlite_db(self)
        base = 'SELECT c.case_id FROM support.cases c WHERE c.priority = \'HIGH\' ORDER BY c.created_at {d}'
        self.assertEqual(sorted(db.execute(base.format(d='ASC')).fetchall()),
                         sorted(db.execute(base.format(d='DESC')).fetchall()))
        self.assertNotEqual(db.execute(base.format(d='ASC') + ' LIMIT 1').fetchall(),
                            db.execute(base.format(d='DESC') + ' LIMIT 1').fetchall())


FLAG = ("WITH f AS (SELECT c.case_id, c.assigned_agent_id, CASE WHEN c.status = 'CLOSED' "
        "THEN c.closed_at > c.created_at + INTERVAL '8 hours' WHEN c.status IN ('OPEN', 'IN_PROGRESS') "
        "THEN CURRENT_TIMESTAMP > c.created_at + INTERVAL '8 hours' ELSE FALSE END AS is_overdue "
        "FROM support.cases c WHERE c.priority = 'HIGH') ")
INLINE = ("SELECT COUNT(*) FROM support.cases c WHERE c.priority = 'HIGH' AND {expr}")
CASE_INLINE = ("CASE WHEN c.status = 'CLOSED' THEN c.closed_at > c.created_at + INTERVAL '8 hours' "
               "ELSE FALSE END")


class FilterContextFactsTests(unittest.TestCase):
    """P3: FALSE y NULL solo equivalen en un filtro positivo."""

    def context(self, sql):
        entries = facts(sql)['filter_contexts']
        self.assertEqual(len(entries), 1, entries)
        return entries[0]['context']

    def test_contexts(self):
        cases = {
            'candidato_registrado': (CAND_B, 'positive_filter'),
            'is_true': (FLAG + 'SELECT COUNT(*) FROM f WHERE f.is_overdue IS TRUE', 'positive_filter'),
            'conjuncion': (FLAG + "SELECT COUNT(*) FROM f WHERE f.case_id > 0 AND f.is_overdue", 'positive_filter'),
            'not': (FLAG + 'SELECT COUNT(*) FROM f WHERE NOT f.is_overdue', 'other'),
            'is_not_false': (FLAG + 'SELECT COUNT(*) FROM f WHERE f.is_overdue IS NOT FALSE', 'other'),
            'is_false': (FLAG + 'SELECT COUNT(*) FROM f WHERE f.is_overdue IS FALSE', 'other'),
            'or': (FLAG + 'SELECT COUNT(*) FROM f WHERE f.is_overdue OR f.case_id = 1', 'other'),
            'proyeccion': (FLAG + 'SELECT f.case_id, f.is_overdue FROM f', 'other'),
            'filtro_y_proyeccion': (FLAG + 'SELECT f.is_overdue FROM f WHERE f.is_overdue', 'other'),
            'clasificacion': (FLAG + 'SELECT SUM(CASE WHEN f.is_overdue THEN 1 ELSE 0 END) FROM f', 'other'),
            'sin_uso': (FLAG + 'SELECT COUNT(*) FROM f', 'other'),
            'en_linea': (INLINE.format(expr=CASE_INLINE), 'positive_filter'),
            'en_linea_negado': (INLINE.format(expr='NOT (' + CASE_INLINE + ')'), 'other'),
        }
        for name, (sql, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.context(sql), expected)

    def flags(self):
        return dict(sqlite_db(self).execute(to_sqlite(FLAG + 'SELECT f.case_id, f.is_overdue FROM f')).fetchall())

    def test_positive_filter_equals_the_rule_with_missing_inconsistent_threshold_and_unruled(self):
        counted = {row[0] for row in sqlite_db(self).execute(
            to_sqlite(FLAG + 'SELECT f.case_id FROM f WHERE f.is_overdue')).fetchall()}
        self.assertEqual(counted, {case for case, verdict in RULE.items() if verdict is True})
        # Ningún caso indeterminado da TRUE.
        flags = self.flags()
        self.assertTrue(all(flags[case] != 1 for case, verdict in RULE.items() if verdict is None))
        self.assertEqual((flags[6], flags[7], flags[8], flags[9]), (None, 0, 0, 0))

    def test_negation_and_classification_count_undetermined_as_compliant(self):
        db = sqlite_db(self)
        complies = {row[0] for row in db.execute(
            to_sqlite(FLAG + 'SELECT f.case_id FROM f WHERE NOT f.is_overdue')).fetchall()}
        self.assertEqual(complies & {case for case, verdict in RULE.items() if verdict is None}, {7, 8})
        self.assertNotEqual(complies, {case for case, verdict in RULE.items() if verdict is False})

    def test_a_predicate_where_inconsistent_dates_give_true_is_detected_by_the_rule(self):
        # Contraejemplo: una duración absoluta cuenta como incumplido un cierre
        # anterior a la creación (caso 7), que la regla deja indeterminado.
        sql = ("SELECT c.case_id FROM support.cases c WHERE c.priority = 'HIGH' AND c.status = 'CLOSED' "
               "AND ABS(julianday(c.closed_at) - julianday(c.created_at)) * 24 > 8")
        counted = {row[0] for row in sqlite_db(self).execute(sql).fetchall()}
        self.assertIn(7, counted)
        self.assertIsNone(RULE[7])


class ReviewerContractFactsTests(unittest.TestCase):
    """Los hechos llegan al revisor; las pautas los describen; nunca fallan."""

    def test_operation_review_payload_and_prompts(self):
        captured = {}

        def parse(**kwargs):
            captured['input'] = kwargs['input']
            return SimpleNamespace(output_parsed=None)
        reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(
            parse=Mock(side_effect=parse))))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            vm.validate_sql_operation(reviewer, RECORD['question'], RECORD['scope'], RECORD['schema'], CAND_B, [],
                                      'cobalto', dependency_context=RECORD['dependency_context'])
        developer = next(item['content'] for item in captured['input'] if item['role'] == 'developer')
        self.assertIn('"verified_facts"', developer)
        self.assertIn('filter_contexts lo marca positive_filter', CHECK_PROMPT_R18)
        prompt = vm.OPERATION_REVIEW_PROMPT
        self.assertIn('verified_facts.grouping_identity lo calcula el backend', prompt)
        self.assertIn('Agrupar ("por cada agente") no es ordenar', prompt)
        self.assertIn('presentation_only es true', prompt)

    def test_facts_never_raise(self):
        for sql in ['', 'SELECT', "SELECT 'sin cerrar", 'WITH RECURSIVE t AS (SELECT 1) SELECT * FROM t',
                    'SELECT * FROM support.cases c JOIN', None]:
            with self.subTest(sql=sql):
                result = operation_facts(sql or '', FACT_SCHEMA)
                self.assertIsInstance(result, dict)


if __name__ == '__main__':
    unittest.main(verbosity=2)
