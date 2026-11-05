"""Reconstrucción OFFLINE del seguimiento fallido (trace 9ee3c1ceef5f, conversación 4bdfd330-…), sin LLM.

- Lee, solo leyendo, los turnos persistidos de la conversación fallida y los de H3 aprobado (e0fbbb91-…), y los
  guarda en turnos_persistidos.json.
- Toma el plan del log del servidor (servidor_8001_utf8.log) y el de H3 aprobado (registro HTTP de salida_h2h3).
- Los pasa por OrchestratorService._prepare_sql_steps con el código actual (referencia_r5). Si el fragmento falta, el
  fallo ocurre antes de llamar al intérprete; si llega a llamarlo, un cliente simulado lo registra y se detiene.
- Comprueba el esquema: QueryPlan acepta user_fragment=null en un paso sql_query, y nada lo corrige antes de preparar.

Uso, desde prototype/ (lee la base: .env cargado por el lanzador, sin mostrarlo):
    python -X utf8 docs/…/e4/ejecucion/lanzar.py .env <este script>
"""
import copy
import io
import json
import contextlib
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
H2H3 = HERE.parents[1] / 'validacion_http' / 'salida_h2h3' / 'registro'
FAILED_CONVERSATION = '4bdfd330-2174-4f7d-a953-f7f569a58d39'
H3_CONVERSATION = 'e0fbbb91-55f3-4ac4-b0ff-169e6e31d9e3'
QUESTION = '¿Y cuántas son en total?'


class StopAtInterpreter(Exception):
    pass


def logged(prefix, trace_lines):
    return [json.loads(line.split(prefix, 1)[1]) for line in trace_lines if line.startswith(prefix)]


def read_turns(conversation_id):
    from backend.app.repositories.vector_repository import get_connection
    connection = get_connection()
    connection.read_only = True
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT id, created_at, payload FROM assistant_config.conversation_turns '
                           'WHERE conversation_id = %s ORDER BY id', (conversation_id,))
            rows = cursor.fetchall()
        connection.rollback()
    finally:
        connection.close()
    return [{'id': r[0], 'created_at': str(r[1]), 'payload': r[2] if isinstance(r[2], dict) else json.loads(r[2])}
            for r in rows]


def h3_plan():
    calls = [json.loads(line) for line in (H2H3 / 'llamadas.jsonl').read_text(encoding='utf-8').splitlines()]
    attempt = [c['attempt'] for c in calls if c['format'] == 'QueryPlan'][1]
    body = next(json.loads(line)['body'] for line in (H2H3 / 'respuestas.jsonl').read_text(encoding='utf-8').splitlines()
                if json.loads(line)['attempt'] == attempt)
    text = next(o for o in body['output'] if o['type'] == 'message')['content'][0]['text']
    return json.loads(text)


def prepare(plan_data, context):
    import backend.app.services.analysis_state_service as asm
    import backend.app.services.orchestrator_service as om
    from backend.app.models.planner_models import QueryPlan
    sent = []

    def parse(**kwargs):
        sent.append(kwargs['text_format'].__name__)
        raise StopAtInterpreter('el fragmento pasó la validación: se llegaría al intérprete')
    orchestrator = om.OrchestratorService.__new__(om.OrchestratorService)
    orchestrator.analysis_state_service = asm.AnalysisStateService(
        SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini')
    plan = QueryPlan.model_validate(copy.deepcopy(plan_data))
    out = io.StringIO()
    outcome = None
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            orchestrator._prepare_sql_steps(QUESTION, plan, copy.deepcopy(context),
                                            {'atlas': {'sql': {'configured': True}}})
        except StopAtInterpreter as exc:
            outcome = str(exc)
    step = plan.steps[0]
    return {'llamadas_al_interprete': sent, 'preparation_error': step.preparation_error,
            'fragmento_validado': step.user_fragment, 'resultado': outcome or step.preparation_error,
            'log': [line for line in out.getvalue().splitlines() if line.strip()]}


def main():
    from backend.app.models.planner_models import QueryPlan
    lines = (HERE / 'servidor_8001_utf8.log').read_text(encoding='utf-8').splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith('[API] Solicitud recibida: ¿Y cuántas'))
    trace = lines[start:]
    failed_plan = logged('[ORCH] Plan generado: ', trace)[0]
    scope_review = logged('[SCOPE REVIEW] ', trace)[0]
    approved_plan = h3_plan()

    turns = {'fallida': read_turns(FAILED_CONVERSATION), 'h3_aprobada': read_turns(H3_CONVERSATION)}
    (HERE / 'turnos_persistidos.json').write_text(json.dumps(turns, ensure_ascii=False, indent=1, default=str),
                                                  encoding='utf-8')
    # Contexto equivalente al de _prepare_sql_steps: el último turno previo de la conversación fallida (el listado).
    previous = turns['fallida'][0]['payload']
    context = {'turns': [{'analysis_state': previous.get('analysis_state')}]}

    schema = QueryPlan.model_json_schema()
    step_schema = schema['$defs'][next(k for k in schema['$defs'] if 'user_fragment' in schema['$defs'][k].get('properties', {}))]
    report = {
        'scope_review': {k: scope_review[k] for k in ('intent', 'basis', 'evidence_quote')},
        'plan_fallido': {'resolved_question': failed_plan['resolved_question'],
                         'pasos': [{k: s[k] for k in ('tool', 'domain', 'user_fragment', 'query')} for s in failed_plan['steps']]},
        'plan_h3_aprobado': {'resolved_question': approved_plan['resolved_question'],
                             'pasos': [{k: s[k] for k in ('tool', 'domain', 'user_fragment', 'query')} for s in approved_plan['steps']]},
        'esquema_user_fragment': {'requerido': 'user_fragment' in step_schema.get('required', []),
                                  'tipo': step_schema['properties']['user_fragment'].get('anyOf'),
                                  'por_defecto': step_schema['properties']['user_fragment'].get('default')},
        'esquema_acepta_sql_query_sin_fragmento': QueryPlan.model_validate(failed_plan).steps[0].user_fragment is None,
        'preparacion_plan_fallido': prepare(failed_plan, context),
        'preparacion_plan_h3': prepare(approved_plan, context),
        'turno_fallido_persistido': {k: turns['fallida'][-1]['payload'].get(k)
                                     for k in ('status', 'context_reliable', 'analysis_state')},
        'historial_previo': {k: previous.get(k) for k in ('question', 'status', 'context_reliable')},
    }
    (HERE / 'reconstruccion.json').write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str),
                                              encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=1, default=str))


if __name__ == '__main__':
    main()
