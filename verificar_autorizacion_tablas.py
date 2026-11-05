"""Autorización de tablas en sql_validator (extracción general de relaciones).

Antes, una expresión regular solo reconocía `FROM|JOIN esquema.tabla` sin
comillas: `JOIN support."cases"` y `JOIN cases` pasaban sin detectarse. Ahora
cada relación se resuelve por lexemas y una que no se acredite se bloquea.
Las consultas no se ejecutan: solo se valida su texto.
"""
from verificar_condiciones_documentales import *  # noqa: F401,F403

import unittest
from pathlib import Path
from unittest import mock

from backend.app.services import sql_validator as sv

REGISTRY = {'prueba': {'tables': {'public.invoices': {}}},
            'cobalto': {'tables': {'support.cases': {}, 'support.agents': {}}}}
BASE = "SELECT i.id FROM public.invoices i "


def validate(sql, domain='prueba'):
    with mock.patch.object(sv, 'SCHEMA_REGISTRY', REGISTRY):
        return sv.validate_sql(sql, domain)


class TableAuthorizationRejectionTests(unittest.TestCase):
    """Relaciones no autorizadas o no acreditables: se bloquean."""

    def test_reported_cases(self):
        for name, sql in {
            'cualificada': BASE + 'JOIN support.cases c ON c.case_id = i.id',
            'entre_comillas': BASE + 'JOIN support."cases" c ON c.case_id = i.id',
            'sin_esquema': BASE + 'JOIN cases c ON c.case_id = i.id',
        }.items():
            with self.subTest(name), self.assertRaisesRegex(sv.SQLValidationError, 'no autorizadas'):
                validate(sql)

    def test_other_forms_of_an_unauthorized_relation(self):
        for name, sql in {
            'esquema_y_tabla_entre_comillas': BASE + 'JOIN "support"."cases" c ON true',
            'esquema_entre_comillas': BASE + 'JOIN "support".cases c ON true',
            'mayusculas_sin_comillas': BASE + 'JOIN Support.Cases c ON true',
            'mayusculas_entre_comillas': 'SELECT * FROM public."Invoices"',
            'lista_con_coma': 'SELECT * FROM public.invoices i, support.cases c',
            'coma_tras_join': BASE + 'JOIN public.invoices j ON j.id = i.id, support.cases c',
            'comentario_entre_palabras': BASE + 'JOIN/**/support.cases c ON true',
            'comentario_en_el_nombre': BASE + 'JOIN support/* x */.cases c ON true',
            'espacios_en_el_nombre': BASE + 'JOIN support . cases c ON true',
            'subconsulta_en_where': BASE + 'WHERE i.id IN (SELECT case_id FROM support.cases)',
            'subconsulta_escalar': 'SELECT (SELECT COUNT(*) FROM support.cases) FROM public.invoices',
            'tabla_derivada': 'SELECT * FROM (SELECT * FROM support.cases) x',
            'lateral': BASE + 'JOIN LATERAL (SELECT * FROM support.cases) x ON true',
            'comando_table': 'SELECT * FROM (TABLE support.cases) x',
            'union': 'SELECT id FROM public.invoices UNION SELECT case_id FROM support.cases',
            'cte_sobre_tabla_no_autorizada': 'WITH x AS (SELECT * FROM support.cases) SELECT * FROM x',
            'sin_esquema_aunque_exista_autorizada': 'SELECT * FROM invoices',
            'cte_no_recursivo_se_referencia_a_si_mismo':
                'WITH invoices AS (SELECT * FROM invoices) SELECT * FROM invoices',
            'cte_fuera_de_su_alcance':
                'SELECT * FROM cases, (WITH cases AS (SELECT 1 AS a) SELECT a FROM cases) s',
            'cte_posterior_no_visible_en_anterior':
                'WITH a AS (SELECT * FROM b), b AS (SELECT * FROM public.invoices) SELECT * FROM a',
            'tres_partes': 'SELECT * FROM db.public.invoices',
            'funcion_en_from': 'SELECT * FROM generate_series(1, 3) g',
            'funcion_lateral': BASE + "JOIN LATERAL pg_ls_dir('.') f ON true",
            'rows_from': 'SELECT * FROM ROWS FROM (generate_series(1, 3)) g',
            'select_into': 'SELECT * INTO nueva FROM public.invoices',
        }.items():
            with self.subTest(name), self.assertRaisesRegex(sv.SQLValidationError, 'no autorizadas'):
                validate(sql)

    def test_unparsable_sql_is_rejected(self):
        with self.assertRaisesRegex(sv.SQLValidationError, 'No se pudo analizar'):
            validate("SELECT * FROM public.invoices WHERE note = 'sin cerrar")

    def test_reasons_are_reported(self):
        with self.assertRaises(sv.SQLValidationError) as raised:
            validate(BASE + 'JOIN cases c ON true JOIN support."cases" s ON true')
        message = str(raised.exception)
        self.assertIn('cases (sin esquema y no es un CTE visible)', message)
        self.assertIn('support.cases', message)


