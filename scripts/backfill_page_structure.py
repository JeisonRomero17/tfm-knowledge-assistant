"""
Migración de la revisión 18: guarda la estructura de las páginas ya sincronizadas sin regenerar
fragmentos ni embeddings.

Para cada página con sincronización correcta en confluence_sync_pages, descarga su HTML de
almacenamiento, comprueba que la versión remota coincide con la sincronizada (si no, la omite e informa:
la sincronización normal la actualizará con sus fragmentos) y guarda su estructura. No modifica
fragmentos, embeddings ni el registro de sincronización.

Por defecto solo informa (--dry-run). Con --aplicar escribe. Requiere antes
scripts/create_documentary_rules_tables.py.

Uso, desde prototype/ (NO ejecutado en la revisión 18 sin autorización):
    python -m scripts.backfill_page_structure            # informe, sin escribir
    python -m scripts.backfill_page_structure --aplicar
"""
import sys


def main(argv):
    from backend.app.connectors.confluence import extract_storage, get_page_content
    from backend.app.repositories.documentary_rules_repository import save_page_structure
    from backend.app.repositories.vector_repository import get_connection
    from backend.app.services.confluence_structure_service import structure_from_storage
    apply = '--aplicar' in argv
    connection = get_connection()
    report = {'saved': [], 'skipped': []}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT page_id, version, page_title FROM confluence_sync_pages WHERE sync_status = 'synced'")
            pages = cursor.fetchall()
        for page_id, version, title in pages:
            page = get_page_content(page_id)
            remote = (page.get('version') or {}).get('number')
            if remote != version:
                report['skipped'].append({'page_id': page_id, 'synced_version': version, 'remote_version': remote})
                continue
            structure = structure_from_storage(extract_storage(page), page_id, version, title)
            if apply:
                save_page_structure(connection, structure)
            report['saved'].append({'page_id': page_id, 'version': version, 'blocks': len(structure['blocks'])})
        if apply:
            connection.commit()
        else:
            connection.rollback()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    print(('[APLICADO]' if apply else '[SIMULACIÓN]'), report)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
