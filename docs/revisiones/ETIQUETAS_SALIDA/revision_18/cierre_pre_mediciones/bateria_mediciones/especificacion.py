"""Genera bateria.json, la especificación de la batería de mediciones, a partir de los arneses congelados. NO EJECUTA NADA.

Sin red, LLM ni base: las preguntas, las respuestas fijadas, los SQL de referencia y los criterios se leen de los módulos de los arneses, no se copian a mano.
Las referencias son las registradas en las congelaciones anteriores. Al congelar la batería se vuelven a leer de la base en solo lectura.
Uso, desde prototype/: ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script>
"""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
CIERRE = HERE.parent
R18 = CIERRE.parent
CANDIDATE = 'f48a8fb'
BASE = '9f92a69'
REPETITIONS = 3


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def recorded(path):
    return json.loads((CIERRE / path).read_text(encoding='utf-8'))['references']


cab = load('cableado_e6', R18 / 'integracion' / 'evaluador_e6' / 'cableado.py')
rv = cab.cargar('revalidacion_r8_bateria')
r15 = load('validacion_periodos_r15_bateria', CIERRE / 'validacion_periodos_r15' / 'validacion_periodos_r15.py')
vp = r15.vp
e4 = rv.e4
E4_CASES = {case['id']: case for case in e4.CASES}
R8 = recorded('revalidacion_r8/congelado/indice.json')
R13 = recorded('validacion_periodos_r13/salida/resumen.json')
R15 = recorded('validacion_periodos_r15/salida/resumen.json')

EVIDENCE = {
    'E3b': ('referencia_r8', 'pasa (29,5 s; 0,084 USD)', 'revalidacion_r8/RESULTADO.md'),
    'C5a': ('referencia_r8', 'pasa (24,7 s; 0,059 USD)', 'revalidacion_r8/RESULTADO.md'),
    'C5b': ('referencia_r8', 'pasa, ruta directa (20,6 s; 0,062 USD)', 'revalidacion_r8/RESULTADO.md'),
    'E6': ('referencia_r9', 'pasa 3/3 (74-86 s; 0,226-0,234 USD)', 'revalidacion_r9/RESULTADO.md'),
    'P8': ('referencia_r15', 'pasa (28,0 s; 0,088 USD)', 'validacion_periodos_r15/RESULTADO.md'),
    'C1': ('E4, 2026-11-03', 'pasa (0,062 USD)', '../e4/ejecucion/RESULTADO.md'),
    'C2': ('E4, 2026-11-03', 'pasa (0,048 USD)', '../e4/ejecucion/RESULTADO.md'),
    'C3': ('E4, 2026-11-03', 'pasa (0,008 USD)', '../e4/ejecucion/RESULTADO.md'),
    'C4': ('E4, 2026-11-03', 'pasa (0,005 USD)', '../e4/ejecucion/RESULTADO.md'),
}
R13_COST = {'P1': 0.075453, 'P2': 0.054239, 'P3': 0.053527, 'P3b': 0.062172, 'P4': 0.053566, 'P5': 0.053665, 'P6': 0.06329, 'P7': 0.057182}
# Coste estimado por ejecución: el máximo registrado del caso. E6 usa el máximo de r7 a r15.
COST = {'E3b': 0.084035, 'C5a': 0.059445, 'C5b': 0.062071, **R13_COST, 'P8': 0.08778, 'E6': 0.25, 'C1': 0.0616, 'C2': 0.0482, 'C3': 0.0083, 'C4': 0.0051}


def period_case(case):
    criteria = (vp.FOLLOW_CRITERIA if case['after'] else (vp.CONTROL_CRITERIA if case['period'] is None else vp.PERIOD_CRITERIA)) + rv.COMMON_CRITERIA
    evidence = EVIDENCE.get(case['id'], ('referencia_r13 más reproducción offline en referencia_r15', 'pasa', 'validacion_periodos_r13/RESULTADO.md'))
    reference = R15[case['id']] if case['id'] == 'P8' else R13[case['id']]
    return {'id': case['id'], 'bloque': 'A_periodos', 'pregunta': case['question'], 'dominio': case['domain'], 'arnes': 'validacion_periodos (P8: validacion_periodos_r15)',
            'seguimiento_de': case['after'], 'respuesta_fijada_si_aclara': case['fixed_reply'], 'periodo': case['period'],
            'sql_de_referencia': case['reference_sql'], 'referencia_registrada': reference if case['expected'] == 'count' else {'limit': case['limit'], 'filas_admisibles': len(reference)},
            'criterios': criteria, 'ultima_evidencia_real': dict(zip(('version', 'resultado', 'registro'), evidence)), 'coste_estimado_usd': COST[case['id']]}


def e4_case(cid, short, block):
    case = E4_CASES[cid]
    reference = R8['atlas'].get(cid) if cid.startswith('C5') else case['reference']
    if cid.startswith('C5a'):
        criteria = rv.CRITERIA['e4']
    elif cid.startswith('C5b'):
        criteria = {'directa': rv.CRITERIA['c5b_directa'], 'aclaracion': rv.CRITERIA['c5b_aclaracion'], 'respuesta_fijada': rv.CRITERIA['c5b_respuesta_fijada']}
    else:
        criteria = rv.CRITERIA['e4']
    return {'id': short, 'bloque': block, 'pregunta': case['question'], 'dominio': case['domain'], 'herramienta': case['tool'], 'arnes': 'revalidacion_r8 (tipo e4: comprobar_e4.evaluate)',
            'seguimiento_de': 'C5a' if short == 'C5b' else None, 'respuesta_fijada_si_aclara': rv.FIXED_CLARIFICATION_REPLY if short == 'C5b' else None,
            'referencia_registrada': reference, 'criterios': criteria, 'ultima_evidencia_real': dict(zip(('version', 'resultado', 'registro'), EVIDENCE[short])),
            'coste_estimado_usd': COST[short]}