class ParenthesizedRelationTests(unittest.TestCase):
    """Conjuntos de relaciones entre paréntesis: no son subconsultas."""

    def test_unauthorized_relation_inside_parentheses_is_rejected(self):
        for name, sql in {
            'registrado': 'SELECT i.*\nFROM (\n  support.cases AS c\n  JOIN public.invoices AS i ON TRUE\n);',
            'registrado_comillas': 'SELECT i.*\nFROM (\n  support."cases" AS c\n  JOIN public.invoices AS i ON TRUE\n);',
            'no_autorizada_a_la_derecha': 'SELECT * FROM (public.invoices i JOIN support.cases c ON TRUE)',
            'anidado_primera': 'SELECT * FROM ((support.cases c JOIN public.invoices i ON TRUE) '
                               'JOIN public.invoices j ON TRUE)',
            'anidado_profundo': 'SELECT * FROM (((support.cases c JOIN public.invoices i ON TRUE)))',
            'grupo_tras_join': 'SELECT * FROM public.invoices i JOIN (support.cases c JOIN public.invoices j '
                               'ON TRUE) ON TRUE',
            'grupo_tras_coma': 'SELECT * FROM public.invoices i, (support.cases c JOIN public.invoices j ON TRUE)',
            'grupo_lateral_sin_select': 'SELECT * FROM public.invoices i JOIN LATERAL (support.cases c '
                                        'JOIN public.invoices j ON TRUE) ON TRUE',
            'sin_esquema_en_grupo': 'SELECT * FROM (cases c JOIN public.invoices i ON TRUE)',
            'subconsulta_dentro_de_grupo': 'SELECT * FROM ((SELECT * FROM support.cases) c '
                                           'JOIN public.invoices i ON TRUE)',
            'coma_dentro_de_grupo': 'SELECT * FROM (public.invoices i, public.invoices j)',
        }.items():
            with self.subTest(name), self.assertRaisesRegex(sv.SQLValidationError, 'no autorizadas'):
                validate(sql)

    def test_all_authorized_relations_inside_parentheses_are_accepted(self):
        for name, (sql, domain, used) in {
            'grupo': ('SELECT i.* FROM (public.invoices AS i JOIN public.invoices AS j ON TRUE)',
                      'prueba', ['public.invoices']),
            'anidado': ('SELECT * FROM ((public.invoices i JOIN public.invoices j ON TRUE) '
                        'JOIN public.invoices k ON TRUE)', 'prueba', ['public.invoices']),
            'subconsulta_doble_parentesis': ('SELECT * FROM ((SELECT * FROM public.invoices)) x',
                                             'prueba', ['public.invoices']),
            'grupo_con_subconsulta': ('SELECT * FROM ((SELECT * FROM public.invoices) x '
                                      'JOIN public.invoices i ON TRUE)', 'prueba', ['public.invoices']),
            'dos_tablas': ('SELECT * FROM (support.cases c JOIN "support"."agents" a '
                           'ON a.agent_id = c.assigned_agent_id)', 'cobalto', ['support.agents', 'support.cases']),
            'values': ('SELECT * FROM public.invoices i JOIN (VALUES (1), (2)) v (n) ON TRUE',
                       'prueba', ['public.invoices']),
            'using_con_coma': ('SELECT * FROM (public.invoices i JOIN public.invoices j USING (id, code))',
                               'prueba', ['public.invoices']),
        }.items():
            with self.subTest(name):
                self.assertEqual(validate(sql, domain)['tables_used'], used)

    def test_the_first_inner_relation_is_resolved(self):
        references = sv.relation_references('SELECT * FROM (support."cases" c JOIN public.invoices i ON TRUE)')
        self.assertEqual([(item['kind'], item['name']) for item in references],
                         [('table', 'support.cases'), ('table', 'public.invoices')])


