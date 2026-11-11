"""Tercera revalidación de la batería de mediciones sobre referencia_r18. NO HACE LLAMADAS sin `ejecutar --autorizado`.

Reutiliza sin modificarlo el ejecutor de la batería ejecutada (bateria_mediciones/ejecutar_bateria.py, congelado en f10781d y
con resultados en f905ed1): mismos 17 casos, preguntas, resultados esperados, criterios, 3 rondas, límites, paradas y registro
de resultados. Solo cambia dónde se guardan la congelación y la especificación, y este fichero entra en los congelados. Ni la
batería ejecutada ni las revalidaciones anteriores (bateria_revalidacion/ con resultados en d951e72; bateria_revalidacion_2/ con resultados en 7e65b18) se modifican.

Comandos, desde prototype/ (el lanzador carga .env sin mostrarlo):
    ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . <este script> especificar
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> congelar                       (solo lectura: base activa y Monday)
    python -X utf8 docs/.../e4/ejecucion/lanzar.py .env <este script> ejecutar --autorizado <dir_salida>
"""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'bateria_mediciones' / 'ejecutar_bateria.py'
OBSERVED = HERE.parent / 'bateria_mediciones' / 'salida' / 'resumen.json'

_spec = importlib.util.spec_from_file_location('ejecutar_bateria_revalidacion', BASE)
eb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(eb)
eb.FROZEN = HERE / 'congelado' / 'indice.json'
eb.SPEC = HERE / 'bateria.json'
_base_harness_files = eb.harness_files


def harness_files():
    unique = {path.resolve(): path for path in [*_base_harness_files(), Path(__file__)]}
    return sorted(unique.values(), key=lambda p: p.resolve().as_posix())


eb.harness_files = harness_files
_base_especificar = eb.especificar


def especificar():
    """La especificación de la batería, más el coste observado en la ejecución sobre f10781d como referencia de presupuesto."""
    spec = _base_especificar()
    observed = json.loads(OBSERVED.read_text(encoding='utf-8'))
    spec['revalidacion'] = {
        'referencia_de_codigo': 'integracion/referencia_r18/indice.json',
        'segunda_revalidacion': {'congelada_en': '2ea8102', 'resultados_en': '7e65b18', 'exitos': '47/51', 'coste_real_usd': 3.0625},
        'revalidacion_anterior': {'congelada_en': '8880be2', 'resultados_en': 'd951e72', 'estado': 'incompleta: detenida en R1 por insufficient_quota', 'coste_real_usd': 0.8627},
        'batería_anterior': {'congelada_en': 'f10781d', 'resultados_en': 'f905ed1', 'exitos': '45/51',
                             'coste_usd': observed['ledger']['cost_usd'], 'intentos': observed['ledger']['attempts'],
                             'peticiones': observed['ledger']['requests']},
        'coste_estimado_total_usd': {'minimo': round(observed['ledger']['cost_usd'], 2), 'previsto': 3.6, 'nota': 'Requiere saldo suficiente en la cuenta de OpenAI antes de empezar.'},
    }
    eb.SPEC.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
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