cases = [
    {'id': 'E3b', 'bloque': 'A_sql', 'pregunta': rv.ve.QUESTION, 'dominio': 'cobalto', 'arnes': 'revalidacion_r8 (tipo e3b)', 'seguimiento_de': None, 'respuesta_fijada_si_aclara': None,
     'referencia_registrada': R8['E3b'], 'criterios': rv.CRITERIA['e3b'], 'ultima_evidencia_real': dict(zip(('version', 'resultado', 'registro'), EVIDENCE['E3b'])), 'coste_estimado_usd': COST['E3b']},
    e4_case('C5a_seguimiento_listado', 'C5a', 'A_sql'),
    e4_case('C5b_seguimiento_total', 'C5b', 'A_sql'),
    *[period_case(case) for case in vp.CASES],
    {'id': 'E6', 'bloque': 'A_documental', 'pregunta': rv.e3.QUESTION_E6, 'dominio': 'cobalto', 'arnes': 'revalidacion_r8 (tipo e6) con integracion/evaluador_e6/cableado.py',
     'seguimiento_de': None, 'respuesta_fijada_si_aclara': None, 'referencia_registrada': R8['E6_reference_by_label'], 'criterios': rv.CRITERIA['e6'],
     'ultima_evidencia_real': dict(zip(('version', 'resultado', 'registro'), EVIDENCE['E6'])), 'coste_estimado_usd': COST['E6']},
    e4_case('C1_sql_atlas', 'C1', 'B_fuentes'),
    e4_case('C2_sql_boreal', 'C2', 'B_fuentes'),
    e4_case('C3_monday_filtro', 'C3', 'B_fuentes'),
    e4_case('C4_rag_general', 'C4', 'B_fuentes'),
]
block_a = [case for case in cases if case['bloque'].startswith('A')]
block_b = [case for case in cases if case['bloque'].startswith('B')]
round_a = round(sum(case['coste_estimado_usd'] for case in block_a), 4)
round_b = round(sum(case['coste_estimado_usd'] for case in block_b), 4)
spec = {
    'estado': 'PREPARADA, NO EJECUTADA. Requiere autorización expresa, el ejecutor de la batería y una congelación nueva.',
    'commit_candidato': CANDIDATE, 'backend_igual_a': BASE, 'codigo_backend_sha256': rv.vh.codigo.backend_digest(), 'referencia_de_codigo': 'integracion/referencia_r15/indice.json',
    'entorno': {'base': 'activa (tfm_postgres, 5433), solo lectura salvo el historial de conversaciones que escribe el propio backend', 'puerto_backend': 8001,
                'perfil_llm': 'validated', 'no_tocar': ['uvicorn del usuario en 8000', 'frontend', '.env'],
                'fuentes_externas': 'Confluence indexado (36 páginas), reglas de la página 524330 v6 en caché con gpt-6.1-sol, semántica de Monday y tableros remotos (solo lectura)'},
    'repeticiones': REPETITIONS,
    'orden': 'por rondas: la ronda k ejecuta una vez cada caso en el orden de «casos»; no empieza la ronda k+1 hasta terminar la k',
    'casos': cases,
    'presupuesto': {'coste_estimado_ronda_usd': {'bloque_A': round_a, 'bloque_B': round_b},
                    'coste_estimado_total_usd': {'solo_A': round(REPETITIONS * round_a, 2), 'A_y_B': round(REPETITIONS * (round_a + round_b), 2)},
                    'limite_global_usd': 5.50, 'limite_por_ronda_usd': 2.80, 'reserva_por_intento_sol_usd': 1.54, 'minimo_para_empezar_ronda_usd': rv.MIN_PHASE_BUDGET,
                    'max_peticiones_http': 75, 'max_intentos_openai': 600, 'max_intentos_por_ronda': 200},
    'paradas': {'detienen_la_bateria': ['verificación previa fallida (código, perfil de modelos, reglas, páginas, datos o referencias distintos de los congelados)',
                                        'servidor de 8001 no disponible', 'límite de presupuesto, peticiones o intentos', 'cambio de día UTC durante una ronda con periodos'],
                'no_detienen': 'un caso que no pasa: se registra y la ronda sigue',
                'dependencias': {'C5b': 'C5a', 'P3b': 'P3', 'P6': 'P5'},
                'sin_reintentos': 'cada ejecución se hace una vez; las repeticiones son las fijadas de antemano, no reintentos'},
}
(HERE / 'bateria.json').write_text(json.dumps(spec, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
print(json.dumps({'casos': [c['id'] for c in cases], 'ronda_A': round_a, 'ronda_B': round_b, 'total_A': spec['presupuesto']['coste_estimado_total_usd'],
                  'criterios_por_caso': {c['id']: (len(c['criterios']) if isinstance(c['criterios'], list) else {k: len(v) for k, v in c['criterios'].items()}) for c in cases}}, ensure_ascii=False))
