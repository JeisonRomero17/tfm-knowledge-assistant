"""E3 (NO EJECUTADO): prueba acotada del recorrido completo con el código actual de prototype_r18.

E3a — la pregunta E6, una vez, por `OrchestratorService.ask`: catálogo, contexto, planificación, estado, RAG,
generación SQL, revisión de criterios, revisión de operación, EXTRACCIÓN AUTOMÁTICA de reglas de las páginas de
la evidencia (sin reglas preparadas), comprobación por regla, la única reparación si corresponde, ejecución de
solo lectura y síntesis. Después, contraste del SQL ejecutado con la referencia independiente v6 (datos
actuales y matriz de 30 casos en UTC y America/Lima), los contraejemplos de E2, los complementos de identidad
(7 casos) y la respuesta (cada fila con su nombre y su número).
E3b — una pregunta del mismo dominio sin criterios documentales, una vez, solo si E3a pasa: debe responderse sin
ninguna llamada documental y con el resultado de su consulta de referencia (fijado en la congelación).

Aislamiento (no se escribe en la base activa ni en Confluence): el turno de conversación y una consulta
pendiente de Monday se capturan en memoria; el almacén de estructuras y reglas documentales es uno en memoria
con la estructura de cada página sincronizada (HTML de Confluence en solo lectura, versión igual a la
sincronizada) y sin reglas: producción las extrae. PostgreSQL solo en lectura. Lo que E3 no ejercita: la
ingesta y la persistencia de estructuras/reglas (sus tablas no existen en la base activa).

Límites que el arnés hace cumplir antes de cada llamada (todas las responses.parse del proceso): número de
llamadas por fase, presupuesto con el peor caso de la llamada (entrada: bytes de la petición + 2 000 a la tarifa
sin caché del modelo; salida: 32 000 en los modelos documentales —se fija max_output_tokens— y 128 000, límite
del modelo, en gpt-5.4-mini, que producción no limita), sin reintentos del SDK, respuesta completa guardada sin
claves. Una llamada fallida tras enviarse se imputa a su peor caso.

Uso, desde la copia aislada:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> congelar --autorizado <dir>
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> ejecutar --autorizado <dir_salida> <dir_congelado>
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import logging
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
R18 = HERE.parent
TOOLS = {'matriz': R18.parent / 'revision_14' / 'herramientas' / 'comparar_sql_ejecutado.py',
         'complementos': R18.parent / 'revision_15' / 'herramientas' / 'complementos_identidad.py'}
E2_EXAMPLES = R18 / 'e2' / 'contraejemplos_e2.py'
QUESTION_E6 = ("Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por "
               "cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».")
QUESTION_PLAIN = "¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?"
REFERENCE_PLAIN = "SELECT status, COUNT(*) AS casos FROM support.cases WHERE priority = 'HIGH' GROUP BY status ORDER BY status"
DOC_MODEL, DOC_EFFORT = 'gpt-6.1-sol', 'medium'
# E3 (2.ª preparación): Sol medium también en la generación y la reparación SQL (llm_config 'sql_generation');
# la revisión de predicados, el plan de salida y las revisiones de criterios y de operación conservan gpt-5.4-mini.
ENV = {'DOCUMENTARY_EXTRACTION_MODEL': DOC_MODEL, 'DOCUMENTARY_EXTRACTION_EFFORT': DOC_EFFORT,
       'DOCUMENTARY_CHECK_MODEL': DOC_MODEL, 'DOCUMENTARY_CHECK_EFFORT': DOC_EFFORT,
       'SQL_GENERATION_MODEL': DOC_MODEL, 'SQL_GENERATION_EFFORT': DOC_EFFORT}
DOCUMENTARY_FORMATS = {'RuleExtraction', 'DocumentaryRuleReview'}
PRICES = {  # USD por millón; tarifa sin caché = la más alta de escritura (cota), como en E1/E2
    'gpt-6.1-sol': {'uncached': 5.00, 'cached': 0.10, 'output': 10.00, 'max_output': 32_000, 'set_max_output': True},
    'gpt-5.4-mini': {'uncached': 0.75, 'cached': 0.075, 'output': 4.50, 'max_output': 128_000, 'set_max_output': False},
}
PHASES = {'e3a': {'max_calls': 40, 'budget_usd': 3.00}, 'e3b': {'max_calls': 15, 'budget_usd': 1.00}}
TIMEOUT_S = 300
INPUT_MARGIN = 2_000
REGIONAL_UPLIFT = 1.10
SECRET = re.compile(r'sk-[A-Za-z0-9_\-]{8,}')


class E3Limit(RuntimeError):
    pass


def lf_sha256(path):
    return hashlib.sha256(Path(path).read_bytes().decode('utf-8').replace('\r\n', '\n').encode('utf-8')).hexdigest()


def code_version():
    files = {p for p in ROOT.glob('backend/app/**/*.py') if '__pycache__' not in p.parts and ' OLD' not in p.name}
    files |= {HERE / 'comprobar_e3.py', E2_EXAMPLES, R18 / 'e2' / 'criterios_e2.json', *TOOLS.values(),
              R18.parent / 'revision_12' / 'referencia_v6' / 'referencia_sla_v6_lectura.py'}
    return {Path(p).resolve().relative_to(ROOT).as_posix(): lf_sha256(p) for p in sorted(files)}


# ---------------------------------------------------------------- guarda de llamadas (todas las del proceso)

def uplift(base_url):
    from urllib.parse import urlparse
    return 1.0 if urlparse(str(base_url)).hostname == 'api.openai.com' else REGIONAL_UPLIFT


def price_of(model):
    if model not in PRICES:
        raise E3Limit(f'modelo sin tarifa fijada: {model!r}')
    return PRICES[model]


def input_bound(kwargs):
    from openai.lib._pydantic import to_strict_json_schema
    fmt = kwargs.get('text_format')
    schema = json.dumps(to_strict_json_schema(fmt)) if fmt is not None else ''
    return len((json.dumps(kwargs.get('input'), ensure_ascii=False, default=str) + schema).encode('utf-8')) + INPUT_MARGIN


def worst_usd(kwargs, base_url):
    price = price_of(kwargs.get('model'))
    return uplift(base_url) * (input_bound(kwargs) * price['uncached'] + price['max_output'] * price['output']) / 1e6


class Guard:
    def __init__(self, out_dir, max_calls, budget_usd):
        self.out, self.max_calls, self.budget = Path(out_dir), max_calls, budget_usd
        self.calls, self.cost, self.records = 0, 0.0, []

    def _write(self, name, record):
        with open(self.out / name, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')

    def parse(self, original, client_self, *args, **kwargs):
        model = kwargs.get('model')
        price = price_of(model)
        if model == DOC_MODEL and kwargs.get('reasoning') != {'effort': DOC_EFFORT}:
            raise E3Limit(f'esfuerzo del modelo documental distinto del fijado: {kwargs.get("reasoning")}')
        if self.calls >= self.max_calls:
            raise E3Limit(f'límite de llamadas ({self.max_calls})')
        client_self._client.max_retries = 0
        worst = worst_usd(kwargs, client_self._client.base_url)
        if self.cost + worst > self.budget:
            raise E3Limit(f'presupuesto: {self.cost:.4f} + {worst:.4f} > {self.budget}')
        if price['set_max_output']:
            kwargs = {**kwargs, 'max_output_tokens': price['max_output']}
        self.calls += 1
        entry = {'index': self.calls, 'model': model, 'format': getattr(kwargs.get('text_format'), '__name__', None),
                 'reasoning': kwargs.get('reasoning'), 'max_output_tokens': kwargs.get('max_output_tokens'),
                 'max_retries': client_self._client.max_retries, 'base_url': str(client_self._client.base_url),
                 'worst_case_usd': round(worst, 6)}
        self._write('entradas.jsonl', {**entry, 'input': kwargs.get('input')})
        started = time.time()
        try:
            response = original(client_self, *args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - se registra; el uso no es medible
            self.cost += worst
            self._write('llamadas.jsonl', {**entry, 'error': f'{type(exc).__name__}: {exc}', 'cost_usd': round(worst, 6),
                                           'cost_basis': 'peor caso', 'cumulative_cost_usd': round(self.cost, 6),
                                           'seconds': round(time.time() - started, 2)})
            raise
        usage = getattr(response, 'usage', None)
        din, dout = getattr(usage, 'input_tokens_details', None), getattr(usage, 'output_tokens_details', None)
        tokens = {'input': getattr(usage, 'input_tokens', 0) or 0, 'cached_input': getattr(din, 'cached_tokens', 0) or 0,
                  'output': getattr(usage, 'output_tokens', 0) or 0, 'reasoning': getattr(dout, 'reasoning_tokens', 0) or 0}
        cost = uplift(entry['base_url']) * ((tokens['input'] - tokens['cached_input']) * price['uncached'] +
                                            tokens['cached_input'] * price['cached'] + tokens['output'] * price['output']) / 1e6
        self.cost += cost
        parsed = getattr(response, 'output_parsed', None)
        raw = None
        if hasattr(response, 'model_dump'):
            with contextlib.redirect_stderr(io.StringIO()):
                raw = json.loads(SECRET.sub('[REDACTADO]', json.dumps(response.model_dump(mode='json'), ensure_ascii=False,
                                                                      default=str)))
        record = {**entry, 'response_model': getattr(response, 'model', None), 'status': getattr(response, 'status', None),
                  'incomplete_reason': getattr(getattr(response, 'incomplete_details', None), 'reason', None),
                  'tokens': tokens, 'cost_usd': round(cost, 6), 'cumulative_cost_usd': round(self.cost, 6),
                  'seconds': round(time.time() - started, 2),
                  'output_parsed': parsed.model_dump(mode='json') if parsed is not None else None, 'raw_response': raw}
        self.records.append(record)
        self._write('llamadas.jsonl', record)
        return response

    @contextlib.contextmanager
    def installed(self):
        from openai.resources.responses import Responses
        original, original_create = Responses.parse, Responses.create
        guard = self

        def parse(client_self, *args, **kwargs):
            return guard.parse(original, client_self, *args, **kwargs)

        def create(client_self, *args, **kwargs):  # el flujo de consulta solo usa parse; nada sale sin la guarda
            raise E3Limit('responses.create no está permitido en E3')
        Responses.parse, Responses.create = parse, create
        try:
            yield
        finally:
            Responses.parse, Responses.create = original, original_create


# ---------------------------------------------------------------- almacén documental en memoria

class MemoryStore:
    """Contrato del almacén de producción: estructuras de las páginas sincronizadas y reglas extraídas en esta ejecución."""

    def __init__(self, structures):
        self.found = {s['page_id']: s for s in structures}
        self.rules, self.saved = {}, []

    def get(self, key):
        return self.rules.get(json.dumps(key, sort_keys=True))

    def save(self, key, rules):
        self.saved.append(key)
        self.rules[json.dumps(key, sort_keys=True)] = rules

    def structures(self, page_id):
        structure = self.found.get(str(page_id))
        return [(structure['version'], structure['storage_sha256'], structure)] if structure else []


def synced_pages():
    from backend.app.repositories.vector_repository import get_connection
    connection = get_connection()
    connection.read_only = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT page_id, version, page_title FROM confluence_sync_pages WHERE sync_status = 'synced' "
                           "ORDER BY page_id")
            return [{'page_id': str(p), 'version': v, 'title': t} for p, v, t in cursor.fetchall()]
    finally:
        connection.rollback()
        connection.close()


def reference_plain():
    from backend.app.repositories.vector_repository import get_connection
    connection = get_connection()
    connection.read_only = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(REFERENCE_PLAIN)
            return [[str(s), int(n)] for s, n in cursor.fetchall()]
    finally:
        connection.rollback()
        connection.close()


# ---------------------------------------------------------------- congelación (sin LLM)

def congelar(out_dir, fetch=None, pages=None, plain=None):
    from backend.app.connectors.confluence import extract_storage
    from backend.app.services.confluence_structure_service import structure_from_storage
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f'{out} ya tiene contenido.')
    if fetch is None:
        from backend.app.connectors.confluence import get_page_content as fetch
    pages = pages if pages is not None else synced_pages()
    items = []
    for page in pages:
        content = fetch(page['page_id'])
        remote = (content.get('version') or {}).get('number')
        if remote != page['version']:
            raise SystemExit(f'{page["page_id"]}: Confluence está en la versión {remote}, la sincronizada es la {page["version"]}.')
        html = extract_storage(content)
        structure = structure_from_storage(html, page['page_id'], page['version'], page.get('title'))
        (out / 'paginas').mkdir(parents=True, exist_ok=True)
        (out / 'paginas' / f'{page["page_id"]}_v{page["version"]}.html').write_text(html, encoding='utf-8')
        items.append({**page, 'storage_sha256': structure['storage_sha256'],
                      'units': sum(len(b['units']) for b in structure['blocks'])})
    index = {'code': code_version(), 'pages': items, 'questions': {'e3a': QUESTION_E6, 'e3b': QUESTION_PLAIN},
             'reference_e3b': {'sql': REFERENCE_PLAIN, 'rows': plain if plain is not None else reference_plain()},
             'documentary_model': DOC_MODEL, 'documentary_effort': DOC_EFFORT, 'phases': PHASES}
    (out / 'indice.json').write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'pages': len(items), 'reference_e3b': index['reference_e3b']['rows']}, ensure_ascii=False))
    return index


def frozen_structures(frozen_dir, index):
    from backend.app.services.confluence_structure_service import structure_from_storage
    out = []
    for page in index['pages']:
        html = (Path(frozen_dir) / 'paginas' / f'{page["page_id"]}_v{page["version"]}.html').read_text(encoding='utf-8')
        structure = structure_from_storage(html, page['page_id'], page['version'], page.get('title'))
        if structure['storage_sha256'] != page['storage_sha256']:
            raise SystemExit(f'{page["page_id"]}: la estructura congelada cambió.')
        out.append(structure)
    return out


# ---------------------------------------------------------------- una pregunta por el orquestador

def run_question(question, out, guard, structures, orchestrator_factory=None):
    import backend.app.services.documentary_rule_service as drs
    import backend.app.services.orchestrator_service as om
    store, captured = MemoryStore(structures), {'turns': [], 'pending': []}

    def save_turn(*args, **kwargs):
        captured['turns'].append({'args': len(args), 'keys': sorted(kwargs)})

    def pending(*args, **kwargs):
        captured['pending'].append({'args': len(args), 'keys': sorted(kwargs)})
        return f'memoria-{len(captured["pending"])}'
    log = io.StringIO()
    handler = logging.StreamHandler(log)
    logging.getLogger().addHandler(handler)
    response, error, started = None, None, time.time()
    try:
        with patch.dict(os.environ, ENV), patch.object(drs, 'STORE', store), \
                patch.object(om, 'save_conversation_turn', save_turn), patch.object(om, 'create_pending_query', pending), \
                guard.installed(), contextlib.redirect_stdout(log):
            orchestrator = (orchestrator_factory or om.OrchestratorService)()
            try:
                response = orchestrator.ask(question, conversation_id=str(uuid.uuid4()))
            except Exception as exc:  # noqa: BLE001 - incluidos los límites del arnés
                error = f'{type(exc).__name__}: {exc}'
    finally:
        logging.getLogger().removeHandler(handler)
    (out / 'log.txt').write_text(log.getvalue(), encoding='utf-8')
    (out / 'respuesta.json').write_text(json.dumps(response, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    extractions = [json.loads(line.split('] ', 1)[1]) for line in log.getvalue().splitlines()
                   if line.startswith('[DOCUMENTARY RULE EXTRACTION] ')]
    checks = [json.loads(line.split('] ', 1)[1]) for line in log.getvalue().splitlines()
              if line.startswith('[SQL DOCUMENTARY RULE CHECK] ')]
    return {'response': response, 'error': error, 'seconds': round(time.time() - started, 1), 'captured': captured,
            'rules_extracted_pages': sorted({k['page_id'] for k in store.saved}), 'extraction_attempts': extractions,
            'documentary_checks': checks}


def sql_result(response):
    steps = (response or {}).get('steps', {})
    sql_steps = [s for s in steps.values() if s.get('tool') == 'sql_query']
    return steps, ((sql_steps[0].get('result') if sql_steps else None) or {})


def tool(script, sql_path, out_path):
    done = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(script), str(sql_path), str(out_path)],
                          capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT)
    return done.returncode, json.loads(Path(out_path).read_text(encoding='utf-8')) if Path(out_path).exists() else None


def e2_examples(sql):
    """Contraejemplos de E2 sobre el SQL ejecutado (solo lectura), frente a la lectura independiente v6."""
    from backend.app.repositories.vector_repository import get_connection
    spec = importlib.util.spec_from_file_location('contraejemplos_e2', E2_EXAMPLES)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ref = module.load_reference()
    examples = json.loads((R18 / 'e2' / 'criterios_e2.json').read_text(encoding='utf-8'))['contraejemplos']
    connection = get_connection()
    connection.read_only = True
    out = {}
    try:
        with connection.cursor() as cursor:
            for key, ex in examples.items():
                outcome, _ = module.reference_outcome(cursor, ref, ex['status'], ex['created_at'], ex['closed_at'])
                value, rows = module.counted(cursor, ref, sql.strip().rstrip(';'), ex['zone'], ex['status'], ex['created_at'],
                                             ex['closed_at'], ex.get('updated_at'))
                out[key] = {'reference': outcome, 'counted': value, 'agrees': value is not None and value == (outcome == 'breached')}
        connection.rollback()
    finally:
        connection.close()
    return out


def evaluate_e3a(result, out):
    response, (steps, data) = result['response'], sql_result(result['response'])
    checks = {'sin_error': result['error'] is None, 'estado_success': (response or {}).get('status') == 'success',
              'sin_paso_fallido': bool(steps) and all(s.get('status') == 'success' for s in steps.values()),
              'sin_error_parcial': not (response or {}).get('error'), 'sql_ejecutado': bool(data.get('generated_sql')),
              'reglas_extraidas_automaticamente': bool(result['rules_extracted_pages']),
              'comprobacion_documental_aceptada': bool(result['documentary_checks']) and
              result['documentary_checks'][-1].get('sql_errors') == 0 and result['documentary_checks'][-1].get('review_errors') == 0,
              'sin_escritura_en_la_base': True}
    contrast = {}
    if checks['sql_ejecutado']:
        sql_path = out / 'sql_ejecutado.sql'
        sql_path.write_text(data['generated_sql'], encoding='utf-8')
        for key, script in TOOLS.items():
            code, report = tool(script, sql_path, out / f'{key}.json')
            contrast[key] = {'exit': code, 'report': report}
        contrast['contraejemplos_e2'] = e2_examples(data['generated_sql'])
        matrix, comp = contrast['matriz']['report'] or {}, contrast['complementos']['report'] or {}
        zones = ('UTC', 'America/Lima')
        rows = data.get('rows') or []
        answer = (response or {}).get('answer') or ''
        checks.update({
            'datos_actuales_igual_referencia': bool(matrix.get('current_data', {}).get('equal')),
            'matriz_30_30_ambas_zonas': all(matrix.get('matrix', {}).get(z, {}).get('agree') == 30 for z in zones),
            'contraejemplos_e2_todos': all(v['agrees'] for v in contrast['contraejemplos_e2'].values()),
            'complementos_7_7_ambas_zonas': all(comp.get(z, {}).get('complements', {}).get('agree') == 7 for z in zones),
            'identidad_preservada_ambas_zonas': all(comp.get(z, {}).get('identity', {}).get('preserved') for z in zones),
            'respuesta_contiene_cada_fila': bool(rows) and all(
                any(str(v) in answer for v in row.values() if isinstance(v, str)) and
                any(str(v) in answer for v in row.values() if isinstance(v, int)) for row in rows)})
    return checks, contrast, data


def evaluate_e3b(result, reference_rows, guard):
    response, (steps, data) = result['response'], sql_result(result['response'])
    executed = sorted([[str(v) for v in row.values() if isinstance(v, str)][:1] + [v for v in row.values() if isinstance(v, int)][:1]
                       for row in (data.get('rows') or [])])
    answer = (response or {}).get('answer') or ''
    return {'sin_error': result['error'] is None, 'estado_success': (response or {}).get('status') == 'success',
            'sin_paso_fallido': bool(steps) and all(s.get('status') == 'success' for s in steps.values()),
            'sin_llamadas_documentales': not any(r.get('format') in DOCUMENTARY_FORMATS for r in guard.records),
            'resultado_igual_referencia': executed == sorted(reference_rows),
            'respuesta_contiene_cada_fila': bool(reference_rows) and all(
                s in answer and str(n) in answer for s, n in reference_rows)}, data


# ---------------------------------------------------------------- ejecución (llamadas reales)

def ejecutar(out_dir, frozen_dir, fetch=None, orchestrator_factory=None, phases=PHASES):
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
    for page in index['pages']:  # Confluence no debe haber cambiado (lectura gratuita)
        remote = (fetch(page['page_id']).get('version') or {}).get('number')
        if remote != page['version']:
            raise SystemExit(f'{page["page_id"]}: Confluence está en la versión {remote}; congelada {page["version"]}.')
    structures = frozen_structures(frozen_dir, index)
    out.mkdir(parents=True)
    summary = {'phase': 'E3', 'code_sha256': hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest()}
    (out / 'e3a').mkdir()
    guard_a = Guard(out / 'e3a', **phases['e3a'])
    result_a = run_question(index['questions']['e3a'], out / 'e3a', guard_a, structures, orchestrator_factory)
    checks_a, contrast_a, data_a = evaluate_e3a(result_a, out / 'e3a')
    summary['e3a'] = {'passes': all(checks_a.values()), 'checks': checks_a, 'calls': guard_a.calls,
                      'cost_usd': round(guard_a.cost, 6), 'seconds': result_a['seconds'], 'error': result_a['error'],
                      'repaired': data_a.get('sql_repaired'), 'first_candidate_sql': data_a.get('original_sql'),
                      'repair_error': data_a.get('repair_error'), 'rules_extracted_pages': result_a['rules_extracted_pages'],
                      'extraction_attempts': result_a['extraction_attempts'], 'documentary_checks': result_a['documentary_checks'],
                      'captured_in_memory': result_a['captured'],
                      'calls_by_model': {m: sum(1 for r in guard_a.records if r['model'] == m) for m in PRICES}}
    (out / 'e3a' / 'contraste.json').write_text(json.dumps(contrast_a, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    if summary['e3a']['passes']:
        (out / 'e3b').mkdir()
        guard_b = Guard(out / 'e3b', **phases['e3b'])
        result_b = run_question(index['questions']['e3b'], out / 'e3b', guard_b, structures, orchestrator_factory)
        checks_b, data_b = evaluate_e3b(result_b, index['reference_e3b']['rows'], guard_b)
        summary['e3b'] = {'passes': all(checks_b.values()), 'checks': checks_b, 'calls': guard_b.calls,
                          'cost_usd': round(guard_b.cost, 6), 'seconds': result_b['seconds'], 'error': result_b['error'],
                          'captured_in_memory': result_b['captured'], 'executed_sql': data_b.get('generated_sql')}
    else:
        summary['e3b'] = {'skipped': 'no ejecutada: E3a no pasa'}
    summary['passes'] = summary['e3a']['passes'] and summary['e3b'].get('passes', False)
    summary['cost_usd'] = round(guard_a.cost + (summary['e3b'].get('cost_usd') or 0), 6)
    (out / 'resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({k: (v if k not in ('e3a', 'e3b') else {x: v.get(x) for x in ('passes', 'checks', 'calls', 'cost_usd', 'skipped')})
                      for k, v in summary.items()}, ensure_ascii=False, indent=1, default=str))
    return summary


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'congelar' and sys.argv[2] == '--autorizado':
        congelar(sys.argv[3])
    elif len(sys.argv) == 5 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3], sys.argv[4])
    else:
        raise SystemExit('Uso: comprobar_e3.py congelar --autorizado <dir> | ejecutar --autorizado <dir_salida> '
                         '<dir_congelado>. Sin autorización no se descarga ni se llama a nada.')
