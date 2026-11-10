"""Contraste en solo lectura de los dos SQL guardados de E6 con las herramientas de la base, leídos por nombre y, para comparar, por posición. Sin LLM.

Se ejecuta contra la base AISLADA (tfm_aislada, puerto 5434), con datos idénticos a los validados; se niega con cualquier otra base.
Uso, desde prototype/: python -X utf8 docs/.../e4/ejecucion/lanzar.py <ruta del .env aislado> <este script>
"""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    from backend.app.repositories.vector_repository import POSTGRES_DB, POSTGRES_PORT
    if (POSTGRES_PORT, POSTGRES_DB) != ('5434', 'tfm_aislada'):
        raise SystemExit('No es la base aislada: no se ejecuta.')
    cab = load('cableado_e6', HERE / 'cableado.py')
    ev, rv = cab.evaluador, cab.cargar()
    original = load('revalidacion_r8_original', cab.HARNESS)
    e3 = rv.e3
    fixture = json.loads((HERE / 'sql_guardados_e6.json').read_text(encoding='utf-8'))
    reference = rv.e6_reference_by_label()
    report = {'base': {'puerto': POSTGRES_PORT, 'nombre': POSTGRES_DB}, 'referencia_independiente': reference,
              'referencia_igual_a_la_registrada': reference == fixture['referencia_e6'], 'brazos': {}}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for arm, item in fixture['brazos'].items():
            data = item['result']
            label, count = ev.resolve_columns(list(data['rows'][0]))
            sql = ev.normalized_sql(data['generated_sql'], label, count)
            path = Path(folder) / f'{arm}.sql'
            path.write_text(sql, encoding='utf-8')
            _, matrix = e3.tool(e3.TOOLS['matriz'], path, Path(folder) / f'{arm}_m.json')
            _, complements = e3.tool(e3.TOOLS['complementos'], path, Path(folder) / f'{arm}_c.json')
            e2 = rv.e2_under_contract(sql)
            utc, lima = rv.run_through_executor(sql, 'UTC'), rv.run_through_executor(sql, 'America/Lima')
            raw_utc = rv.run_through_executor(data['generated_sql'], 'UTC')
            checks = {'datos_actuales_igual_referencia': bool(matrix['current_data']['equal']), 'contrato_utc_matriz_30_30': matrix['matrix']['UTC']['agree'] == 30,
                      'contrato_utc_complementos_7_7': complements['UTC']['complements']['agree'] == 7, 'contrato_utc_identidad': bool(complements['UTC']['identity']['preserved']),
                      'contrato_utc_contraejemplos_e2': all(x['agrees'] for x in e2.values()), 'ejecutor_utc_igual_referencia': ev.by_label(utc) == reference,
                      'ejecutor_lima_igual_utc': lima == utc}
            report['brazos'][arm] = {'columnas': data['columns'], 'columna_etiqueta': label, 'columna_recuento': count, 'criterios_por_nombre': checks,
                                     'todos_por_nombre': all(checks.values()), 'matriz_utc': matrix['matrix']['UTC']['agree'],
                                     'complementos_utc': complements['UTC']['complements']['agree'], 'contraejemplos_e2': f"{sum(x['agrees'] for x in e2.values())}/{len(e2)}",
                                     'lectura_por_nombre': ev.by_label(utc), 'lectura_posicional_de_la_base_sql_original': original.by_label(raw_utc),
                                     'posicional_igual_referencia': original.by_label(raw_utc) == reference}
    out = HERE / 'reevaluacion'
    out.mkdir(exist_ok=True)
    (out / 'resultado.json').write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=1, default=str))


if __name__ == '__main__':
    main()
