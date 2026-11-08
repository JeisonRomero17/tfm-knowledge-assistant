"""Solo lectura, sin LLM: fronteras de cada periodo relativo con filas generadas alrededor del día UTC, y ejecutor real frente a consultas independientes.

Las filas se generan en la propia consulta, sin escribir datos. Conexiones iniciadas en UTC, Lima y Kiritimati.
Uso, desde prototype/: python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script>
"""
import contextlib
import datetime as dt
import io
import os
import sys

sys.path.insert(0, '.')
from backend.app.models.sql_models import SQLStructuredQuery, SQLTemporalCriterionBinding
from backend.app.repositories.vector_repository import get_connection
from backend.app.services.schema_registry_service import get_domain_schema
from backend.app.services.sql_executor import execute_read_only_sql
from backend.app.services.structured_sql_service import RELATIVE_PERIODS, compile_structured_query


class Query(SQLStructuredQuery):
    criteria: list[SQLTemporalCriterionBinding]


EXPRESSIONS = {'before_current_day': 'antes de hoy', 'current_day': 'hoy', 'previous_day': 'ayer', 'current_week': 'esta semana', 'last_seven_days': 'últimos siete días'}
failures = 0


def expected_interval(source, day):
    monday = day - dt.timedelta(days=day.weekday())
    return {'before_current_day': (None, day), 'current_day': (day, day + dt.timedelta(days=1)), 'previous_day': (day - dt.timedelta(days=1), day),
            'current_week': (monday, monday + dt.timedelta(days=7)), 'last_seven_days': (day - dt.timedelta(days=6), day + dt.timedelta(days=1))}[source]


def compiled_count(source, quote, domain, entity, label, extra=None):
    operator = next(item[2] for item in RELATIVE_PERIODS if item[0] == source)
    question = f'¿Cuántos registros se crearon {quote}?'
    criteria = {'population': {'statement': label, 'origin': 'user', 'evidence_quote': question}, 'periodo': {'statement': f'Registros creados {quote}.', 'origin': 'user', 'evidence_quote': quote}}
    bindings = [{'key': 'population', 'conditions': []}, {'key': 'periodo', 'conditions': [
        {'kind': 'column', 'column': 'created_at', 'duration': None, 'operator': operator, 'values': [], 'value_quote': quote, 'value_source': source, 'derivation': None}]}]
    query = Query(operation='count', columns=[], order_by=[], limit=None, criteria=bindings)
    return compile_structured_query(query, {'domain': domain, 'entity': entity, 'scope_id': 's', 'criteria': criteria}, get_domain_schema(domain), None, question=question)


for zone in ('UTC', 'America/Lima', 'Pacific/Kiritimati'):
    os.environ['PGTZ'] = zone
    print('conexion', zone)
    for source, quote in EXPRESSIONS.items():
        compiled = compiled_count(source, quote, 'cobalto', 'support.cases', 'Registros')
        with contextlib.redirect_stdout(io.StringIO()):
            result = execute_read_only_sql(sql=compiled['sql'], domain='cobalto', relative_bounds=compiled['relative_bounds'])
        day = dt.date.fromisoformat(result['transaction_current_date'])
        lower, upper = expected_interval(source, day)
        evaluated = result['transaction_relative_bounds'][0]
        good = evaluated['to'] == upper.isoformat() and evaluated['from'] == (lower.isoformat() if lower else None) and result['transaction_instant'][:10] == day.isoformat()
        connection = get_connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION READ ONLY')
                cursor.execute("SET LOCAL TIME ZONE 'UTC'")
                predicate = compiled['sql'].split('WHERE ', 1)[1].rstrip(';').replace('"created_at"', 't')
                cursor.execute(
                    "SELECT count(*) FILTER (WHERE " + predicate + ") = sum(CASE WHEN expected THEN 1 ELSE 0 END) "
                    "AND bool_and((" + predicate + ") = expected) FROM ("
                    "SELECT t, (%s::timestamp IS NULL OR t >= %s::timestamp) AND t < %s::timestamp AS expected FROM ("
                    "SELECT (d::timestamp + o) AS t FROM generate_series(%s::date - 16, %s::date + 16, interval '1 day') d "
                    "CROSS JOIN (VALUES (interval '0'), (interval '-1 microsecond'), (interval '1 microsecond'), (interval '12 hours')) v(o)) a) b",
                    (lower, lower, upper, day, day))
                frontier = cursor.fetchone()[0]
        finally:
            connection.rollback()
            connection.close()
        good = good and frontier is True
        failures += not good
        print('  ', 'OK' if good else 'FALLO', source, evaluated['from'], evaluated['to'], 'filas_generadas', frontier, 'recuento', result['rows'][0]['count'])
print('RESULTADO:', 'CUMPLE' if not failures else f'NO CUMPLE ({failures})')
sys.exit(1 if failures else 0)
