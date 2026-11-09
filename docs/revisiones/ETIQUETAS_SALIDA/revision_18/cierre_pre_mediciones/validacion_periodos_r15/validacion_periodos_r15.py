"""Validación real mínima de referencia_r15: solo P8, con su referencia corregida (NO EJECUTADA sin autorización expresa).

El arnés original y el resultado de r13 no se modifican. P1 a P7 no se ejecutan aquí: son ejecución real de r13 más reproducción offline en r15 (PREPARACION.md). r14 ejecutó P8 sin SQL (D10), corregido aquí.
Una aclaración pertinente del LLM no es un fallo: recibe la respuesta fijada y se evalúa el turno resultante.

Uso, desde prototype/ (el lanzador carga .env sin mostrarlo), con PostgreSQL activo:
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> congelar
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('validacion_periodos_base', HERE.parent / 'validacion_periodos' / 'validacion_periodos.py')
vp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vp)
rv = vp.rv

# core/schema_registry.py: «'Casos abiertos' incluye OPEN e IN_PROGRESS». El criterio original exigía solo OPEN.
OPEN_STATES = ('OPEN', 'IN_PROGRESS')
P8 = next(case for case in vp.CASES if case['id'] == 'P8')
P8['reference_sql'] = "SELECT count(*) FROM support.cases c WHERE c.status IN ('OPEN', 'IN_PROGRESS')"
P8['filters'] = [['"status" IN (\'OPEN\', \'IN_PROGRESS\')', '"status" IN (\'IN_PROGRESS\', \'OPEN\')']]
P8.pop('requires_passed', None)

# Si el LLM pide aclarar, la respuesta fija la lectura registrada: estado actual, sin periodo de creación.
FIXED_REPLY = 'Contar los casos de Cobalto que están abiertos actualmente'
P8['fixed_reply'] = FIXED_REPLY
RELEVANT_WORDS = ('abiert', 'estado', 'hoy', 'cread', 'actual')

rv.FROZEN = HERE / 'congelado' / 'indice.json'
rv.GLOBAL_LIMITS = {'budget_usd': 2.00, 'max_attempts': 25, 'max_requests': 2}
rv.PHASES = [{'id': 'F_p8', 'budget_usd': 2.00, 'max_attempts': 25, 'turns': [P8]}]
_base_files = rv.harness_files
rv.harness_files = lambda: [Path(__file__), HERE / 'comprobar_referencia_p8.py', *_base_files()]



def clarification_checks(body):
    clarification = (body or {}).get('clarification') or {}
    options = [str(option.get('label') or '') for option in clarification.get('options') or []]
    text = ' '.join([str(clarification.get('message') or ''), *options]).lower()
    return {'aclaracion_con_identificador': bool(clarification.get('id')), 'aclaracion_pertinente': any(word in text for word in RELEVANT_WORDS)}


def run_turn(phase, turn, conversations, references, turns, out, dependencies):
    server_log = phase.server.log_text
    exchange = phase.exchange({'question': turn['question']}, out / turn['id'])
    route = 'directa'
    if isinstance(exchange['body'], dict) and exchange['body'].get('status') == 'clarification_required':
        checks = {**clarification_checks(exchange['body']), **rv.common_checks(exchange, server_log(), include_binding=False)}
        turns[f"{turn['id']}_aclaracion"] = rv.summarize(exchange, checks, route='aclaracion', clarification=exchange['body'].get('clarification'))
        if not all(checks.values()):
            return
        reply = {'question': turn['fixed_reply'], 'conversation_id': exchange['conversation'], 'clarification_id': exchange['body']['clarification']['id']}
        exchange = phase.exchange(reply, out / f"{turn['id']}_respuesta_fijada")
        route = 'aclaracion'
    conversations[turn['id']] = exchange['conversation']
    checks = vp.evaluate_case(turn, exchange, references[turn['id']], None)
    checks.update(rv.common_checks(exchange, server_log()))
    _, data = vp.e3.sql_result(exchange['internal'])
    turns[turn['id']] = rv.summarize(exchange, checks, route=route, generated_sql=data.get('generated_sql'), relative_bounds=(data.get('temporal_reference') or {}).get('relative_bounds'))


rv.run_turn = run_turn

if __name__ == '__main__':
    if sys.argv[1:] == ['congelar']:
        rv.congelar()
    elif len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        rv.ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: validacion_periodos_r15.py congelar | ejecutar --autorizado <dir_salida>. Sin autorización no se arranca ni se llama a nada.')
