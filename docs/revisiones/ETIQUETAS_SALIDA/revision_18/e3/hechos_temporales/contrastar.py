"""Contraste de solo lectura (sin LLM) de un candidato de Sol guardado y de sus contraejemplos de zona con la
lectura independiente v6, con el mismo evaluador de la comparación de modelo. Muestra qué es correcto o no según
la referencia, frente a lo que solo describen los hechos temporales (sin veredicto).

Uso, desde la copia aislada: ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
COMPARISON = HERE.parent / 'comparacion_modelo'
NOW_UTC = "(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')"


def main():
    spec = importlib.util.spec_from_file_location('comparar', COMPARISON / 'comparar.py')
    comparar = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(comparar)
    from backend.app.services.sql_semantic_validator_service import _operation_facts
    schema = json.loads((HERE.parents[1] / 'e2' / 'esquema_dominio_cobalto.json').read_text(encoding='utf-8'))
    sol = (COMPARISON / 'ejecucion' / 'salida' / '10_sol_reparacion_1' / 'candidato.sql').read_text(encoding='utf-8')
    cases = {
        'sol_guardado': sol,
        'zona_equivocada': sol.replace("AT TIME ZONE 'UTC'", "AT TIME ZONE 'America/Lima'"),
        'conversion_parcial': sol.replace(NOW_UTC, 'CURRENT_TIMESTAMP', 1),
        'mezcla_con_y_sin_zona': sol.replace('c.closed_at <= ' + NOW_UTC, "(c.closed_at AT TIME ZONE 'UTC') <= " + NOW_UTC, 1),
        'sin_conversion': sol.replace(NOW_UTC, 'CURRENT_TIMESTAMP'),
    }
    report = {}
    for name, sql in cases.items():
        evaluation = comparar.evaluate({'answerable': True, 'sql': sql}, HERE / 'salida' / name)
        tc = _operation_facts(sql, schema)['temporal_context']
        report[name] = {
            'category': evaluation['category'], 'wrong': evaluation['wrong'], 'inconclusive': evaluation['inconclusive'],
            'facts_current_instant': [(c['form'], c['zone'], c['result_type'], c['occurrences'])
                                      for f in tc['current_time_functions'] for c in f['conversions']],
            'facts_columns': sorted({(r['reference'], r['zone_form'], r['zone'], r['result_type']) for r in tc['naive_timestamp_references']}, key=repr),
        }
        print(name, '->', evaluation['category'], '| hechos instante:', report[name]['facts_current_instant'],
              '| fallos:', [w[:60] for w in evaluation['wrong']][:3])
    (HERE / 'contraste.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    return report


if __name__ == '__main__':
    main()
