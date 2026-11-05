"""Regresión acumulada: etiqueta de ausencia de una relación (E6, I3).

El prompt de generación pide determinar la ausencia de asignación con su clave
nula, no con un nombre nulo:
`CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar' ELSE a.agent_name END`
con `LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id`. Con un
criterio documental, la barrera CASE la rechazaba (también en la reparación):
la exención de residuo identidad exigía que ELSE devolviera la misma columna
evaluada.

Ampliación acotada: el residuo puede ser una columna `alias.col` de una
relación unida con LEFT JOIN, en la consulta principal, cuyo ON es
exactamente una igualdad entre una columna de ese alias y la clave evaluada
(cualificada por otra relación). Equivalencia que se acredita: si la clave es
NULL, la igualdad nunca se cumple y todas las columnas del alias son NULL; en
las demás filas el residuo devuelve sin cambios `alias.col` (el dato
relacionado, o NULL si es nulo o si la clave no tiene fila relacionada). La
expresión solo difiere de proyectar `alias.col` en las filas con clave NULL,
donde pone la etiqueta. El residuo no atribuye ningún valor ni fórmula.
Clave NULL no equivale a ausencia de fila relacionada (AbsenceLabelSemanticsTests). Se mantienen todos los demás requisitos (una rama IS NULL, etiqueta
de texto, elemento completo de la proyección principal, sin reutilización).

Sigue rechazado `residuo_otra_columna` (otra columna de la misma relación) y
toda variante sin esa unión exacta: INNER JOIN, ON con más condiciones u OR,
ON sobre otra clave, subconsulta unida, unión fuera de la consulta principal,
clave sin cualificar o del propio alias.

Ajuste conexo de la detección de reutilización: un identificador cualificado
(`a.agent_name`) es una columna de una relación, nunca el alias de salida, así
que no cuenta como reutilización. Un alias sin cualificar fuera del elemento
sigue anulando la exención.

Real: barrera estructural, presentation_expression_starts, la reparación
explícita y SQLService (_execute_checked, ask). Simulado: revisores LLM,
validate_sql estructural y PostgreSQL.
"""
from verificar_declaraciones_palabras import *
from verificar_presentacion_reparacion import (repair_path, template, compile_explicit_case_repair,
                                               explicit as explicit_repair)
from backend.app.services.sql_semantic_validator_service import presentation_expression_starts

ABSENCE = "CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar' ELSE a.agent_name END"
JOIN = "LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id"
# Forma registrada en verificar_salida_derivada (generación real de un conteo por agente).
RECORDED_GROUP_SQL = GROUP_SQL


def listing(label=ABSENCE, join=JOIN, alias='agente', tail=''):
    return f"SELECT c.case_id, {label} AS {alias} FROM support.cases c {join}{tail}"


class AbsenceLabelAcceptedTests(unittest.TestCase):
    """La pauta de generación "clave nula" pasa la barrera."""

    def test_recorded_grouping_query(self):
        guard(RECORDED_GROUP_SQL)

    def test_listing_variants(self):
        for name, sql in {
            'base': listing(),
            'on_invertido': listing(join='LEFT JOIN support.agents a ON c.assigned_agent_id = a.agent_id'),
            'left_outer': listing(join='LEFT OUTER JOIN support.agents a ON a.agent_id = c.assigned_agent_id'),
            'alias_con_as': listing(join='LEFT JOIN support.agents AS a ON a.agent_id = c.assigned_agent_id'),
            'on_con_parentesis': listing(join='LEFT JOIN support.agents a ON (a.agent_id = c.assigned_agent_id)'),
            'otra_union_despues': listing(join=JOIN + ' JOIN support.teams t ON t.team_id = c.team_id'),
            'where_y_orden': listing(tail=" WHERE c.priority = 'HIGH' ORDER BY c.case_id LIMIT 5"),
            'parentesis': listing(label="CASE WHEN (c.assigned_agent_id IS NULL) THEN ('Sin asignar') ELSE (a.agent_name) END"),
            'tras_with': "WITH base AS (SELECT * FROM support.cases) SELECT c.case_id, "
                         f"{ABSENCE} AS agente FROM base c {JOIN}",
        }.items():
            with self.subTest(name):
                guard(sql)

    def test_presentation_starts_include_the_absence_label(self):
        tokens, starts = presentation_expression_starts(listing())
        self.assertEqual([tokens[index].lower() for index in starts], ['case'])


