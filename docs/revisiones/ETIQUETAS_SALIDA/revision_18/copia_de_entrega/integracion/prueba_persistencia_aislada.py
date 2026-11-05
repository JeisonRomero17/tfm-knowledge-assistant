"""Comprobación de los scripts y la persistencia de la revisión 18 contra una base de pruebas AISLADA.

Requiere un contenedor desechable (sin volumen) de pgvector/pgvector:pg17 en 127.0.0.1:5544, base r18_prueba,
usuario r18 (ver INTEGRACION.md). Se niega a ejecutarse con cualquier otro destino: nunca toca la base activa
(5433). Sin red externa ni LLM: Confluence se sustituye por los HTML congelados de congelado_r3 y la extracción de
reglas por la respuesta grabada de Sol en E3a (2.ª E3); los embeddings no se calculan (página sin fragmentos).

Comprueba, con el código de producción de prototype_r18:
 1. sin las tablas nuevas, la sincronización de una página falla y conserva sus fragmentos anteriores
    (por eso hay que crear las tablas antes de integrar);
 2. create_documentary_rules_tables: crea ambas tablas, es idempotente y, ante una tabla incompatible,
    termina con 2 sin DDL;
 3. backfill_page_structure: la simulación no escribe; --aplicar guarda las 36 estructuras (iguales a las
    congeladas) y es idempotente;
 4. sync_page con las tablas: guarda la estructura en la misma transacción que los fragmentos; una versión nueva
    retira la anterior y sus reglas; un fallo posterior deshace también la estructura;
 5. caché de reglas: la 1.ª consulta extrae y guarda; la 2.ª reutiliza sin llamar al modelo; la versión distinta
    se rechaza; borrar la página retira estructura y reglas.

Uso, desde prototype_r18:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
import contextlib
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

TARGET = {'POSTGRES_HOST': '127.0.0.1', 'POSTGRES_PORT': '5544', 'POSTGRES_DB': 'r18_prueba',
          'POSTGRES_USER': 'r18', 'POSTGRES_PASSWORD': 'r18_prueba_local'}
os.environ.update(TARGET)  # antes de cualquier import del backend; load_dotenv no sobrescribe
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')
for name in ('DOCUMENTARY_EXTRACTION_MODEL', 'DOCUMENTARY_EXTRACTION_EFFORT'):
    os.environ.pop(name, None)
sys.path.insert(0, '.')

import backend.app.repositories.vector_repository as vr  # noqa: E402

R18 = Path('docs/revisiones/ETIQUETAS_SALIDA/revision_18')
FROZEN = R18 / 'e4' / 'seguimiento_c5b' / 'congelado_r3'
E3A = R18 / 'e3' / 'ejecucion_2' / 'salida' / 'e3a'
_original = vr.get_connection


def guarded_connection(*args, **kwargs):
    connection = _original(*args, **kwargs)
    info = connection.info
    if (info.host, str(info.port), info.dbname) != ('127.0.0.1', '5544', 'r18_prueba'):
        connection.close()
        raise SystemExit(f'Destino no aislado: {info.host}:{info.port}/{info.dbname}. No se ejecuta nada.')
    return connection


vr.get_connection = guarded_connection
for module in ('backend.app.repositories.documentary_rules_repository', 'backend.app.services.confluence_sync_service',
               'backend.app.repositories.confluence_sync_repository'):
    __import__(module)
    if hasattr(sys.modules[module], 'get_connection'):
        sys.modules[module].get_connection = guarded_connection

import backend.app.repositories.documentary_rules_repository as repo  # noqa: E402
import backend.app.services.confluence_sync_service as sync  # noqa: E402
import backend.app.services.documentary_rule_service as drs  # noqa: E402
from backend.app.services.confluence_structure_service import structure_from_storage  # noqa: E402
import scripts.backfill_page_structure as backfill  # noqa: E402
import scripts.create_documentary_rules_tables as tables  # noqa: E402
import scripts.init_sync_schema as init_sync  # noqa: E402
import scripts.init_vector_schema as init_vector  # noqa: E402

RESULTS = []


def check(name, condition, detail=''):
    RESULTS.append({'check': name, 'ok': bool(condition), 'detail': detail})
    print(('OK   ' if condition else 'FALLA'), name, detail)


def sql(query, params=None, fetch=True):
    connection = guarded_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(query, params)
            rows = cursor.fetchall() if fetch and cursor.description else None
        connection.commit()
        return rows
    finally:
        connection.close()


def table_exists(name):
    return sql("SELECT to_regclass(%s) IS NOT NULL", (f'assistant_config.{name}',))[0][0]


def quiet(function, *args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = function(*args, **kwargs)
    return result, out.getvalue()


INDEX = json.loads((FROZEN / 'indice.json').read_text(encoding='utf-8'))
HTML = {p['page_id']: (FROZEN / 'paginas' / f'{p["page_id"]}_v{p["version"]}.html').read_text(encoding='utf-8')
        for p in INDEX['pages']}


def fake_page(page_id, version=None):
    page = next(p for p in INDEX['pages'] if p['page_id'] == str(page_id))
    return {'version': {'number': version or page['version']}, 'body': {'storage': {'value': HTML[page['page_id']]}}}


def sync_page_once(page_id, version, html, fail_after_structure=False):
    """sync_page de producción sin red: documento con la estructura de la página y sin fragmentos."""
    structure = structure_from_storage(html, page_id, version, f'Página {page_id}')
    document = {'page_title': f'Página {page_id}', 'version': version, 'updated_at': '2026-11-05T00:00:00+00:00',
                'page_structure': structure}
    patches = [patch.object(sync, 'build_document', lambda **kw: document),
               patch.object(sync, 'is_indexable', lambda doc: False)]
    if fail_after_structure:
        def boom(**kwargs):
            raise RuntimeError('fallo simulado tras guardar la estructura')
        patches.append(patch.object(sync, 'mark_sync_success', boom))
    with contextlib.ExitStack() as stack:
        for item in patches:
            stack.enter_context(item)
        service = sync.ConfluenceSyncService.__new__(sync.ConfluenceSyncService)
        return quiet(service.sync_page, space={'id': 'ESP'}, page={'id': page_id}, pages_by_id={})[0], structure


def main():
    info = guarded_connection()
    info.close()
    # Base equivalente a la activa antes de la revisión 18.
    quiet(init_vector.main)
    quiet(init_sync.main)
    check('esquema base creado en la base aislada',
          sql("SELECT to_regclass('public.knowledge_chunks') IS NOT NULL AND to_regclass('confluence_sync_pages') IS NOT NULL")[0][0])

    # 1. Sin las tablas nuevas: la sincronización falla y conserva los fragmentos previos.
    sql("INSERT INTO knowledge_chunks (chunk_id, source, page_id, text, embedding) VALUES "
        "('previo-1', 'confluence', '900001', 'contenido previo', %s)", (str([0.0] * 1024),), fetch=False)
    try:
        sync_page_once('900001', 2, '<p>Texto de prueba.</p>')
        failed = None
    except Exception as exc:  # noqa: BLE001
        failed = type(exc).__name__ + ': ' + str(exc).splitlines()[0]
    check('sin tablas nuevas, sync_page falla', failed is not None, failed or '')
    check('sin tablas nuevas, conserva los fragmentos previos',
          sql("SELECT count(*) FROM knowledge_chunks WHERE page_id = '900001'")[0][0] == 1)
    check('sin tablas nuevas, registra el error de sincronización',
          sql("SELECT sync_status FROM confluence_sync_pages WHERE page_id = '900001'")[0][0] == 'error')

    # 2. Script de tablas: creación, idempotencia e incompatibilidad.
    code, out = quiet(tables.main)
    check('create_documentary_rules_tables crea las tablas', code == 0 and table_exists('confluence_page_structure')
          and table_exists('documentary_rules'), out.strip())
    code, _ = quiet(tables.main)
    check('create_documentary_rules_tables es idempotente', code == 0)
    sql('DROP TABLE assistant_config.documentary_rules', fetch=False)
    sql('CREATE TABLE assistant_config.documentary_rules (page_id TEXT, rules JSONB)', fetch=False)
    code, out = quiet(tables.main)
    columns = sql("SELECT column_name FROM information_schema.columns WHERE table_schema = 'assistant_config' "
                  "AND table_name = 'documentary_rules' ORDER BY column_name")
    check('tabla incompatible: termina con 2 sin DDL', code == 2 and [c[0] for c in columns] == ['page_id', 'rules'],
          out.strip().splitlines()[0] if out.strip() else '')
    sql('DROP TABLE assistant_config.documentary_rules', fetch=False)
    code, _ = quiet(tables.main)
    check('tras retirar la incompatible, se crea de nuevo', code == 0 and table_exists('documentary_rules'))

    # 3. Backfill: simulación y aplicación con las 36 páginas congeladas.
    for page in INDEX['pages']:
        sql("INSERT INTO confluence_sync_pages (page_id, space_id, page_title, version, sync_status, chunk_count) "
            "VALUES (%s, 'ESP', %s, %s, 'synced', 0)", (page['page_id'], page.get('title'), page['version']), fetch=False)
    with patch('backend.app.connectors.confluence.get_page_content', lambda page_id: fake_page(page_id)):
        _, out = quiet(backfill.main, [])
        stored = sql('SELECT count(*) FROM assistant_config.confluence_page_structure')[0][0]
        check('backfill sin --aplicar no escribe', stored == 0 and '[SIMULACIÓN]' in out)
        _, out = quiet(backfill.main, ['--aplicar'])
        stored = sql('SELECT count(*) FROM assistant_config.confluence_page_structure')[0][0]
        check('backfill --aplicar guarda las 36 estructuras', stored == len(INDEX['pages']) == 36, f'{stored}')
        quiet(backfill.main, ['--aplicar'])
        check('backfill es idempotente', sql('SELECT count(*) FROM assistant_config.confluence_page_structure')[0][0] == 36)
    equal = all(
        repo.page_structures(page['page_id'])[0][2] == structure_from_storage(
            HTML[page['page_id']], page['page_id'], page['version'], page.get('title'))
        and repo.page_structures(page['page_id'])[0][1] == page['storage_sha256']
        for page in INDEX['pages'])
    check('estructuras guardadas iguales a las congeladas (incluido storage_sha256)', equal)

    # 4. sync_page con las tablas: misma transacción, retirada de versiones anteriores y atomicidad.
    result, structure_v2 = sync_page_once('900001', 2, '<p>Texto de prueba.</p>')
    check('con tablas, sync_page termina synced', result['status'] == 'synced')
    check('con tablas, guarda la estructura de la página', [v for v, _, _ in repo.page_structures('900001')] == [2])
    repo.save_rules({'page_id': '900001', 'version': 2, 'storage_sha256': structure_v2['storage_sha256'],
                     'contract_sha256': 'c', 'model': 'm'}, {'rules': []})
    sync_page_once('900001', 3, '<p>Texto de prueba, versión 3.</p>')
    rules_left = sql("SELECT count(*) FROM assistant_config.documentary_rules WHERE page_id = '900001'")[0][0]
    check('una versión nueva retira la estructura y las reglas anteriores',
          [v for v, _, _ in repo.page_structures('900001')] == [3] and rules_left == 0)
    try:
        sync_page_once('900001', 4, '<p>Versión 4.</p>', fail_after_structure=True)
        failed = False
    except Exception:  # noqa: BLE001
        failed = True
    check('un fallo posterior deshace también la estructura (atomicidad)',
          failed and [v for v, _, _ in repo.page_structures('900001')] == [3])

    # 5. Caché de reglas con el almacén de producción (PostgreSQL) y la extracción grabada de E3a.
    v6 = repo.page_structures('524330')[0][2]
    recorded = [json.loads(line) for line in (E3A / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    inputs = [json.loads(line) for line in (E3A / 'entradas.jsonl').read_text(encoding='utf-8').splitlines()]
    reply = next(out_ for in_, out_ in zip(inputs, recorded) if in_['format'] == 'RuleExtraction'
                 and any('"page_id": "524330"' in m.get('content', '') for m in in_['input']))['output_parsed']
    calls = []

    def parse(**kwargs):
        calls.append(kwargs['text_format'].__name__)
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(reply))
    client = SimpleNamespace(responses=SimpleNamespace(parse=parse))
    first, _ = quiet(drs.rules_for_structure, client, v6)
    second, _ = quiet(drs.rules_for_structure, client, v6)
    check('1.ª consulta: extrae una vez y guarda en la caché', calls == ['RuleExtraction']
          and sql("SELECT count(*) FROM assistant_config.documentary_rules WHERE page_id = '524330'")[0][0] == 1,
          f'{len(first.get("rules", []))} reglas')
    check('2.ª consulta: reutiliza la caché sin llamar al modelo', calls == ['RuleExtraction'] and second == first)
    found = drs.structures_for_fragments([{'page_id': '524330', 'version': 6}])
    check('structures_for_fragments lee la estructura guardada', found == [v6])
    try:
        drs.structures_for_fragments([{'page_id': '524330', 'version': 5}])
        mismatch = False
    except drs.DocumentaryVersionMismatch:
        mismatch = True
    check('una versión distinta de la guardada se rechaza', mismatch)
    connection = guarded_connection()
    repo.delete_page_documentary_data(connection, '524330')
    connection.commit(); connection.close()
    check('borrar la página retira estructura y reglas',
          not repo.page_structures('524330') and sql(
              "SELECT count(*) FROM assistant_config.documentary_rules WHERE page_id = '524330'")[0][0] == 0)

    passed = sum(r['ok'] for r in RESULTS)
    print(f'\n{passed}/{len(RESULTS)} comprobaciones superadas')
    Path(__file__).with_name('prueba_persistencia_aislada_resultado.json').write_text(
        json.dumps({'target': {k: v for k, v in TARGET.items() if k != 'POSTGRES_PASSWORD'}, 'results': RESULTS,
                    'passed': passed, 'total': len(RESULTS)}, ensure_ascii=False, indent=1), encoding='utf-8')
    return 0 if passed == len(RESULTS) else 1


if __name__ == '__main__':
    sys.exit(main())
