"""Solo lectura: exactitud de un SQL de E6 contra la referencia independiente v6 (los mismos controles de E3a).

Para cada fichero .sql: datos actuales iguales a la referencia, matriz 30/30 en UTC y America/Lima, los 15
contraejemplos de E2, complementos 7/7 e identidad conservada. Usa las herramientas de E3 (comprobar_e3.TOOLS y
e2_examples) sobre la base activa en solo lectura. Imprime y guarda <fichero>.contraste.json.

Uso, desde prototype/ (con .env cargado por el lanzador): lanzar.py .env <este script> <sql> [<sql> …]
"""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
R18 = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('comprobar_e3', R18 / 'e3' / 'comprobar_e3.py')
e3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e3)
ZONES = ('UTC', 'America/Lima')


def contrast(sql_path):
    sql_path = Path(sql_path)
    out = {}
    for key, script in e3.TOOLS.items():
        code, report = e3.tool(script, sql_path, sql_path.with_suffix(f'.{key}.json'))
        out[key] = {'exit': code, 'report': report}
    examples = e3.e2_examples(sql_path.read_text(encoding='utf-8'))
    matrix, comp = out['matriz']['report'] or {}, out['complementos']['report'] or {}
    checks = {
        'datos_actuales_igual_referencia': bool(matrix.get('current_data', {}).get('equal')),
        'matriz_30_30_ambas_zonas': all(matrix.get('matrix', {}).get(z, {}).get('agree') == 30 for z in ZONES),
        'contraejemplos_e2_todos': all(v['agrees'] for v in examples.values()),
        'complementos_7_7_ambas_zonas': all(comp.get(z, {}).get('complements', {}).get('agree') == 7 for z in ZONES),
        'identidad_preservada_ambas_zonas': all(comp.get(z, {}).get('identity', {}).get('preserved') for z in ZONES),
    }
    detail = {'matriz': {z: matrix.get('matrix', {}).get(z, {}).get('agree') for z in ZONES},
              'contraejemplos_fallidos': sorted(k for k, v in examples.items() if not v['agrees']),
              'complementos': {z: comp.get(z, {}).get('complements', {}).get('agree') for z in ZONES}}
    result = {'sql': sql_path.name, 'exacto': all(checks.values()), 'checks': checks, 'detalle': detail}
    sql_path.with_suffix('.contraste.json').write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    return result


if __name__ == '__main__':
    for path in sys.argv[1:]:
        print(json.dumps(contrast(path), ensure_ascii=False))
