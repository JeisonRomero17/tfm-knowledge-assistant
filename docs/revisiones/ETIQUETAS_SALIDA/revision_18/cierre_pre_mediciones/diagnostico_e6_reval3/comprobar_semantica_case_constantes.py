"""Solo lectura: comportamiento real en PostgreSQL de la comparación con un CASE de constantes (sin escribir nada).

1. Tipo del CASE de constantes: interval si todos sus resultados son INTERVAL '<literal>' (con ELSE NULL o sin ELSE),
   y numérico si son números. Por eso la comparación usa el operador incorporado de ese tipo.
2. Los operadores de comparación de numeric, integer e interval son STRICT (proisstrict). Los de interval ya están en
   integracion/latencia_e6/semantica_pg.json; aquí se repiten junto a los numéricos.
3. NULL <op> CASE de constantes da NULL en cada rama del CASE (también si el CASE es NULL), a cualquier lado.
4. En un WHERE, un CASE de intervalo con residuo NULL comparado con un CASE de constantes excluye las filas residuales
   y también las filas en las que el CASE comparado es NULL (compared_operand_can_be_null).
5. Contraejemplos fuera de la forma: IS DISTINCT FROM y COALESCE no propagan NULL.
Uso, desde prototype/: python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
from backend.app.repositories.vector_repository import get_connection  # noqa: E402

TARGET = ("CASE WHEN p = 'CRITICAL' THEN INTERVAL '2 hours' WHEN p = 'HIGH' THEN INTERVAL '8 hours' "
          "WHEN p = 'MEDIUM' THEN INTERVAL '24 hours' WHEN p = 'LOW' THEN INTERVAL '48 hours' ELSE NULL END")
PRIORITIES = "(VALUES ('CRITICAL'), ('HIGH'), ('MEDIUM'), ('LOW'), ('OTRA'), (NULL)) AS v(p)"
QUERIES = {
    'tipo_del_case': (
        "SELECT pg_typeof(CASE WHEN true THEN INTERVAL '2 hours' ELSE NULL END)::text AS intervalos_else_null, "
        "pg_typeof(CASE WHEN true THEN INTERVAL '2 hours' WHEN false THEN INTERVAL '8 hours' END)::text AS intervalos_sin_else, "
        "pg_typeof(CASE WHEN true THEN 7200 WHEN false THEN 28800.5 ELSE NULL END)::text AS numeros"),
    'operadores_strict': (
        "SELECT t.typname, o.oprname, p.proisstrict FROM pg_operator o JOIN pg_proc p ON p.oid = o.oprcode "
        "JOIN pg_type t ON t.oid = o.oprleft WHERE o.oprleft = o.oprright "
        "AND o.oprleft IN ('interval'::regtype, 'numeric'::regtype, 'integer'::regtype, 'double precision'::regtype) "
        "AND o.oprname IN ('=', '<>', '<', '>', '<=', '>=') ORDER BY t.typname, o.oprname"),
    'null_frente_al_case_por_rama': (
        f"SELECT v.p, (NULL::interval > {TARGET}) IS NULL AS gt, (NULL::interval >= {TARGET}) IS NULL AS ge, "
        f"(NULL::interval < {TARGET}) IS NULL AS lt, (NULL::interval <= {TARGET}) IS NULL AS le, "
        f"(NULL::interval = {TARGET}) IS NULL AS eq, (NULL::interval <> {TARGET}) IS NULL AS ne, "
        f"(({TARGET}) < NULL::interval) IS NULL AS case_a_la_izquierda FROM {PRIORITIES} ORDER BY 1"),
    'filas_que_pasan_el_where': (
        "SELECT c.id FROM (VALUES "
        "(1, 'HIGH', NULL::timestamp, NULL::timestamp), "              # residuo: sin fechas
        "(2, 'HIGH', TIMESTAMP '2026-01-01 00:00', TIMESTAMP '2026-01-01 10:00'), "  # 10 h > 8 h: pasa
        "(3, 'HIGH', TIMESTAMP '2026-01-01 10:00', TIMESTAMP '2026-01-01 00:00'), "  # residuo: cierre anterior
        "(4, 'HIGH', TIMESTAMP '2026-01-01 00:00', TIMESTAMP '2026-01-01 05:00'), "  # 5 h: no pasa
        "(5, 'OTRA', TIMESTAMP '2026-01-01 00:00', TIMESTAMP '2026-01-03 00:00'), "  # CASE comparado NULL: no pasa
        "(6, NULL, TIMESTAMP '2026-01-01 00:00', TIMESTAMP '2026-01-03 00:00')"    # CASE comparado NULL: no pasa
        ") AS c(id, priority, a, b) "
        "WHERE (CASE WHEN c.a IS NOT NULL AND c.b IS NOT NULL AND c.b >= c.a THEN c.b - c.a ELSE NULL END) > "
        "CASE WHEN c.priority = 'CRITICAL' THEN INTERVAL '2 hours' WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours' "
        "WHEN c.priority = 'MEDIUM' THEN INTERVAL '24 hours' WHEN c.priority = 'LOW' THEN INTERVAL '48 hours' ELSE NULL END "
        "ORDER BY 1"),
    'contraejemplos_fuera_de_la_forma': (
        f"SELECT (NULL::interval IS DISTINCT FROM {TARGET.replace('p =', chr(39) + 'HIGH' + chr(39) + ' =')}) AS is_distinct_from, "
        "(COALESCE(NULL::interval, INTERVAL '9 hours') > CASE WHEN true THEN INTERVAL '8 hours' END) AS coalesce_"),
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
out = Path(__file__).with_name('semantica_case_constantes.json')
out.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str) + '\n', encoding='utf-8')
print(json.dumps(result, ensure_ascii=False, default=str))
