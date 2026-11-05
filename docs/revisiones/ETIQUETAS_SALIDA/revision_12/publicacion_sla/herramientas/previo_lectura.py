"""Comprobación previa de solo lectura antes de publicar el texto operativo.

- Qué páginas procesaría ahora la sincronización incremental (detect_changes:
  solo GET a Confluence y SELECT de confluence_sync_pages).
- Si esas páginas y la página del SLA tienen adjuntos (el procesamiento de
  adjuntos visuales puede llamar al LLM de imágenes).
- Versión actual y estructura (encabezados) de «Cobalto - Gestión de SLA», y
  copia de su contenido storage antes de cualquier cambio.

No imprime credenciales. Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -I <este script> <carpeta_salida>
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from backend.app.connectors.confluence import (
    get_page_attachments, get_page_content, get_space, get_pages,
)
from backend.app.services.confluence_sync_service import ConfluenceSyncService

PAGE_ID = '524330'
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)

space = get_space()
pages = get_pages(space['id'])
changes = ConfluenceSyncService().detect_changes(space=space, pages=pages)
pending = [{'page_id': item['page_id'], 'page_title': item['page_title'], 'version': item['version'],
            'synced_version': item.get('synced_version')}
           for kind in ('new', 'updated') for item in changes[kind]]

page = get_page_content(PAGE_ID)
storage = page['body']['storage']['value']
version = page['version']['number']
(out / f'pagina_{PAGE_ID}_v{version}_storage.html').write_text(storage, encoding='utf-8')
headings = [(level, re.sub(r'<[^>]+>', '', text).strip())
            for level, text in re.findall(r'<h([1-6])[^>]*>(.*?)</h\1>', storage, flags=re.S)]
attachments = {pid: [{'title': a.get('title'), 'mediaType': a.get('mediaType') or a.get('media_type')}
                     for a in get_page_attachments(pid)]
               for pid in {PAGE_ID, *[item['page_id'] for item in pending]}}

report = {
    'sync_summary_now': changes['summary'],
    'pages_sync_would_process_now': pending,
    'sla_page': {'id': PAGE_ID, 'title': page.get('title'), 'version': version,
                 'version_created_at': page['version'].get('createdAt'), 'storage_chars': len(storage),
                 'headings': headings},
    'attachments_by_page': attachments,
}
(out / 'previo.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps(report, ensure_ascii=False, indent=1))