class AbsenceLabelAdversarialTests(unittest.TestCase):
    """Sin la unión exacta, el residuo de otra columna sigue rechazado."""

    def test_rejected_variants(self):
        for name, sql in {
            'residuo_otra_columna': "SELECT CASE WHEN c.assignee IS NULL THEN 'Cola general' ELSE c.team END AS destino FROM support.cases c",
            'misma_relacion_unida': listing(label="CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar' ELSE c.team END"),
            'inner_join': listing(join='JOIN support.agents a ON a.agent_id = c.assigned_agent_id'),
            'inner_explicito': listing(join='INNER JOIN support.agents a ON a.agent_id = c.assigned_agent_id'),
            'on_con_and': listing(join='LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id AND a.active'),
            'on_con_or': listing(join='LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id OR a.is_default'),
            'on_otra_clave': listing(join='LEFT JOIN support.agents a ON a.agent_id = c.team_id'),
            'on_desigualdad': listing(join='LEFT JOIN support.agents a ON a.agent_id <> c.assigned_agent_id'),
            'on_misma_relacion': listing(join='LEFT JOIN support.agents a ON a.agent_id = a.backup_id'),
            'residuo_otro_alias': listing(label="CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar' ELSE t.team_name END",
                                          join=JOIN + ' LEFT JOIN support.teams t ON t.team_id = c.team_id'),
            'subconsulta_unida': listing(join='LEFT JOIN (SELECT agent_id, agent_name FROM support.agents) a '
                                              'ON a.agent_id = c.assigned_agent_id'),
            'union_en_cte': "WITH x AS (SELECT c.*, a.agent_name FROM support.cases c "
                            f"{JOIN}) SELECT {ABSENCE} AS agente FROM x c",
            'clave_sin_cualificar': listing(label="CASE WHEN assigned_agent_id IS NULL THEN 'Sin asignar' ELSE a.agent_name END",
                                            join='LEFT JOIN support.agents a ON a.agent_id = assigned_agent_id'),
            'clave_del_alias': listing(label="CASE WHEN a.agent_id IS NULL THEN 'Sin asignar' ELSE a.agent_name END"),
            'residuo_calculado': listing(label="CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar' "
                                               "ELSE UPPER(a.agent_name) END"),
            'etiqueta_numerica': listing(label="CASE WHEN c.assigned_agent_id IS NULL THEN 0 ELSE a.agent_score END"),
            'is_not_null': listing(label="CASE WHEN c.assigned_agent_id IS NOT NULL THEN 'Sin asignar' ELSE a.agent_name END"),
            'varias_ramas': listing(label="CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar' "
                                          "WHEN a.agent_name IS NULL THEN 'Sin nombre' ELSE a.agent_name END"),
            'union_principal': listing() + ' UNION ' + listing(),
        }.items():
            with self.subTest(name):
                rejected(self, sql)

    def test_reuse_is_still_rejected(self):
        for name, sql in {
            'order_by_alias': listing(tail=' ORDER BY agente'),
            'group_by_alias': f"SELECT {ABSENCE} AS agente, COUNT(*) FROM support.cases c {JOIN} GROUP BY agente",
            'group_by_expresion': f"SELECT COUNT(*) FROM support.cases c {JOIN} GROUP BY {ABSENCE}",
            'group_by_posicion': f"SELECT {ABSENCE} AS agente, COUNT(*) FROM support.cases c {JOIN} GROUP BY 1",
            'distinct': f"SELECT DISTINCT {ABSENCE} AS agente FROM support.cases c {JOIN}",
            'alias_sin_cualificar': f"SELECT {ABSENCE} AS agent_name, COUNT(*) FROM support.cases c {JOIN} "
                                    "GROUP BY c.assigned_agent_id, a.agent_name ORDER BY agent_name",
            'predicado': f"SELECT c.case_id FROM support.cases c {JOIN} WHERE ({ABSENCE}) = 'Sin asignar'",
        }.items():
            with self.subTest(name):
                rejected(self, sql)


