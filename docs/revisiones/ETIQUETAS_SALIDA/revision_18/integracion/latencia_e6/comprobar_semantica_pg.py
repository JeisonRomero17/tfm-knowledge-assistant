"""Solo lectura: comportamiento real en PostgreSQL de las comparaciones que M1 acredita (sin escribir nada).

1. Los operadores de comparación de `interval` (=, <>, <, >, <=, >=) y sus funciones son STRICT (proisstrict).
2. NULL::interval <op> INTERVAL '<literal>' da NULL, y en un WHERE excluye la fila.
3. Un CASE de intervalo cuyo residuo es NULL, comparado con INTERVAL '8 hours', excluye las filas residuales.
4. Contraejemplos que M1 NO acredita: IS DISTINCT FROM, COALESCE y NOT dan resultados distintos de NULL.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
from backend.app.repositories.vector_repository import get_connection

QUERIES = {
    'operadores_interval_strict': (
        "SELECT o.oprname, p.proname, p.proisstrict FROM pg_operator o JOIN pg_proc p ON p.oid = o.oprcode "
        "WHERE o.oprleft = 'interval'::regtype AND o.oprright = 'interval'::regtype "
        "AND o.oprname IN ('=', '<>', '<', '>', '<=', '>=') ORDER BY o.oprname"),
    'null_vs_literal': (
        "SELECT (NULL::interval > INTERVAL '8 hours') IS NULL AS gt, (NULL::interval >= INTERVAL '8 hours') IS NULL AS ge, "
        "(NULL::interval < INTERVAL '8 hours') IS NULL AS lt, (NULL::interval <= INTERVAL '8 hours') IS NULL AS le, "
        "(NULL::interval = INTERVAL '8 hours') IS NULL AS eq, (NULL::interval <> INTERVAL '8 hours') IS NULL AS ne, "
        "(INTERVAL '8 hours' < NULL::interval) IS NULL AS literal_a_la_izquierda"),
    'case_residuo_excluido': (
        "SELECT count(*) FROM (VALUES (1, NULL::timestamp, NULL::timestamp), (2, TIMESTAMP '2026-01-01 00:00', "
        "TIMESTAMP '2026-01-01 10:00'), (3, TIMESTAMP '2026-01-01 10:00', TIMESTAMP '2026-01-01 00:00')) AS c(id, a, b) "
        "WHERE (CASE WHEN c.a IS NOT NULL AND c.b IS NOT NULL AND c.b >= c.a THEN c.b - c.a ELSE NULL END) "
        "> INTERVAL '8 hours'"),
    'contraejemplos_no_acreditados': (
        "SELECT (NULL::interval IS DISTINCT FROM INTERVAL '8 hours') AS is_distinct_from, "
        "(COALESCE(NULL::interval, INTERVAL '9 hours') > INTERVAL '8 hours') AS coalesce_, "
        "(NOT (NULL::interval > INTERVAL '8 hours')) IS NULL AS not_sigue_null"),
}

connection = get_connection()
connection.read_only = True
result = {}
try:
    with connection.cursor() as cursor:
        for name, sql in QUERIES.items():
            cursor.execute(sql)
            result[name] = {'columns': [d[0] for d in cursor.description], 'rows': [list(r) for r in cursor.fetchall()]}
    connection.rollback()
finally:
    connection.close()
out = Path(__file__).with_name('semantica_pg.json')
out.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