class TableAuthorizationAcceptanceTests(unittest.TestCase):
    """Consultas legítimas que se conservan."""

    def test_legitimate_queries(self):
        for name, (sql, used) in {
            'simple': ('SELECT COUNT(*) FROM public.invoices', ['public.invoices']),
            'comillas': ('SELECT * FROM "public"."invoices" AS "i"', ['public.invoices']),
            'alias': ('SELECT i.id FROM public.invoices AS i JOIN public.invoices j ON j.id = i.id',
                      ['public.invoices']),
            'only': ('SELECT * FROM ONLY public.invoices', ['public.invoices']),
            'cte': ('WITH x AS (SELECT * FROM public.invoices) SELECT * FROM x', ['public.invoices']),
            'cte_entre_comillas': ('WITH "x" AS (SELECT * FROM public.invoices) SELECT * FROM x',
                                   ['public.invoices']),
            'cte_encadenados': ('WITH a AS (SELECT * FROM public.invoices), b AS (SELECT * FROM a) '
                                'SELECT * FROM b', ['public.invoices']),
            'cte_con_columnas_y_materialized': ('WITH a (n) AS MATERIALIZED (SELECT id FROM public.invoices) '
                                                'SELECT n FROM a', ['public.invoices']),
            'recursivo': ('WITH RECURSIVE r AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM r WHERE n < 3) '
                          'SELECT * FROM public.invoices, r', ['public.invoices']),
            'subconsulta': ('SELECT * FROM public.invoices WHERE id IN (SELECT id FROM public.invoices)',
                            ['public.invoices']),
            'tabla_derivada': ('SELECT * FROM (SELECT * FROM public.invoices) x', ['public.invoices']),
            'extract_substring_trim': ("SELECT EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - i.created_at)), "
                                       "SUBSTRING(i.code FROM 2), TRIM(BOTH ' ' FROM i.code) FROM public.invoices i",
                                       ['public.invoices']),
            'is_distinct_from': ('SELECT * FROM public.invoices i WHERE i.a IS NOT DISTINCT FROM i.b',
                                 ['public.invoices']),
            'texto_y_comentario': ("SELECT 'FROM support.cases' AS t FROM public.invoices -- JOIN cases\n",
                                   ['public.invoices']),
            'fetch_only': ('SELECT * FROM public.invoices ORDER BY id FETCH FIRST 5 ROWS ONLY',
                           ['public.invoices']),
        }.items():
            with self.subTest(name):
                self.assertEqual(validate(sql)['tables_used'], used)

    def test_recorded_and_corrected_sla_queries(self):
        for sql in (CORRECTED, RECORDED_1, RECORDED_2):
            with self.subTest(sql=sql[:40]):
                self.assertEqual(validate(sql, 'cobalto')['tables_used'], ['support.agents', 'support.cases'])

    def test_extract_tables_keeps_its_interface(self):
        self.assertEqual(sv.extract_tables('SELECT * FROM public.invoices i JOIN support."cases" c ON true'),
                         {'public.invoices', 'support.cases'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