class QualifiedNameIsNotReuseTests(unittest.TestCase):
    """Ajuste conexo: `x.col` no es el alias de salida."""

    def test_qualified_column_with_the_alias_name(self):
        guard(f"SELECT {LABEL} AS assignee FROM support.cases c ORDER BY c.assignee")

    def test_unqualified_use_still_rejected(self):
        rejected(self, f"SELECT {LABEL} AS assignee FROM support.cases c WHERE assignee IS NULL")


JOIN_SQL = ("SELECT r.id, CASE WHEN r.owner_id IS NULL THEN 'Sin asignar' ELSE o.owner_name END AS responsable "
            f"FROM ops.records r LEFT JOIN ops.owners o ON o.owner_id = r.owner_id WHERE {THRESHOLD}")
JOIN_LABEL = "CASE WHEN r.owner_id IS NULL THEN 'Sin asignar' ELSE o.owner_name END AS responsable"
JOIN_FROM = 'ops.records r LEFT JOIN ops.owners o ON o.owner_id = r.owner_id'


def join_template():
    return f"SELECT r.id, {JOIN_LABEL} FROM {JOIN_FROM} WHERE r.elapsed > __formula_0__"


class AbsenceLabelPathTests(unittest.TestCase):
    """Generación, validación y reparación coinciden sobre la pauta."""

    def test_full_validation_executes_the_query(self):
        result, database, _ = run_checked(JOIN_SQL)
        self.assertNotIsInstance(result, Exception, result)
        database.assert_called_once()
        self.assertEqual(database.call_args.kwargs['sql'], JOIN_SQL)

    def test_full_validation_still_blocks_a_nullity_rule(self):
        result, database, _ = run_checked(JOIN_SQL.replace('ELSE o.owner_name END', 'ELSE r.band END'))
        self.assertIsInstance(result, ValueError)
        self.assertIn('Cobertura estructural', str(result))
        database.assert_not_called()

    def test_repair_keeps_the_absence_label(self):
        result, database = repair_path(join_template())
        self.assertNotIsInstance(result, Exception, result)
        self.assertTrue(result['sql_repaired'])
        executed = database.call_args.kwargs['sql']
        self.assertIn("CASE WHEN r . owner_id IS NULL THEN 'Sin asignar' ELSE o . owner_name END AS responsable",
                      executed)
        self.assertIn('ELSE NULL END', executed)

    def test_repair_rejects_the_label_without_the_exact_join(self):
        bad = join_template().replace('LEFT JOIN', 'JOIN')
        with self.assertRaisesRegex(ValueError, 'CASE ni COALESCE libre'):
            compile_explicit_case_repair(explicit_repair(bad))

    def test_generation_guidance_matches_the_barrier(self):
        from backend.app.services.text_to_sql_service import SYSTEM_PROMPT
        self.assertRegex(SYSTEM_PROMPT,
                         r"(?s)clave nula.*LEFT JOIN.*ELSE <alias>\.<columna>.*una sola igualdad"
                         r".*no reutilices su\s+alias")


import sqlite3

# Cuatro casos, en este orden de clave:
# 1. clave NULL; 2. clave con fila relacionada y nombre; 3. clave con fila
# relacionada y nombre NULL; 4. clave sin fila relacionada.
EXPECTED_LABELS = [(1, 'Sin asignar'), (2, 'Ana'), (3, None), (4, None)]


