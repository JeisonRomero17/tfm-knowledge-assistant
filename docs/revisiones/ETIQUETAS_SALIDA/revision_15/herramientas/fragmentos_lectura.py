"""Lee en solo lectura los textos exactos de los fragmentos recuperados en
0d0961024c71 y comprueba que su hash coincide con el que citó el revisor.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> <salida.json>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
from backend.app.repositories.vector_repository import get_connection  # noqa: E402
from backend.app.services.documentary_reference_service import fragment_hash  # noqa: E402

LOGGED = {  # hashes que aparecen en las referencias registradas del revisor
    'confluence_524330_0000': 'doc-dad567772aa2add3', 'confluence_524330_0001': 'doc-9bd5eb076eada928',
    'confluence_524330_0002': 'doc-144e965de28f8419', 'confluence_98518_0000': 'doc-5c15ce080f1561f1',
    'confluence_524322_0001': 'doc-a9123bff7262eacf', 'confluence_524322_0000': 'doc-67dd3128aa9a06f0',
}
connection = get_connection()
connection.read_only = True
try:
    with connection.cursor() as cursor:
        cursor.execute("SELECT chunk_id, version, text FROM knowledge_chunks WHERE chunk_id = ANY(%s)", (list(LOGGED),))
        rows = {chunk_id: (version, text) for chunk_id, version, text in cursor.fetchall()}
    connection.rollback()
finally:
    connection.close()
fragments = [{'chunk_id': chunk_id, 'version': rows[chunk_id][0], 'text': rows[chunk_id][1],
              'hash': fragment_hash(rows[chunk_id][1]), 'matches_logged_hash': fragment_hash(rows[chunk_id][1]) == digest}
             for chunk_id, digest in LOGGED.items()]
Path(sys.argv[1]).write_text(json.dumps(fragments, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps([{k: v for k, v in item.items() if k != 'text'} for item in fragments], ensure_ascii=False, indent=1))
