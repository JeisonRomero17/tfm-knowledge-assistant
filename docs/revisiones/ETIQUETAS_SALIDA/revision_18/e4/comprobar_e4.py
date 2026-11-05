"""E4 (NO EJECUTADO): regresión funcional real con el código final de prototype_r18.

Cinco consultas que ya funcionaban (PLAN.md §E4), una vez cada una, por `OrchestratorService.ask`, en el orden
fijado:
  C1 SQL atlas (conteo filtrado), C2 SQL boreal (conteo), C3 Monday con filtro, C4 RAG general y
  C5 seguimiento conversacional en dos turnos (C5a listado; C5b «¿Y cuántas son en total?», solo si C5a pasa).

Reutiliza el arnés de E3 sin modificarlo (`comprobar_e3.py`): guarda de todas las responses.parse (tarifas, peor caso
antes de cada llamada, 32 000 tokens de salida en Sol, sin reintentos del SDK, respuestas guardadas sin claves),
mismos modelos (`comprobar_e3.ENV`) y almacén documental en memoria.

Aislamiento: el historial de conversación usa la conexión de producción sustituida por una base en memoria (el
código de producción construye, guarda y lee el turno; nada se escribe en assistant_config); una consulta
pendiente de Monday se captura en memoria; PostgreSQL, Confluence y Monday solo en lectura.

Referencias (solo lectura, fijadas en la congelación y comprobadas de nuevo antes de llamar): consultas SQL
independientes en transacción READ ONLY; lectura del tablero Monday por texto visible; fragmentos indexados de la
página de documentación general.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> congelar --autorizado <dir>      (lecturas gratuitas)
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> ejecutar --autorizado <dir_salida> <dir_congelado>
"""
import contextlib
import datetime
import hashlib
import importlib.util
import io
import json
import logging
import os
import shutil
import sys
import time
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('comprobar_e3', HERE.parent / 'e3' / 'comprobar_e3.py')
e3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(e3)

BASE_FROZEN = HERE.parent / 'e3' / 'repeticion_e3b' / 'congelado_r2'  # mismas 36 páginas y versiones
LIMITS = {'max_calls_total': 60, 'max_calls_case': 15, 'budget_usd': 1.50}
RAG_PAGE = {'page_id': '589825', 'version': 2, 'title': 'Procedimiento general de soporte'}

CASES = [
    {'id': 'C1_sql_atlas', 'conversation': 'C1', 'tool': 'sql_query', 'domain': 'atlas',
     'question': '¿Cuántas facturas de Atlas están en estado rechazado?',
     'reference': {'kind': 'count', 'sql': "SELECT COUNT(*) FROM public.invoices WHERE status = 'REJECTED'"},
     'origin': 'E5_R1/comprobacion_C_2026-10-29.md (D16): 12, validado en real'},
    {'id': 'C2_sql_boreal', 'conversation': 'C2', 'tool': 'sql_query', 'domain': 'boreal',
     'question': '¿Cuántos intentos de movimiento hay en Boreal?',
     'reference': {'kind': 'count', 'sql': 'SELECT COUNT(*) FROM public.movement_attempts'},
     'origin': 'EJECUCION_REAL_2026-10-28 ronda 2, caso 4 (101, como seguimiento); aquí como pregunta propia'},
    {'id': 'C3_monday_filtro', 'conversation': 'C3', 'tool': 'monday_search', 'domain': 'boreal',
     'question': '¿Qué tareas del proyecto Boreal tienen prioridad Alta?',
     'reference': {'kind': 'monday', 'project': 'boreal', 'column': 'Prioridad', 'text': 'Alta'},
     'origin': 'LISTADO_MONDAY/ronda_real_2026-10-28 (D19): 3 tareas, validado en real'},
    {'id': 'C4_rag_general', 'conversation': 'C4', 'tool': 'rag_search', 'domain': None,
     'question': 'Según el procedimiento general de soporte, ¿en qué categorías se clasifica inicialmente una incidencia?',
     'reference': {'kind': 'rag', **RAG_PAGE, 'terms': ['Funcional', 'Técnica', 'Acceso', 'Datos']},
     'origin': 'nuevo: no hay un caso RAG general validado en real; hecho literal de la página 589825 v2'},
    {'id': 'C5a_seguimiento_listado', 'conversation': 'C5', 'tool': 'sql_query', 'domain': 'atlas',
     'question': 'Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.',
     'reference': {'kind': 'listing', 'limit': 5, 'excluded_status': 'REJECTED',
                   'sql': "SELECT invoice_number, status FROM public.invoices WHERE status <> 'REJECTED'"},
     'origin': 'POBLACION_CATALOGO/validacion_manual, secuencia 2026-10-29 (pregunta 2), validado en real'},
    {'id': 'C5b_seguimiento_total', 'conversation': 'C5', 'tool': 'sql_query', 'domain': 'atlas', 'after': 'C5a_seguimiento_listado',
     'question': '¿Y cuántas son en total?',
     'reference': {'kind': 'count', 'sql': "SELECT COUNT(*) FROM public.invoices WHERE status <> 'REJECTED'"},
     'origin': 'misma secuencia (pregunta 3): 18, validado en real'},
]


