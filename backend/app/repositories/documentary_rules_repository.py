"""Persistencia de la estructura de páginas y de las reglas extraídas (revisión 18).

Tablas (scripts/create_documentary_rules_tables.py):
- assistant_config.confluence_page_structure: clave (page_id, version, storage_sha256), estructura JSONB.
- assistant_config.documentary_rules: clave (page_id, version, storage_sha256, contract_sha256, model),
  reglas JSONB.

Las funciones con `connection` no hacen commit: la transacción la controla quien las invoca (la
sincronización guarda la estructura junto con los fragmentos). Las de lectura y la caché de reglas abren
su propia conexión cuando no reciben una.
"""
import json

from backend.app.repositories.vector_repository import get_connection

SCHEMA = 'assistant_config'
STRUCTURE_TABLE = f'{SCHEMA}.confluence_page_structure'
RULES_TABLE = f'{SCHEMA}.documentary_rules'


def save_page_structure(connection, structure):
    """Guarda la estructura de la versión sincronizada y retira las de otras versiones o contenidos."""
    with connection.cursor() as cursor:
        cursor.execute(f'DELETE FROM {STRUCTURE_TABLE} WHERE page_id = %s AND NOT (version = %s AND storage_sha256 = %s)',
                       (structure['page_id'], structure['version'], structure['storage_sha256']))
        cursor.execute(f'DELETE FROM {RULES_TABLE} WHERE page_id = %s AND NOT (version = %s AND storage_sha256 = %s)',
                       (structure['page_id'], structure['version'], structure['storage_sha256']))
        cursor.execute(
            f'INSERT INTO {STRUCTURE_TABLE} (page_id, version, storage_sha256, structure) VALUES (%s, %s, %s, %s) '
            f'ON CONFLICT (page_id, version, storage_sha256) DO UPDATE SET structure = EXCLUDED.structure',
            (structure['page_id'], structure['version'], structure['storage_sha256'],
             json.dumps(structure, ensure_ascii=False)))


def delete_page_documentary_data(connection, page_id):
    with connection.cursor() as cursor:
        cursor.execute(f'DELETE FROM {RULES_TABLE} WHERE page_id = %s', (str(page_id),))
        cursor.execute(f'DELETE FROM {STRUCTURE_TABLE} WHERE page_id = %s', (str(page_id),))


def _read(sql, params):
    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall()
    finally:
        connection.close()


def page_structures(page_id):
    """Estructuras guardadas de una página: [(version, storage_sha256, estructura)]."""
    rows = _read(f'SELECT version, storage_sha256, structure FROM {STRUCTURE_TABLE} WHERE page_id = %s '
                 f'ORDER BY version DESC', (str(page_id),))
    return [(version, digest, structure if isinstance(structure, dict) else json.loads(structure))
            for version, digest, structure in rows]


def get_rules(key):
    rows = _read(f'SELECT rules FROM {RULES_TABLE} WHERE page_id = %s AND version = %s AND storage_sha256 = %s '
                 f'AND contract_sha256 = %s AND model = %s',
                 (key['page_id'], key['version'], key['storage_sha256'], key['contract_sha256'], key['model']))
    if not rows:
        return None
    value = rows[0][0]
    return value if isinstance(value, dict) else json.loads(value)


def save_rules(key, rules):
    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f'INSERT INTO {RULES_TABLE} (page_id, version, storage_sha256, contract_sha256, model, rules) '
                f'VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (page_id, version, storage_sha256, contract_sha256, '
                f'model) DO UPDATE SET rules = EXCLUDED.rules',
                (key['page_id'], key['version'], key['storage_sha256'], key['contract_sha256'], key['model'],
                 json.dumps(rules, ensure_ascii=False)))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