def support_db(test):
    db = sqlite3.connect(':memory:')
    test.addCleanup(db.close)
    db.execute("ATTACH DATABASE ':memory:' AS support")
    db.executescript("""
        CREATE TABLE support.agents(agent_id INTEGER PRIMARY KEY, agent_name TEXT);
        CREATE TABLE support.cases(case_id INTEGER PRIMARY KEY, assigned_agent_id INTEGER);
        INSERT INTO support.agents VALUES (2, 'Ana'), (3, NULL);
        INSERT INTO support.cases VALUES (1, NULL), (2, 2), (3, 3), (4, 9);""")
    return db


def ops_db(test):
    db = sqlite3.connect(':memory:')
    test.addCleanup(db.close)
    db.execute("ATTACH DATABASE ':memory:' AS ops")
    db.executescript("""
        CREATE TABLE ops.owners(owner_id INTEGER PRIMARY KEY, owner_name TEXT);
        CREATE TABLE ops.records(id INTEGER PRIMARY KEY, band TEXT, elapsed INTEGER, owner_id INTEGER);
        INSERT INTO ops.owners VALUES (2, 'Ana'), (3, NULL);
        INSERT INTO ops.records VALUES (1, 'A', 10, NULL), (2, 'A', 10, 2), (3, 'A', 10, 3), (4, 'A', 10, 9),
                                       (5, 'C', 99, 2), (6, 'A', 1, NULL);""")
    return db


class AbsenceLabelSemanticsTests(unittest.TestCase):
    """Resultado de la expresión aceptada en los cuatro casos (SQLite en memoria).

    La etiqueta marca exactamente la clave NULL. Nombre NULL y clave sin fila
    relacionada dan NULL, como la proyección directa de la columna: clave NULL
    no equivale a ausencia de fila relacionada.
    """

    def test_listing_marks_only_the_null_key(self):
        sql = listing(tail=' ORDER BY c.case_id')
        guard(sql)
        db = support_db(self)
        self.assertEqual(db.execute(sql).fetchall(), EXPECTED_LABELS)
        direct = db.execute(listing(label='a.agent_name', tail=' ORDER BY c.case_id')).fetchall()
        self.assertEqual(direct, [(1, None), (2, 'Ana'), (3, None), (4, None)])
        # Otra forma, otra semántica: COALESCE etiqueta también los casos 3 y 4.
        coalesce = db.execute(listing(label="COALESCE(a.agent_name, 'Sin asignar')", tail=' ORDER BY c.case_id')).fetchall()
        self.assertEqual(coalesce, [(1, 'Sin asignar'), (2, 'Ana'), (3, 'Sin asignar'), (4, 'Sin asignar')])

    def test_recorded_grouping_keeps_the_four_cases_apart(self):
        rows = support_db(self).execute(RECORDED_GROUP_SQL).fetchall()
        self.assertEqual(sorted(rows, key=repr), sorted([('Sin asignar', 1), ('Ana', 1), (None, 1), (None, 1)], key=repr))

    def test_validated_query_result(self):
        result, database, _ = run_checked(JOIN_SQL)
        self.assertNotIsInstance(result, Exception, result)
        executed = database.call_args.kwargs['sql']
        rows = ops_db(self).execute(executed + ' ORDER BY r.id').fetchall()
        self.assertEqual(rows, EXPECTED_LABELS)

    def test_repaired_query_result(self):
        result, database = repair_path(join_template())
        self.assertNotIsInstance(result, Exception, result)
        executed = database.call_args.kwargs['sql']
        self.assertIn('ELSE NULL END', executed)
        rows = ops_db(self).execute(executed + ' ORDER BY r . id').fetchall()
        # Registro 5 (banda sin regla, ELSE NULL) y 6 (bajo el objetivo) no entran.
        self.assertEqual(rows, EXPECTED_LABELS)


if __name__ == '__main__':
    unittest.main(verbosity=2)