def code_version():
    current = e3.code_version()
    current[Path(__file__).resolve().relative_to(e3.ROOT).as_posix()] = e3.lf_sha256(__file__)
    return current


# ---------------------------------------------------------------- referencias (solo lectura)

def _read_only(queries):
    from backend.app.repositories.vector_repository import get_connection
    connection = get_connection()
    connection.read_only = True
    try:
        out = []
        with connection.cursor() as cursor:
            for sql, params in queries:
                cursor.execute(sql, params)
                out.append(cursor.fetchall())
        return out
    finally:
        connection.rollback()
        connection.close()


def sql_references():
    queries = [(case['reference']['sql'], None) for case in CASES if case['reference']['kind'] in ('count', 'listing')]
    queries.append(('SELECT COUNT(*), COUNT(*) FILTER (WHERE domain IS NULL), MIN(version), MAX(version) '
                    'FROM knowledge_chunks WHERE page_id = %s', (RAG_PAGE['page_id'],)))
    results = iter(_read_only(queries))
    refs = {}
    for case in CASES:
        kind = case['reference']['kind']
        if kind == 'count':
            refs[case['id']] = {'count': int(next(results)[0][0])}
        elif kind == 'listing':
            refs[case['id']] = {'rows': sorted([str(n), str(s)] for n, s in next(results))}
    chunks, general, low, high = next(results)[0]
    refs['C4_rag_general'] = {'chunks': int(chunks), 'chunks_domain_null': int(general),
                              'versions': [low, high]}
    return refs


def monday_reference(project, column_title, text):
    """Como LISTADO_MONDAY/ronda_real_2026-10-28/reference_d19.py: texto visible, sin índices ni label_ids."""
    from backend.app.connectors.monday import get_board, get_boards
    from backend.app.services.monday_service import extract_monday_project_domain, normalize_text
    summary = next(b for b in get_boards()
                   if normalize_text(extract_monday_project_domain(b.get('description')) or '') == normalize_text(project))
    board = get_board(str(summary['id']))
    column = [c for c in board['columns'] if c['title'] == column_title]
    if len(column) != 1:
        raise SystemExit(f'Monday: la columna {column_title!r} no es única.')
    items = board.get('items_page', {}).get('items', []) or board.get('items', [])
    matching = sorted(str(i['id']) for i in items
                      if any(str(v['id']) == str(column[0]['id']) and v.get('text') == text for v in i['column_values']))
    return {'board_id': str(board['id']), 'board_item_count': len(items), 'matching_item_ids': matching}


def all_references(monday=None):
    refs = sql_references()
    case = next(c for c in CASES if c['reference']['kind'] == 'monday')['reference']
    refs['C3_monday_filtro'] = (monday or monday_reference)(case['project'], case['column'], case['text'])
    return refs


