"""Reconstrucción OFFLINE (sin LLM, red ni base) de la preparación SQL fallida de la prueba desde el frontend.

Trace 176fb1838898, conversación 3a915e28-55f3-4d07-92e1-d373cc3e2e16.

Toma del log del servidor (servidor_8001_utf8.log) el plan y las dos decisiones registradas del intérprete del
estado, y las reproduce por el flujo real del orquestador: OrchestratorService._prepare_sql_steps → AnalysisStateService
.resolve → merge_analysis_change, con el código actual (= referencia_r4). Un cliente simulado devuelve, en orden, las
dos decisiones registradas y guarda exactamente lo que el backend envió en cada llamada.

Comprueba:
  1. que el flujo real produce los mismos mensajes del log y el mismo fallo del paso;
  2. por qué la regla de población única (SINGLE_POPULATION_ERROR) no se activó en ninguno de los dos intentos;
  3. qué información exacta recibió la corrección (se guarda en correccion_recibida.txt).

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import contextlib
import copy
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, '.')
os.environ.setdefault('OPENAI_API_KEY', 'sk-prueba-offline-sin-red')
HERE = Path(__file__).resolve().parent
LOG = HERE / 'servidor_8001_utf8.log'
QUESTION = ('Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por cada '
            'agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».')


def logged(prefix):
    return [json.loads(line.split(prefix, 1)[1]) for line in LOG.read_text(encoding='utf-8').splitlines()
            if line.startswith(prefix)]


def main():
    import backend.app.services.analysis_state_service as asm
    import backend.app.services.orchestrator_service as om
    from backend.app.models.planner_models import QueryPlan

    plan = QueryPlan.model_validate(logged('[ORCH] Plan generado: ')[0])
    decisions = logged('[ANALYSIS STATE] Decisión: ')
    assert len(decisions) == 2, decisions
    sent = []

    def parse(**kwargs):
        sent.append(copy.deepcopy(kwargs))
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(decisions[len(sent) - 1]))

    orchestrator = om.OrchestratorService.__new__(om.OrchestratorService)
    orchestrator.analysis_state_service = asm.AnalysisStateService(
        SimpleNamespace(responses=SimpleNamespace(parse=parse)), 'gpt-5.4-mini')
    catalog = {'cobalto': {'sql': {'configured': True}, 'monday': {'detected': True},
                           'confluence': {'detected': True}}}
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        state = orchestrator._prepare_sql_steps(QUESTION, plan, {'turns': []}, catalog)
    log = out.getvalue()
    step = next(s for s in plan.steps if s.tool == 'sql_query')

    # Líneas de la preparación (las dos decisiones, el rechazo y el fallo del paso); la línea final con el estado la
    # imprime ask() después de _prepare_sql_steps y queda fuera de este tramo.
    preparation = ('[ANALYSIS STATE] Decisión: ', '[ANALYSIS STATE] Cambio rechazado', '[ANALYSIS STATE] Step=')
    recorded_log = [line for line in LOG.read_text(encoding='utf-8').splitlines() if line.startswith(preparation)]
    replayed_log = [line for line in log.splitlines() if line.startswith(preparation)]
    correction = sent[1]['input'][-1]['content']
    first_user = [m for m in sent[0]['input'] if m['role'] == 'user']
    report = {
        'llamadas_al_interprete': len(sent),
        'mismo_log_que_el_servidor': replayed_log == recorded_log,
        'lineas_comparadas': len(recorded_log),
        'fallo_del_paso': step.preparation_error,
        'estado_resultante': state,
        'por_intento': [{
            'scopes': [(s['scope_id'], s['entity'], [(c['key'], c['kind']) for c in s['changes']])
                       for s in d['scopes']],
            'execute_scope_ids': d['execute_scope_ids'],
            # La condición exacta del código para SINGLE_POPULATION_ERROR:
            'regla_poblacion_unica_activada': d['mode'] != 'clarify' and len(set(d['execute_scope_ids'])) != 1,
            'scopes_no_ejecutados_con_output': [s['scope_id'] for s in d['scopes']
                                                if s['scope_id'] not in d['execute_scope_ids']
                                                and any(c['kind'] == 'output' for c in s['changes'])],
        } for d in decisions],
        'contrato_poblacion_unica_en_el_prompt': 'UN PASO SQL, UNA POBLACIÓN BASE' in sent[0]['input'][0]['content'],
        'correccion': {
            'contiene_el_error_del_backend': 'Se declaró una salida para una población que no se ejecuta.' in correction,
            'contiene_SINGLE_POPULATION_ERROR': asm.SINGLE_POPULATION_ERROR in correction,
            'nombra_el_scope_o_la_key_afectados': any(t in correction.split('\nLa pregunta ACTUAL')[0]
                                                      for t in ('step_2', 'agent_name', 'support.agents')),
            'primera_instruccion_tras_el_error': correction.split('\n')[2][:160],
            'mensajes_enviados_en_la_correccion': [m['role'] for m in sent[1]['input']],
        },
        'documentary_context_enviado': json.loads(first_user[0]['content']).get('documentary_context')
        if first_user else None,
    }
    (HERE / 'correccion_recibida.txt').write_text(correction, encoding='utf-8')
    (HERE / 'entrada_interprete_1.json').write_text(json.dumps(sent[0]['input'], ensure_ascii=False, indent=1),
                                                    encoding='utf-8')
    (HERE / 'reconstruccion.json').write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str),
                                              encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'documentary_context_enviado'},
                     ensure_ascii=False, indent=1, default=str))


if __name__ == '__main__':
    main()
