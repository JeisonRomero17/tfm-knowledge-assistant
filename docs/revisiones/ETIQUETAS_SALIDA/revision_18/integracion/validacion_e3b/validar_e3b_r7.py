"""Ejecución única de E3b por POST /api/query con referencia_r7 (NO EJECUTADA sin autorización).

Reutiliza validar_http.py: servidor real en 127.0.0.1:8001 con el registrador (no altera solicitudes ni añade reintentos), su
contabilidad conservadora y sus paradas previas. Solo fija la batería (un turno en una conversación nueva), los límites y los
criterios de E3b: los de comprobar_e3.evaluate_e3b, salvo el de la respuesta, que aquí exige las parejas estado-total, más la
respuesta HTTP publicada.

Solicitud exacta: POST /api/query {"question": "¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?"}

Referencia fijada: la consulta independiente REFERENCE_PLAIN de E3 debe seguir dando las filas congeladas en v1v2_b; si no, se detiene
sin arrancar el servidor.

Uso, desde prototype/ (con .env cargado por el lanzador, sin mostrarlo), con el puerto 8001 libre:
    python -X utf8 docs/…/e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import importlib.util
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('validar_http', HERE.parent / 'validacion_http' / 'validar_http.py')
vh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vh)

QUESTION = '¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?'
vh.TURNS = [{'id': 'E3b', 'kind': 'e3b', 'question': QUESTION}]
vh.LIMITS = {'budget_usd': 2.00, 'max_attempts': 15}
FROZEN_REFERENCE = json.loads(vh.FROZEN_V1V2B.read_text(encoding='utf-8'))['reference_e3b']
_evaluate_base = vh.evaluate
NUMBER_WORDS = {'dos': 2, 'tres': 3, 'cuatro': 4, 'cinco': 5, 'seis': 6, 'siete': 7, 'ocho': 8, 'nueve': 9, 'diez': 10}
NUMBER = re.compile(r'(?<![\w.,])\d+(?![\w]|[.,]\d|\s*%)|\b(?:' + '|'.join(NUMBER_WORDS) + r')\b', re.IGNORECASE)
CLAUSE_SEPARATOR = re.compile(r'[,;\n]|\s+y\s+|\.(?=\s|$)')


def state_total_pairs_match(answer, reference):
    """Cada estado debe ir con su total, en cualquier formato, dentro de una misma cláusula (ni tabla, ni frase, ni orden fijos).

    Se separa por línea, coma, punto y coma, «y» o punto; las barras de una tabla no separan. Una cláusula con un estado y un número se
    empareja con el número más cercano. Es conservador: un empate, una cláusula con varios estados y números, una contradicción entre
    menciones o un estado sin total no se aceptan. Las menciones sin número se ignoran.
    """
    expected = {state: total for state, total in reference}
    names = re.compile(r'\b(?:' + '|'.join(re.escape(s) for s in expected) + r')\b')
    found = {state: set() for state in expected}
    for clause in CLAUSE_SEPARATOR.split((answer or '').replace('|', ' ')):
        states = list(names.finditer(clause))
        numbers = list(NUMBER.finditer(clause))
        if not states or not numbers:
            continue
        if len(states) > 1:
            return False
        state = states[0]
        gaps = sorted((max(n.start() - state.end(), state.start() - n.end()), i) for i, n in enumerate(numbers))
        if len(gaps) > 1 and gaps[0][0] == gaps[1][0]:
            return False
        text = numbers[gaps[0][1]].group().lower()
        found[state.group()].add(NUMBER_WORDS.get(text, int(text) if text.isdigit() else None))
    return all(found[state] == {total} for state, total in expected.items())


def evaluate(turn, result, references, calls, before, after, out):
    if turn['kind'] != 'e3b':
        return _evaluate_base(turn, result, references, calls, before, after, out)
    checks, _ = vh.e3.evaluate_e3b(result, FROZEN_REFERENCE, calls)
    checks.pop('respuesta_contiene_cada_fila')  # comprueba presencia, no parejas: no detecta totales intercambiados
    checks['respuesta_empareja_estado_total'] = state_total_pairs_match(result['response'].get('answer') if result['response'] else None,
                                                                        FROZEN_REFERENCE)
    checks['respuesta_http_publicada'] = vh.published(result['http_status'], result['http_body'], result['response'])
    return checks


vh.evaluate = evaluate


def ejecutar(out_dir, reference=None, **kwargs):
    live = (reference or vh.e3.reference_plain)()
    if sorted(live) != sorted(FROZEN_REFERENCE):
        raise SystemExit(f'La referencia de E3b cambió: {live} != {FROZEN_REFERENCE}')
    return vh.ejecutar(out_dir, **kwargs)


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: validar_e3b_r7.py ejecutar --autorizado <dir_salida>. '
                         'Sin autorización no se arranca ni se llama a nada.')