def references_usable(refs):
    """Las referencias deben poder decidir cada caso; si no, se detiene antes de llamar."""
    problems = []
    if refs['C4_rag_general']['chunks'] == 0 or refs['C4_rag_general']['chunks_domain_null'] != refs['C4_rag_general']['chunks']:
        problems.append('la página de documentación general no está indexada como general (domain NULL)')
    if not refs['C3_monday_filtro']['matching_item_ids']:
        problems.append('el filtro Monday de referencia no tiene coincidencias')
    if len(refs['C5a_seguimiento_listado']['rows']) < 5:
        problems.append('menos de 5 facturas no rechazadas')
    return problems


# ---------------------------------------------------------------- congelación (sin LLM)

def congelar(out_dir, base=BASE_FROZEN, references=None):
    out, base = Path(out_dir), Path(base)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    source = json.loads((base / 'indice.json').read_text(encoding='utf-8'))
    e3.frozen_structures(base, source)
    if not any(p['page_id'] == RAG_PAGE['page_id'] and p['version'] == RAG_PAGE['version'] for p in source['pages']):
        raise SystemExit('La página de documentación general no está en la versión prevista.')
    refs = references() if references else all_references()
    problems = references_usable(refs)
    if problems:
        raise SystemExit('Referencias no utilizables: ' + '; '.join(problems))
    (out / 'paginas').mkdir(parents=True)
    for page in source['pages']:
        name = f'{page["page_id"]}_v{page["version"]}.html'
        shutil.copyfile(base / 'paginas' / name, out / 'paginas' / name)
    index = {'code': code_version(), 'pages': source['pages'], 'cases': CASES, 'references': refs,
             'models_env': e3.ENV, 'limits': LIMITS, 'frozen_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
             'base_frozen': {'dir': base.name, 'indice_sha256': e3.lf_sha256(base / 'indice.json')}}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'pages': len(index['pages']), 'references': refs}, ensure_ascii=False))
    return index


# ---------------------------------------------------------------- historial en memoria (contrato de producción)

