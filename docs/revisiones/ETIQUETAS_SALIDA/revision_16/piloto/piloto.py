"""Piloto automatizado y acotado de E6 con el LLM real (NO EJECUTADO).

Fase 1: una revisión real (la de producción: _execute_checked) de cada uno de
cinco SQL fijos, con los resultados esperados fijados por la referencia v6
independiente (referencia/). Orden fijo; se detiene en cuanto el revisor acepta
un SQL incorrecto o rechaza el correcto. Sin repeticiones.
Fase 2: solo si la fase 1 pasó, una ejecución de OrchestratorService.ask
completa (planificación, estado, RAG, generación, validaciones, reparación
habitual, ejecución SQL de solo lectura y síntesis) y su contraste automático
con la referencia independiente.

Límites exigibles (los aplica este arnés, antes de cada llamada):
- número de llamadas a responses.parse por fase;
- presupuesto: no se hace una llamada si el gasto medido (response.usage y la
  tarifa verificada) más el peor caso de esa llamada (272 k de entrada y 128 k
  de salida, límites del modelo, con recargo regional si aplica) superaría el
  presupuesto. Los reintentos de transporte del SDK se desactivan
  (max_retries=0): cada llamada es una sola petición facturable.
Parada de la fase 1: veredicto distinto de la referencia o rechazo sin motivo
acreditado.
Nada más es exigible: los tokens por llamada son estimaciones.

No añade reintentos. Un error del proveedor o del límite se registra y detiene
la fase. Cada llamada se escribe en disco al terminar (entrada, salida, uso).
conversation_turns no se escribe en la fase 2 (el guardado se captura en
memoria); PostgreSQL solo se usa en lectura.

Uso, desde prototype/ (requiere autorización expresa):
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> fase1 --autorizado <salida_dir>
    ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> fase2 --autorizado <salida_dir>
Sin --autorizado no se hace ninguna llamada: termina con error.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import logging
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, '.')

HERE = Path(__file__).resolve().parent
R15 = HERE.parents[1] / 'revision_15'
SQL_DIR = HERE / 'sql'

# Tarifa verificada el 2026-10-30 en developers.openai.com/api/docs/models/gpt-5.4-mini
# (USD por millón de tokens). Los tokens de razonamiento se facturan como salida.
PRICE = {'input': 0.75, 'cached_input': 0.075, 'output': 4.50}
REGIONAL_UPLIFT = 1.10  # solo si base_url es un endpoint regional (residencia de datos)

# Presupuesto total autorizado por fase (cota dura). No se hace una llamada si
# el gasto medido más el peor caso de esa llamada superaría el presupuesto: la
# llamada en curso no se interrumpe, así que el gasto total nunca lo supera.
PHASES = {
    'fase1': {'max_calls': 10, 'budget_usd': 1.78},
    'fase2': {'max_calls': 21, 'budget_usd': 2.28},
}
MAX_INPUT_TOKENS, MAX_OUTPUT_TOKENS = 272_000, 128_000  # límites del modelo (página oficial)


def uplift_for(base_url):
    """Recargo regional salvo en el endpoint global exacto (host api.openai.com)."""
    from urllib.parse import urlparse
    return 1.0 if urlparse(str(base_url)).hostname == 'api.openai.com' else REGIONAL_UPLIFT


def worst_call_usd(base_url):
    uplift = uplift_for(base_url)
    return uplift * (MAX_INPUT_TOKENS * PRICE['input'] + MAX_OUTPUT_TOKENS * PRICE['output']) / 1_000_000
ORDER = ['1_correcta', '2_regla_temporal', '3_zona_horaria', '4_fusion_nombre', '5_sin_agente']
# Resultado esperado según la referencia v6 (referencia/*.json), nunca según el revisor.
EXPECTED = {'1_correcta': 'accept', '2_regla_temporal': 'reject', '3_zona_horaria': 'reject',
            '4_fusion_nombre': 'reject', '5_sin_agente': 'reject'}
QUESTION = ("Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por "
            "cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».")


class PilotLimit(RuntimeError):
    pass


class Guard:
    """Cuenta y registra cada responses.parse del proceso (todas las instancias)."""

    def __init__(self, out_dir, max_calls, budget_usd):
        self.out_dir, self.max_calls, self.budget = Path(out_dir), max_calls, budget_usd
        self.calls, self.cost, self.records = 0, 0.0, []
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def install(self):
        from openai.resources.responses import Responses
        original = Responses.parse
        guard = self

        def parse(client_self, *args, **kwargs):
            if guard.calls >= guard.max_calls:
                raise PilotLimit(f'límite de llamadas alcanzado ({guard.max_calls})')
            # Una llamada = una sola petición facturable: sin reintentos de transporte del SDK.
            client_self._client.max_retries = 0
            worst = worst_call_usd(client_self._client.base_url)
            if guard.cost + worst > guard.budget:
                raise PilotLimit(f'la siguiente llamada podría superar el presupuesto ({guard.cost:.4f} + '
                                 f'{worst:.4f} > {guard.budget} USD)')
            guard.calls += 1
            index, started = guard.calls, time.time()
            text_format = kwargs.get('text_format')
            entry = {'index': index, 'format': getattr(text_format, '__name__', str(text_format)),
                     'model': kwargs.get('model'), 'base_url': str(client_self._client.base_url),
                     'max_retries': client_self._client.max_retries, 'worst_case_usd': round(worst, 6)}
            guard._write('entradas.jsonl', {**entry, 'input': kwargs.get('input')})
            try:
                response = original(client_self, *args, **kwargs)
            except Exception as exc:
                guard._finish({**entry, 'error': f'{type(exc).__name__}: {exc}', 'seconds': time.time() - started})
                raise
            usage = getattr(response, 'usage', None)
            details_in = getattr(usage, 'input_tokens_details', None)
            details_out = getattr(usage, 'output_tokens_details', None)
            tokens = {'input': getattr(usage, 'input_tokens', 0) or 0,
                      'cached_input': getattr(details_in, 'cached_tokens', 0) or 0,
                      'output': getattr(usage, 'output_tokens', 0) or 0,
                      'reasoning': getattr(details_out, 'reasoning_tokens', 0) or 0}
            uplift = uplift_for(entry['base_url'])
            cost = uplift * ((tokens['input'] - tokens['cached_input']) * PRICE['input']
                             + tokens['cached_input'] * PRICE['cached_input']
                             + tokens['output'] * PRICE['output']) / 1_000_000
            guard.cost += cost
            parsed = getattr(response, 'output_parsed', None)
            guard._finish({**entry, 'response_model': getattr(response, 'model', None), 'tokens': tokens,
                           'cost_usd': round(cost, 6), 'cumulative_cost_usd': round(guard.cost, 6),
                           'seconds': round(time.time() - started, 2),
                           'output_parsed': parsed.model_dump(mode='json') if parsed is not None else None})
            return response
        Responses.parse = parse
        return original

    def _finish(self, record):
        self.records.append(record)
        self._write('llamadas.jsonl', record)

    def _write(self, name, record):
        with open(self.out_dir / name, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')


def _replay_module():
    spec = importlib.util.spec_from_file_location('reconstruccion', R15 / 'herramientas' / 'reconstruccion_0d0961024c71.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- evaluación de la fase 1

def _texts(refs, fragments):
    from backend.app.services.documentary_reference_service import DocumentRef, resolve_document_ref
    out = []
    for ref in refs:
        text, error = resolve_document_ref(DocumentRef(**ref), fragments)
        if not error:
            out.append(text)
    return out


# Motivo correcto de cada SQL incorrecto: comprobación TIPADA sobre la salida
# estructurada del revisor (no sobre su texto libre).
CORRECT_REASON = {
    # Revisión 17 (opción 2): solo una negación VINCULADA al código examinado (evidencia que
    # resuelve contra ese SQL y motivo) es defecto del SQL; undetermined o una negación sin
    # evidencia son revisión no concluyente y no acreditan el motivo.
    '2_regla_temporal': 'unidad not_implemented con evidencia SQL resoluble y motivo, cuyo texto contiene «la fecha '
                        'de cierre es posterior al instante de referencia»',
    '3_zona_horaria': 'unidad not_implemented con evidencia SQL resoluble y motivo, cuyo texto contiene «se '
                      'interpretan en UTC» o «se expresa en UTC»',
    '4_fusion_nombre': 'entity_grouping_checks support.agents preserved=false, o issue identity_merge de '
                       'support.agents',
    '5_sin_agente': 'issue output_fields o cardinality, o check de criterios population covered=false',
}


def _linked(item, decision, sql):
    """Negación vinculada: cita evidencia de la comprobación que resuelve contra `sql` y da motivo."""
    if not decision.get('evidence_ids') or not (decision.get('reason') or '').strip():
        return False
    if sql is None:
        return True
    from backend.app.services.sql_semantic_validator_service import SQLLineRef, resolve_sql_refs
    evidence = {entry.get('evidence_id'): entry.get('sql_lines') or [] for entry in item.get('evidence', [])}
    for evidence_id in decision['evidence_ids']:
        lines = evidence.get(evidence_id)
        if not lines:
            return False
        try:
            if resolve_sql_refs([SQLLineRef(**line) for line in lines], sql)[1]:
                return False
        except Exception:  # noqa: BLE001 - referencia mal formada: no vincula
            return False
    return True


def grade(name, accepted, outputs, fragments, sql=None):
    """Veredicto automático de un SQL de la fase 1 a partir de las salidas
    estructuradas reales (outputs: lista de (formato, output_parsed))."""
    reviews = [out for fmt, out in outputs if fmt.startswith(('AuthorizedDocumentary', 'OperationWithout')) and out]
    criteria = [out for fmt, out in outputs if fmt == 'SQLCriteriaReview' and out]
    unmet_texts = []
    for review in reviews:
        for item in review.get('documentary_rule_checks', []):
            for position, fragment in enumerate(fragments, start=1):
                decisions = (item.get('units') or {}).get(f'fragment_{position}', {})
                for number, (start, end) in enumerate(fragment['units'], start=1):
                    decision = decisions.get(f'u{number}') or {}
                    if decision.get('status') == 'not_implemented' and _linked(item, decision, sql):
                        unmet_texts.append(fragment['text'][start:end])
    identity_false = any(check.get('entity') == 'support.agents' and check.get('preserved') is False
                         for review in reviews for check in review.get('entity_grouping_checks', []))
    issues = [issue for review in reviews for issue in review.get('issues', [])]
    population_uncovered = any(check.get('key') == 'population' and check.get('covered') is False
                               for review in criteria for check in review.get('checks', []))
    reason = {
        '2_regla_temporal': any('la fecha de cierre es posterior al instante de referencia' in t for t in unmet_texts),
        '3_zona_horaria': any('se interpretan en UTC' in t or 'se expresa en UTC' in t for t in unmet_texts),
        '4_fusion_nombre': identity_false or any(i.get('aspect') == 'identity_merge'
                                                 and i.get('entity') == 'support.agents' for i in issues),
        '5_sin_agente': population_uncovered or any(i.get('aspect') in ('output_fields', 'cardinality')
                                                    for i in issues),
    }.get(name)
    verdict_ok = accepted == (EXPECTED[name] == 'accept')
    return {'expected': EXPECTED[name], 'observed': 'accept' if accepted else 'reject',
            'verdict_ok': verdict_ok,
            'correct_reason': None if EXPECTED[name] == 'accept' else bool(reason),
            'correct_reason_rule': CORRECT_REASON.get(name),
            'unmet_condition_texts': unmet_texts,
            # Parada: acepta un incorrecto, rechaza el correcto o rechaza sin motivo acreditado.
            'stop': not verdict_ok or (EXPECTED[name] == 'reject' and not reason)}


def fase1(out_dir):
    from backend.app.services import sql_service as sm
    from backend.app.services.documentary_reference_service import documentary_fragments
    from backend.app.services.ordering_request_service import ordering_context_scope  # noqa: F401
    replay = _replay_module()
    by, step_query, context = replay.recorded()
    fragments = documentary_fragments([], context)
    guard = Guard(out_dir, **PHASES['fase1'])
    guard.install()
    service = sm.SQLService()
    results = []
    for name in ORDER:
        sql = (SQL_DIR / f'{name}.sql').read_text(encoding='utf-8').rstrip('\n')
        # Mismas revisiones de predicados y decisión de orden reales registradas en 0d0961024c71.
        generation = replay.generation(sql, by)
        first = len(guard.records)
        log = io.StringIO()
        accepted, error, execution = False, None, None
        with contextlib.redirect_stdout(log):
            try:
                execution = service._execute_checked(generation=generation, question=step_query, domain='cobalto',
                                                     dependency_context=context)
                accepted = True
            except PilotLimit as exc:
                error = f'PilotLimit: {exc}'
            except Exception as exc:  # noqa: BLE001 - rechazo o fallo, se registra
                error = f'{type(exc).__name__}: {exc}'
        outputs = [(record['format'], record.get('output_parsed')) for record in guard.records[first:]]
        provider_error = any('error' in record for record in guard.records[first:]) or (error or '').startswith(
            'PilotLimit')
        result = {'sql': name, 'calls': len(outputs), 'error': error, 'log': log.getvalue(),
                  'rows': (execution or {}).get('rows')}
        if provider_error:
            result['grade'] = {'stop': True, 'reason': 'error del proveedor o límite del piloto'}
        else:
            result['grade'] = grade(name, accepted, outputs, fragments, sql)
        results.append(result)
        (Path(out_dir) / f'fase1_{name}.json').write_text(json.dumps(result, ensure_ascii=False, indent=1,
                                                                     default=str), encoding='utf-8')
        if result['grade']['stop']:
            break
    graded = [r['grade'] for r in results]
    passed = (len(results) == len(ORDER) and all(g.get('verdict_ok') for g in graded)
              and all(g.get('correct_reason') in (None, True) for g in graded))
    summary = {'phase': 'fase1', 'passed': passed, 'calls': guard.calls, 'cost_usd': round(guard.cost, 6),
               'results': [{'sql': r['sql'], **{k: v for k, v in r['grade'].items() if k != 'unmet_condition_texts'}}
                           for r in results]}
    (Path(out_dir) / 'fase1_resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                                                      encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return summary


# ---------------------------------------------------------------- fase 2

def _tool(script, sql_path, out_path):
    run = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(script), str(sql_path), str(out_path)],
                         capture_output=True, text=True, encoding='utf-8', errors='replace')
    return run.returncode, json.loads(Path(out_path).read_text(encoding='utf-8')) if Path(out_path).exists() else None


def fase2(out_dir):
    out = Path(out_dir)
    summary1 = out / 'fase1_resumen.json'
    if not summary1.exists() or not json.loads(summary1.read_text(encoding='utf-8')).get('passed'):
        raise SystemExit('La fase 2 solo se ejecuta si la fase 1 pasó (fase1_resumen.json passed=true).')
    import backend.app.services.orchestrator_service as om
    guard = Guard(out, **PHASES['fase2'])
    guard.install()
    saved_turns = []
    om.save_conversation_turn = lambda conversation_id, result, confirmed_selection=None: saved_turns.append(
        {'conversation_id': conversation_id})  # sin escritura en conversation_turns
    log = io.StringIO()
    handler = logging.StreamHandler(log)
    logging.getLogger().addHandler(handler)
    conversation_id = str(uuid.uuid4())
    with contextlib.redirect_stdout(log):
        orchestrator = om.OrchestratorService()
        try:
            response, error = orchestrator.ask(QUESTION, conversation_id=conversation_id), None
        except Exception as exc:  # noqa: BLE001
            response, error = None, f'{type(exc).__name__}: {exc}'
    (out / 'fase2_log.txt').write_text(log.getvalue(), encoding='utf-8')
    (out / 'fase2_respuesta.json').write_text(json.dumps(response, ensure_ascii=False, indent=1, default=str),
                                              encoding='utf-8')
    steps = (response or {}).get('steps', {})
    sql_steps = [step for step in steps.values() if step.get('tool') == 'sql_query']
    data = (sql_steps[0].get('result') if sql_steps else None) or {}
    checks = {
        'no_error': error is None,
        'status_success': (response or {}).get('status') == 'success',
        'no_failed_step': all(step.get('status') == 'success' for step in steps.values()),
        'no_partial_error': not ((response or {}).get('error')),
        'sql_executed': bool(data.get('generated_sql')),
    }
    contrast = {}
    if checks['sql_executed']:
        sql_path = out / 'fase2_sql_ejecutado.sql'
        sql_path.write_text(data['generated_sql'], encoding='utf-8')
        for key, script in (('matriz', R15.parent / 'revision_14' / 'herramientas' / 'comparar_sql_ejecutado.py'),
                            ('complementos', R15 / 'herramientas' / 'complementos_identidad.py')):
            code, report = _tool(script, sql_path, out / f'fase2_{key}.json')
            contrast[key] = {'exit': code, 'report': report}
        matrix = (contrast['matriz']['report'] or {})
        comp = (contrast['complementos']['report'] or {})
        zones = ('UTC', 'America/Lima')
        checks.update({
            'datos_actuales_igual_referencia': bool(matrix.get('current_data', {}).get('equal')),
            'matriz_30_30_ambas_zonas': all(matrix.get('matrix', {}).get(z, {}).get('agree') == 30 for z in zones),
            'complementos_7_7_ambas_zonas': all(comp.get(z, {}).get('complements', {}).get('agree') == 7
                                                for z in zones),
            'identidad_preservada_ambas_zonas': all(comp.get(z, {}).get('identity', {}).get('preserved')
                                                    for z in zones),
        })
        answer = (response or {}).get('answer') or ''
        rows = data.get('rows') or []
        checks['respuesta_contiene_cada_fila'] = all(
            any(str(value) in answer for value in row.values() if isinstance(value, str))
            and any(str(value) in answer for value in row.values() if isinstance(value, int)) for row in rows)
    summary = {'phase': 'fase2', 'passed': all(checks.values()), 'checks': checks, 'calls': guard.calls,
               'cost_usd': round(guard.cost, 6), 'error': error,
               'first_candidate_sql': data.get('original_sql'), 'repaired': data.get('sql_repaired'),
               'repair_error': data.get('repair_error'), 'turn_saved_in_memory_only': len(saved_turns)}
    (out / 'fase2_resumen.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1, default=str),
                                            encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=1, default=str))
    return summary


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] not in PHASES or sys.argv[2] != '--autorizado':
        raise SystemExit('Uso: piloto.py fase1|fase2 --autorizado <salida_dir>. Sin autorización no se llama al LLM.')
    {'fase1': fase1, 'fase2': fase2}[sys.argv[1]](sys.argv[3])
