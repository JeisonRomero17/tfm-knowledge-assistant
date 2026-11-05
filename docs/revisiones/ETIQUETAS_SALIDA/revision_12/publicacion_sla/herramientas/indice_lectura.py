"""Comprobación de solo lectura de los fragmentos indexados de «Cobalto - Gestión
de SLA» tras la sincronización.

Comprueba: versión de todos los fragmentos, ausencia de fragmentos antiguos,
que cada párrafo del texto aprobado aparece completo en algún fragmento con su
sección y título de página, que el texto vigente sigue indexado y que no se
indexó historial. Sin LLM; sesión READ ONLY con rollback. Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -I <este script> <salida.json>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from backend.app.repositories.vector_repository import get_connection

PAGE_ID = '524330'
APPROVED = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_12/propuesta_documentacion_sla/texto_operativo.md')
EXISTING = [
    'El SLA mide el tiempo transcurrido desde la creación del caso hasta su cierre, en horas corridas.',
    'Si faltan las fechas necesarias o son inconsistentes, no puede determinarse el cumplimiento del SLA de ese caso.',
    'Prioridad: HIGH',
]
HISTORY_MARKERS = ['D7b', 'D0', 'decisión explícita', 'convención histórica', 'versión 4', 'alternativa']


def words(text):
    return ' '.join(text.split())


def paragraphs(approved):
    """Cada párrafo del texto aprobado; los elementos de lista se comprueban por separado."""
    units = []
    for line in approved.splitlines():
        if line.strip():
            units.append(line[2:] if line.startswith('- ') else line)
    return units


connection = get_connection()
connection.read_only = True
try:
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT chunk_id, version, section, heading_level, chunk_index, page_title, path, domain,
                   content_type, updated_at::text, text, embedding IS NOT NULL
            FROM knowledge_chunks WHERE page_id = %s ORDER BY chunk_index""", (PAGE_ID,))
        rows = cursor.fetchall()
        cursor.execute("""SELECT version, sync_status, chunk_count FROM confluence_sync_pages
                          WHERE page_id = %s""", (PAGE_ID,))
        sync_state = cursor.fetchone()
    connection.rollback()
finally:
    connection.close()

chunks = [{'chunk_id': r[0], 'version': r[1], 'section': r[2], 'heading_level': r[3], 'chunk_index': r[4],
           'page_title': r[5], 'path': r[6], 'domain': r[7], 'content_type': r[8], 'updated_at': r[9],
           'text': r[10], 'has_embedding': r[11]} for r in rows]
approved = APPROVED.read_text(encoding='utf-8')
coverage = []
for unit in paragraphs(approved):
    holders = [c for c in chunks if words(unit) in words(c['text'])]
    coverage.append({'text_start': unit[:60], 'found_whole_in': [c['chunk_id'] for c in holders],
                     'sections': sorted({c['section'] or '' for c in holders})})
report = {
    'sync_state': {'version': sync_state[0], 'status': sync_state[1], 'chunk_count': sync_state[2]} if sync_state else None,
    'chunk_count': len(chunks),
    'versions': sorted({c['version'] for c in chunks}),
    'all_have_embeddings': all(c['has_embedding'] for c in chunks),
    'chunks': [{k: v for k, v in c.items() if k != 'text'} | {'chars': len(c['text'])} for c in chunks],
    'approved_paragraphs_found_whole': all(item['found_whole_in'] for item in coverage),
    'approved_paragraphs_in_section': all(item['sections'] == ['Cálculo del cumplimiento del SLA']
                                          for item in coverage),
    'coverage': coverage,
    'existing_text_still_indexed': {text[:50]: any(words(text) in words(c['text']) for c in chunks)
                                    for text in EXISTING},
    'history_markers_indexed': [m for m in HISTORY_MARKERS if any(m in c['text'] for c in chunks)],
}
Path(sys.argv[1]).write_text(json.dumps(report | {'chunk_texts': {c['chunk_id']: c['text'] for c in chunks}},
                                        ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps(report, ensure_ascii=False, indent=1))
