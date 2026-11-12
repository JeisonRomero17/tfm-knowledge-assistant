"""Revalidación centrada en E6 sobre referencia_r20: E3b × 1 y E6 × 6. NO HACE LLAMADAS sin `ejecutar --autorizado`.

Reutiliza sin modificarlo el ejecutor de la batería (bateria_mediciones/ejecutar_bateria.py): mismas preguntas, referencias,
evaluadores, criterios, comprobaciones previas, paradas y registro. Solo cambia:
- los casos: E3b una vez (control de la ruta de revisión de operación sin documentación) y E6 seis veces, como casos
  independientes E6_1 … E6_6 (cada uno en su propia conversación, mismo turno y mismos criterios que E6);
- una sola ronda con un único servidor en el puerto 8001, sin dependencias entre casos;
- los límites: 3,50 USD, 110 intentos y 10 peticiones HTTP (los de la ronda son los globales);
- dónde se guardan la congelación y la especificación; este fichero entra en los ficheros congelados.
Ni la batería ejecutada ni las revalidaciones anteriores (bateria_revalidacion/, _2/ y _3/ con resultados en cb48cea) se modifican.

Comandos, desde prototype/ (el lanzador carga .env sin mostrarlo):
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script> especificar
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> congelar                       (solo lectura: base activa y Monday)
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import copy
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'bateria_mediciones' / 'ejecutar_bateria.py'
OBSERVED = HERE.parent / 'bateria_revalidacion_3' / 'salida' / 'resumen.json'
E6_RUNS = 6
LIMITS = {'budget_usd': 3.50, 'max_attempts': 110, 'max_requests': 10}

_spec = importlib.util.spec_from_file_location('ejecutar_bateria_revalidacion_e6', BASE)
eb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(eb)
eb.FROZEN = HERE / 'congelado' / 'indice.json'
eb.SPEC = HERE / 'bateria.json'


def _e6_copy(number):
    case = copy.deepcopy(eb.BY_CASE['E6'])
    case['case'] = case['turn']['id'] = f'E6_{number}'
    return case


eb.CASES = [copy.deepcopy(eb.BY_CASE['E3b'])] + [_e6_copy(n) for n in range(1, E6_RUNS + 1)]
eb.BY_CASE = {case['case']: case for case in eb.CASES}
eb.ROUNDS = 1
eb.DEPENDENCIES = {}
eb.GLOBAL_LIMITS = dict(LIMITS)
eb.ROUND_LIMITS = {'budget_usd': LIMITS['budget_usd'], 'max_attempts': LIMITS['max_attempts']}
eb.rv.GLOBAL_LIMITS = eb.GLOBAL_LIMITS  # la instancia del arnés que usan Phase.exchange (peticiones) y Ledger
_base_harness_files = eb.harness_files


def harness_files():
    unique = {path.resolve(): path for path in [*_base_harness_files(), Path(__file__)]}
    return sorted(unique.values(), key=lambda p: p.resolve().as_posix())


eb.harness_files = harness_files


def especificar():
    """Especificación legible: plan, coste observado de E6 y E3b en la tercera revalidación y presupuesto."""
    observed = json.loads(OBSERVED.read_text(encoding='utf-8'))
    rows = {case: [r for r in observed['registros'] if r['caso'] == case] for case in ('E3b', 'E6')}
    spec = {'estado': 'Preparada. Se ejecuta solo con `ejecutar --autorizado` sobre la congelación de congelado/indice.json.',
            'plan': eb.plan(), 'referencia_de_codigo': 'integracion/referencia_r20/indice.json',
            'observado_en_la_tercera_revalidacion': {case: [{k: r[k] for k in ('ronda', 'resultado', 'segundos', 'coste_usd', 'llamadas')} for r in rs]
                                                    for case, rs in rows.items()},
            'coste_estimado_total_usd': {'minimo': round(E6_RUNS * 0.21 + 0.05, 2), 'maximo_observado': round(E6_RUNS * 0.42 + 0.10, 2),
                                         'limite': LIMITS['budget_usd']},
            'medidas_de_la_correccion': 'Por E6: forma del SQL, null_propagation recibida por la revisión por regla, decisiones, reparación, latencia y coste.',
            'limite_de_la_medida': 'El modelo elige la forma del SQL: si ninguna ejecución compara con un CASE de constantes, la corrección no queda ejercitada en real.',
            'nota': 'Las referencias no se copian aquí: se leen de la base activa y de Monday en solo lectura al congelar y se comprueban de nuevo al ejecutar.'}
    eb.SPEC.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('especificación', eb.SPEC, 'casos', len(eb.CASES), 'límite', LIMITS)
    return spec


eb.especificar = especificar

if __name__ == '__main__':
    if sys.argv[1:] == ['especificar']:
        especificar()
    elif sys.argv[1:] == ['congelar']:
        eb.congelar()
    elif len(sys.argv) == 4 and sys.argv[1] == 'ejecutar' and sys.argv[2] == '--autorizado':
        eb.ejecutar(sys.argv[3])
    else:
        raise SystemExit('Uso: ejecutar_revalidacion.py especificar | congelar | ejecutar --autorizado <dir_salida>. '
                         'Sin autorización no se arranca ni se llama a nada.')
