"""Compara los datos sembrados en la base aislada con las referencias registradas en las validaciones (solo lectura, sin LLM).

Se ejecuta desde la copia aislada (prototype/), con su .env. No accede a la base activa: las referencias se leen de los resúmenes registrados.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
from backend.app.repositories.vector_repository import POSTGRES_PORT, POSTGRES_DB, get_connection  # noqa: E402

assert (POSTGRES_PORT, POSTGRES_DB) == ('5434', 'tfm_aislada'), 'no es la base aislada'
C = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones')
recorded = json.loads((C / 'validacion_periodos_r15' / 'salida' / 'resumen.json').read_text(encoding='utf-8'))['references']
r13 = json.loads((C / 'validacion_periodos_r13' / 'salida' / 'resumen.json').read_text(encoding='utf-8'))['references']
queries = {
    'md5_support_cases': 'SELECT md5(string_agg(c::text, chr(10) ORDER BY c.case_id)) FROM support.cases c',
    'md5_public_invoices': 'SELECT md5(string_agg(i::text, chr(10) ORDER BY i.invoice_id)) FROM public.invoices i',
    'P5': "SELECT count(*) FROM support.cases c WHERE c.created_at < (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date",
    'P6': "SELECT count(*) FROM support.cases c WHERE c.priority = 'HIGH' AND c.created_at < (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date",
    'P8': "SELECT count(*) FROM support.cases c WHERE c.status IN ('OPEN', 'IN_PROGRESS')",
}
connection = get_connection()
connection.read_only = True
out = {}
try:
    with connection.cursor() as cursor:
        for name, sql in queries.items():
            cursor.execute(sql)
            out[name] = cursor.fetchone()[0]
        cursor.execute("SELECT table_schema || '.' || table_name FROM information_schema.tables WHERE table_schema IN ('public', 'support', 'assistant_config') ORDER BY 1")
        tables = [row[0] for row in cursor.fetchall()]
        counts = {}
        for name in ('assistant_config.documentary_rules', 'assistant_config.confluence_page_structure', 'public.knowledge_chunks', 'assistant_config.monday_board_semantics'):
            cursor.execute(f'SELECT count(*) FROM {name}')
            counts[name] = cursor.fetchone()[0]
    connection.rollback()
finally:
    connection.close()
reference = {'md5_support_cases': recorded['md5_support_cases'], 'md5_public_invoices': recorded['md5_public_invoices'], 'P5': r13['P5'], 'P6': r13['P6'], 'P8': recorded['P8']}
checks = {name: {'aislada': out[name], 'registrada': reference[name], 'igual': out[name] == reference[name]} for name in reference}
print(json.dumps({'comprobaciones': checks, 'tablas': len(tables), 'filas_de_fuentes_externas': counts}, ensure_ascii=False, indent=1, default=str))
