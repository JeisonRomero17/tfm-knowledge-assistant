"""Publica texto_operativo.md al final de la sección «Cálculo del cumplimiento
del SLA» de «Cobalto - Gestión de SLA», conservando el contenido vigente.

Garantías:
- Solo se añade el texto operativo; el README y el historial no se publican.
- Antes de actualizar se comprueba que la versión remota y su contenido
  storage coinciden con la copia leída en la comprobación previa (nadie ha
  cambiado la página). Confluence además rechaza la actualización si el número
  de versión no es el siguiente (control de concurrencia).
- Se verifica localmente, con el normalizador del RAG, que el bloque añadido
  produce exactamente el texto aprobado y que el texto anterior no cambia.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -I <este script> <carpeta> [--publish]
Sin --publish solo hace las comprobaciones locales y no envía nada.
"""
import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from backend.app.connectors.confluence import (
    CONFLUENCE_BASE_URL, _request, get_page_content, get_session,
)
from backend.app.services.confluence_normalizer import normalize_confluence_storage

PAGE_ID = '524330'
EXPECTED_VERSION = 5
SECTION_HEADING = '<h3 local-id="05f3506a211c">C&aacute;lculo del cumplimiento del SLA</h3>'
CODE_WORDS = ('OPEN', 'IN_PROGRESS', 'CLOSED', 'RESOLVED')
APPROVED = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_12/propuesta_documentacion_sla/texto_operativo.md')
VERSION_MESSAGE = 'Precisión de las reglas de cálculo del cumplimiento del SLA'

folder = Path(sys.argv[1])
publish = '--publish' in sys.argv
backup = (folder / 'previo' / f'pagina_{PAGE_ID}_v{EXPECTED_VERSION}_storage.html').read_text(encoding='utf-8')


def inline(text):
    """Escapa el texto y marca como código los estados, como en el resto de la página."""
    escaped = html.escape(text, quote=False)
    for word in CODE_WORDS:
        escaped = escaped.replace(f'( {word} )', f'(<code>{word}</code>)')
        escaped = escaped.replace(f'( {word} ', f'(<code>{word}</code> ').replace(f' {word} )', f' <code>{word}</code>)')
        escaped = escaped.replace(f' {word} o ', f' <code>{word}</code> o ').replace(f' {word},', f' <code>{word}</code>,')
    return escaped


def paragraph(text):
    lead, sep, rest = text.partition('. ')
    if sep and len(lead) < 60:
        return f'<p><strong>{inline(lead)}.</strong> {inline(rest)}</p>'
    return f'<p>{inline(text)}</p>'


def fragment_from(approved):
    parts, items = [], []
    for line in approved.splitlines() + ['']:
        if line.startswith('- '):
            items.append(f'<li><p>{inline(line[2:])}</p></li>')
            continue
        if items:
            parts.append('<ul>' + ''.join(items) + '</ul>')
            items = []
        if line.strip():
            parts.append(paragraph(line))
    return ''.join(parts)


def words(text):
    return ' '.join(' '.join(line[2:] if line.startswith('- ') else line for line in text.splitlines()).split())


approved = APPROVED.read_text(encoding='utf-8')
fragment = fragment_from(approved)
new_storage = backup + fragment
checks = {
    'section_heading_present_once': backup.count(SECTION_HEADING) == 1,
    'section_is_last_heading': backup.rfind('<h') == backup.find(SECTION_HEADING),
    'fragment_normalizes_to_approved_text': words(normalize_confluence_storage(fragment)) == words(approved),
    'previous_text_unchanged': words(normalize_confluence_storage(new_storage)).startswith(
        words(normalize_confluence_storage(backup))),
    'no_history_markers': not any(marker in approved for marker in ('D0', 'D7b', 'versión', 'decisión', '[')),
}
report = {'mode': 'publish' if publish else 'dry_run', 'local_checks': checks,
          'fragment_chars': len(fragment), 'new_storage_chars': len(new_storage)}
(folder / 'fragmento_publicado.html').write_text(fragment, encoding='utf-8')
if not all(checks.values()):
    report['result'] = 'aborted: local checks failed'
    print(json.dumps(report, ensure_ascii=False, indent=1))
    sys.exit(1)

if publish:
    current = get_page_content(PAGE_ID)
    remote_version = current['version']['number']
    remote_storage = current['body']['storage']['value']
    report['remote_before'] = {'version': remote_version, 'storage_equals_backup': remote_storage == backup}
    if remote_version != EXPECTED_VERSION or remote_storage != backup:
        report['result'] = 'aborted: the page changed since the read-only check'
        print(json.dumps(report, ensure_ascii=False, indent=1))
        sys.exit(1)
    session = get_session()
    session.headers.update({'Content-Type': 'application/json'})
    response = _request(session, 'PUT', f'{CONFLUENCE_BASE_URL}/wiki/api/v2/pages/{PAGE_ID}', json={
        'id': PAGE_ID, 'status': 'current', 'title': current['title'],
        'body': {'representation': 'storage', 'value': new_storage},
        'version': {'number': remote_version + 1, 'message': VERSION_MESSAGE},
    })
    report['put_status'] = response.status_code
    after = get_page_content(PAGE_ID)
    after_storage = after['body']['storage']['value']
    (folder / f'pagina_{PAGE_ID}_v{after["version"]["number"]}_storage.html').write_text(after_storage, encoding='utf-8')
    after_text = words(normalize_confluence_storage(after_storage))
    report['remote_after'] = {
        'version': after['version']['number'],
        'version_message': (after['version'] or {}).get('message'),
        'previous_text_preserved_as_prefix': after_text.startswith(words(normalize_confluence_storage(backup))),
        'published_text_equals_approved': after_text.endswith(words(approved)),
        'normalized_equals_expected': after_text == words(normalize_confluence_storage(new_storage)),
    }
    report['result'] = 'published'
else:
    report['result'] = 'dry_run: nothing sent'
(folder / ('publicacion.json' if publish else 'ensayo.json')).write_text(
    json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps(report, ensure_ascii=False, indent=1))