class MemoryConversationDB:
    """Sustituye a get_connection en conversation_context_service: mismo SQL de producción sobre una lista."""

    def __init__(self):
        self.rows, self.loads = [], []

    def __call__(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self

    def execute(self, sql, params):
        text = ' '.join(sql.split())
        if text.startswith('INSERT INTO assistant_config.conversation_turns'):
            conversation_id, payload = params
            self.rows.append((len(self.rows) + 1, conversation_id, datetime.datetime.now(datetime.timezone.utc),
                              json.loads(json.dumps(payload.obj, ensure_ascii=False, default=str))))
            self._result = []
        elif text.startswith('SELECT created_at, payload FROM assistant_config.conversation_turns'):
            selected = sorted((r for r in self.rows if r[1] == params[0]), key=lambda r: r[0], reverse=True)[:4]
            self.loads.append({'conversation_id': params[0], 'turns': len(selected)})
            self._result = [(r[2], r[3]) for r in selected]
        else:
            raise RuntimeError('SQL no previsto en el historial en memoria.')

    def fetchall(self):
        return self._result


# ---------------------------------------------------------------- un turno por el orquestador

def run_turn(question, conversation_id, out, guard, structures, conversations, orchestrator_factory=None):
    import backend.app.services.conversation_context_service as ccs
    import backend.app.services.documentary_rule_service as drs
    import backend.app.services.orchestrator_service as om
    pending = []

    def create_pending(*args, **kwargs):
        pending.append(sorted(kwargs))
        return f'memoria-{len(pending)}'
    log = io.StringIO()
    handler = logging.StreamHandler(log)
    logging.getLogger().addHandler(handler)
    response, error, started = None, None, time.time()
    try:
        with patch.dict(os.environ, e3.ENV), patch.object(drs, 'STORE', e3.MemoryStore(structures)), \
                patch.object(ccs, 'get_connection', conversations), patch.object(om, 'create_pending_query', create_pending), \
                guard.installed(), contextlib.redirect_stdout(log):
            orchestrator = (orchestrator_factory or om.OrchestratorService)()
            try:
                response = orchestrator.ask(question, conversation_id=conversation_id)
            except Exception as exc:  # noqa: BLE001 - incluidos los límites del arnés
                error = f'{type(exc).__name__}: {exc}'
    finally:
        logging.getLogger().removeHandler(handler)
    (out / 'log.txt').write_text(log.getvalue(), encoding='utf-8')
    (out / 'respuesta.json').write_text(json.dumps(response, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    return {'response': response, 'error': error, 'seconds': round(time.time() - started, 1), 'pending': pending,
            'log': log.getvalue()}


# ---------------------------------------------------------------- evaluación

def _steps(response):
    return list(((response or {}).get('steps') or {}).values())


def _dicts(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _dicts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _dicts(item)


def evaluate(case, result, reference, guard):
    response = result['response'] or {}
    steps = _steps(response)
    answer = response.get('answer') or ''
    tool_steps = [s for s in steps if s.get('tool') == case['tool']]
    checks = {
        'sin_error': result['error'] is None,
        'estado_success': response.get('status') == 'success',
        'sin_paso_fallido': bool(steps) and all(s.get('status') == 'success' for s in steps),
        'herramienta_y_dominio_esperados': bool(tool_steps) and all(s.get('domain') == case['domain'] for s in tool_steps)
        and all(s.get('tool') == case['tool'] for s in steps),
        'sin_llamadas_documentales': not any(r.get('format') in e3.DOCUMENTARY_FORMATS for r in guard.records),
        'sin_consulta_pendiente': not result['pending'],
        'respuesta_publicada': bool(answer.strip()) and not response.get('error'),
    }
    data = (tool_steps[0].get('result') if tool_steps else None) or {}
    kind = case['reference']['kind']
    if kind == 'count':
        rows = data.get('rows') or []
        values = [v for row in rows for v in row.values() if isinstance(v, int) and not isinstance(v, bool)]
        checks['resultado_igual_referencia'] = len(rows) == 1 and values == [reference['count']]
        checks['respuesta_contiene_el_valor'] = str(reference['count']) in answer
    elif kind == 'listing':
        rows = data.get('rows') or []
        reference_rows = {tuple(r) for r in reference['rows']}
        pairs = [(str(r.get('invoice_number')), str(r.get('status'))) for r in rows]
        checks['filas_pedidas'] = len(rows) == case['reference']['limit']
        checks['filas_de_la_referencia'] = bool(pairs) and all(p in reference_rows for p in pairs)
        checks['sin_estado_excluido'] = all(s != case['reference']['excluded_status'] for _, s in pairs)
        checks['respuesta_contiene_cada_fila'] = bool(pairs) and all(n in answer and s in answer for n, s in pairs)
    elif kind == 'monday':
        item_ids = sorted(str(s.get('metadata', {}).get('item_id')) for s in response.get('sources') or []
                          if s.get('source') == 'monday')
        # search_by_column_filters devuelve filters como lista resuelta y sin text_search; la búsqueda léxica,
        # un diccionario project/status/priority/group y text_search.
        checks['filtro_por_columna'] = (isinstance(data.get('filters'), list) and bool(data['filters'])
                                        and 'text_search' not in data and data.get('truncated') is False)
        checks['tareas_iguales_a_referencia'] = item_ids == reference['matching_item_ids']
    elif kind == 'rag':
        pages = {str(d.get('page_id')) for d in _dicts(data) if d.get('page_id') is not None}
        titles = {s.get('title') for s in response.get('sources') or [] if s.get('source') == 'confluence'}
        checks['pagina_recuperada'] = case['reference']['page_id'] in pages
        checks['pagina_citada_como_fuente'] = case['reference']['title'] in titles
        checks['respuesta_contiene_cada_categoria'] = all(t.casefold() in answer.casefold() for t in case['reference']['terms'])
    return checks


# ---------------------------------------------------------------- ejecución (llamadas reales)

def ejecutar(out_dir, frozen_dir, fetch=None, references=None, orchestrator_factory=None):
    out, frozen_dir = Path(out_dir), Path(frozen_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido: una sola ejecución.')
    index = json.loads((frozen_dir / 'indice.json').read_text(encoding='utf-8'))
    current = code_version()
    changed = sorted(p for p in set(index['code']) | set(current) if index['code'].get(p) != current.get(p))
    if changed:
        raise SystemExit(f'El código cambió desde la congelación: {changed[:5]}')
    if fetch is None:
        from backend.app.connectors.confluence import get_page_content as fetch
    for page in index['pages']:
        remote = (fetch(page['page_id']).get('version') or {}).get('number')
        if remote != page['version']:
            raise SystemExit(f'{page["page_id"]}: Confluence está en la versión {remote}; congelada {page["version"]}.')
    refs = (references or all_references)()
    if refs != index['references']:
        raise SystemExit('Las referencias cambiaron desde la congelación: ' + json.dumps(
            {k: [index['references'].get(k), refs.get(k)] for k in refs if refs.get(k) != index['references'].get(k)},
            ensure_ascii=False))
    structures = e3.frozen_structures(frozen_dir, index)
    out.mkdir(parents=True)
    conversations = MemoryConversationDB()
    ids = {case['conversation']: str(uuid.uuid4()) for case in CASES}
    summary = {'phase': 'E4', 'code_sha256': hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest(),
               'cases': {}, 'calls': 0, 'cost_usd': 0.0}
    stopped = None
    for case in CASES:
        if stopped:
            summary['cases'][case['id']] = {'skipped': f'no ejecutado: {stopped}'}
            continue
        if case.get('after') and not summary['cases'].get(case['after'], {}).get('passes'):
            summary['cases'][case['id']] = {'skipped': f'no ejecutado: {case["after"]} no pasa'}
            continue
        remaining_calls = LIMITS['max_calls_total'] - summary['calls']
        remaining_usd = round(LIMITS['budget_usd'] - summary['cost_usd'], 6)
        case_out = out / case['id']
        case_out.mkdir()
        guard = e3.Guard(case_out, max_calls=min(LIMITS['max_calls_case'], remaining_calls), budget_usd=remaining_usd)
        loads_before = len(conversations.loads)
        result = run_turn(case['question'], ids[case['conversation']], case_out, guard, structures, conversations,
                          orchestrator_factory)
        checks = evaluate(case, result, index['references'][case['id']], guard)
        loads = conversations.loads[loads_before:]
        if case.get('after'):
            checks['historial_del_turno_anterior_cargado'] = bool(loads) and loads[-1]['turns'] >= 1
        summary['calls'] += guard.calls
        summary['cost_usd'] = round(summary['cost_usd'] + guard.cost, 6)
        summary['cases'][case['id']] = {
            'passes': all(checks.values()), 'checks': checks, 'calls': guard.calls, 'cost_usd': round(guard.cost, 6),
            'seconds': result['seconds'], 'error': result['error'], 'pending_in_memory': result['pending'],
            'history_loads': loads, 'calls_by_format': [[r['model'], r['format']] for r in guard.records],
            'executed_sql': [((s.get('result') or {}).get('generated_sql')) for s in _steps(result['response'])
                             if s.get('tool') == 'sql_query']}
        if result['error'] and result['error'].startswith('E3Limit'):
            stopped = f'límite del arnés en {case["id"]} ({result["error"]})'
    summary['history_rows_in_memory'] = len(conversations.rows)
    summary['passes'] = all(c.get('passes') for c in summary['cases'].values())
    summary['stopped'] = stopped
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({k: (v if k != 'cases' else {c: {x: d.get(x) for x in ('passes', 'checks', 'calls', 'cost_usd', 'skipped')}
                                                   for c, d in v.items()}) for k, v in summary.items()},
                     ensure_ascii=False, indent=1, default=str))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'congelar' and sys.argv[2] == '--autorizado':
        congelar(sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: comprobar_e4.py congelar --autorizado <dir> | ejecutar --autorizado <dir_salida> '
                         '<dir_congelado>. Sin autorización no se lee ni se llama a nada.')
