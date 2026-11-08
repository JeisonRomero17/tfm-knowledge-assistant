"""Solo lectura, sin LLM: «antes de hoy» compilado por la vía estructurada y ejecutado con el ejecutor real, frente a una consulta independiente.

Conexiones iniciadas en UTC, Lima y Kiritimati. Frontera exacta del día: la medianoche UTC de la transacción queda fuera y el microsegundo anterior, dentro.
Uso, desde prototype/: python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script>
"""
import contextlib
import io
import os
import sys

sys.path.insert(0, '.')
from backend.app.models.sql_models import SQLStructuredQuery, SQLTemporalCriterionBinding
from backend.app.repositories.vector_repository import get_connection
from backend.app.services.schema_registry_service import get_domain_schema
from backend.app.services.sql_executor import execute_read_only_sql
from backend.app.services.structured_sql_service import compile_structured_query


class Query(SQLStructuredQuery):
    criteria: list[SQLTemporalCriterionBinding]


def condition(column):
    return {'kind': 'column', 'column': column, 'duration': None, 'operator': 'lt', 'values': [], 'value_quote': 'antes de hoy',
            'value_source': 'before_current_day', 'derivation': None}


def case(domain, entity, question, column, label, extra=None, independent=None):
    criteria = {'population': {'statement': label, 'origin': 'user', 'evidence_quote': question}, 'antes': {'statement': f'{label} creados antes de hoy.', 'origin': 'user', 'evidence_quote': 'antes de hoy'}}
    bindings = [{'key': 'population', 'conditions': []}, {'key': 'antes', 'conditions': [condition(column)]}]
    for key, (statement, quote, col, value) in (extra or {}).items():
        criteria[key] = {'statement': statement, 'origin': 'user', 'evidence_quote': quote}
        bindings.append({'key': key, 'conditions': [{'kind': 'column', 'column': col, 'duration': None, 'operator': 'eq', 'values': [value], 'value_quote': quote, 'value_source': None, 'derivation': None}]})
    query = Query(operation='count', columns=[], order_by=[], limit=None, criteria=bindings)
    scope = {'domain': domain, 'entity': entity, 'scope_id': 's', 'criteria': criteria}
    compiled = compile_structured_query(query, scope, get_domain_schema(domain), None, question=question)
    return domain, compiled['sql'], independent


CASES = [
    ('T1', *case('cobalto', 'support.cases', '¿Cuántos casos de Cobalto se crearon antes de hoy?', 'created_at', 'Casos',
                 independent="SELECT count(*) FROM support.cases c WHERE c.created_at < (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date")),
    ('T2', *case('atlas', 'public.invoices', '¿Cuántas facturas de Atlas se crearon antes de hoy?', 'created_at', 'Facturas',
                 independent="SELECT count(*) FROM public.invoices i WHERE i.created_at < (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date")),
    ('con_filtro', *case('cobalto', 'support.cases', '¿Cuántos casos HIGH de Cobalto se crearon antes de hoy?', 'created_at', 'Casos', extra={'prioridad': ('Prioridad HIGH.', 'HIGH', 'priority', 'HIGH')},
                         independent="SELECT count(*) FROM support.cases c WHERE c.priority = 'HIGH' AND c.created_at < (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date")),
]
FRONTIER = ("SELECT CURRENT_DATE::timestamp < CURRENT_DATE AS medianoche, (CURRENT_DATE::timestamp - interval '1 microsecond') < CURRENT_DATE AS microsegundo_anterior, "
            "(CURRENT_DATE::timestamp + interval '1 microsecond') < CURRENT_DATE AS microsegundo_posterior, current_setting('TimeZone') AS zona FROM support.cases c LIMIT 1")
failures = 0
for zone in ('UTC', 'America/Lima', 'Pacific/Kiritimati'):
    os.environ['PGTZ'] = zone
    print('conexion', zone)
    for name, domain, sql, independent in CASES:
        with contextlib.redirect_stdout(io.StringIO()):
            result = execute_read_only_sql(sql=sql, domain=domain)
        connection = get_connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION READ ONLY')
                cursor.execute("SET LOCAL TIME ZONE 'UTC'")
                cursor.execute(independent)
                expected = cursor.fetchone()[0]
        finally:
            connection.rollback()
            connection.close()
        value = result['rows'][0]['count']
        good = value == expected and result.get('transaction_current_date') == result.get('transaction_instant', '')[:10]
        failures += not good
        print('  ', 'OK' if good else 'FALLO', name, value, 'independiente', expected, 'dia', result.get('transaction_current_date'))
    with contextlib.redirect_stdout(io.StringIO()):
        row = execute_read_only_sql(sql=FRONTIER, domain='cobalto')['rows'][0]
    good = row == {'medianoche': False, 'microsegundo_anterior': True, 'microsegundo_posterior': False, 'zona': 'UTC'}
    failures += not good
    print('  ', 'OK' if good else 'FALLO', 'frontera', row)
print('RESULTADO:', 'CUMPLE' if not failures else f'NO CUMPLE ({failures})')
sys.exit(1 if failures else 0)
