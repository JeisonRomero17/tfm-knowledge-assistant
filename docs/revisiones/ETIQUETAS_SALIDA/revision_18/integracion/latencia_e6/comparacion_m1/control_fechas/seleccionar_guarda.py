"""Solo lectura: qué guarda de fechas del candidato exacto H1 es NO redundante.

Quita cada guarda por separado y compara la variante con la referencia independiente v6 sobre:
- los contraejemplos de E2 (criterios_e2.json);
- una rejilla de casos de fechas: estados OPEN, IN_PROGRESS y CLOSED; creación y cierre ausentes, pasados o futuros, en
  ambos órdenes, con duraciones por encima y por debajo de 8 horas.
Una guarda es redundante si ninguna fila de la rejilla cambia el resultado. No escribe en la base (solo lectura;
los casos son filas sintéticas de una CTE). Guarda el informe en seleccion_guarda.json.

Uso, desde prototype/ (con .env cargado por el lanzador): lanzar.py .env <este script>
"""
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
R18 = HERE.parents[3]
BASE = (HERE.parent / 'candidatos' / 'H1_candidato_1.sql').read_text(encoding='utf-8')
NOW = "(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')"
GUARDS = {
    'abierto_created_not_null': "           AND c.created_at IS NOT NULL\n           AND c.created_at <= " + NOW + "\n      THEN " + NOW,
    'abierto_created_no_futuro': "           AND c.created_at <= " + NOW + "\n      THEN " + NOW,
    'cerrado_created_not_null': "      WHEN c.status = 'CLOSED'\n           AND c.created_at IS NOT NULL\n",
    'cerrado_closed_not_null': "           AND c.closed_at IS NOT NULL\n",
    'cerrado_cierre_no_anterior': "           AND c.closed_at >= c.created_at\n",
    'cerrado_created_no_futuro': "           AND c.closed_at >= c.created_at\n           AND c.created_at <= " + NOW + "\n",
    'cerrado_cierre_no_futuro': "           AND c.closed_at <= " + NOW + "\n",
}
REPLACEMENT = {
    'abierto_created_not_null': "           AND c.created_at <= " + NOW + "\n      THEN " + NOW,
    'abierto_created_no_futuro': "      THEN " + NOW,
    'cerrado_created_not_null': "      WHEN c.status = 'CLOSED'\n",
    'cerrado_closed_not_null': "",
    'cerrado_cierre_no_anterior': "",
    'cerrado_created_no_futuro': "           AND c.closed_at >= c.created_at\n",
    'cerrado_cierre_no_futuro': "",
}
# Marcas relativas al instante de referencia que fija el arnés de E2 (t_ref).
GRID_OFFSETS = {'ausente': None, 'hace_30h': -30, 'hace_20h': -20, 'hace_5h': -5, 'hace_1h': -1, 'dentro_1h': 1,
                'dentro_5h': 5, 'dentro_20h': 20, 'dentro_30h': 30}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    from backend.app.repositories.vector_repository import get_connection
    from datetime import datetime, timedelta
    examples_module = load('contraejemplos_e2', R18 / 'e2' / 'contraejemplos_e2.py')
    ref = examples_module.load_reference()
    criteria = json.loads((R18 / 'e2' / 'criterios_e2.json').read_text(encoding='utf-8'))['contraejemplos']
    t_ref = datetime.fromisoformat(str(ref.T).replace('Z', '+00:00')).replace(tzinfo=None)  # instante fijo de la referencia, en UTC
    variants = {'H1_exacto': BASE}
    for name, old in GUARDS.items():
        assert BASE.count(old) == 1, name
        variants[name] = BASE.replace(old, REPLACEMENT[name])
    connection = get_connection()
    connection.read_only = True
    report = {'t_ref': str(t_ref), 'variantes': {}}
    try:
        with connection.cursor() as cursor:
            if t_ref is None:
                raise SystemExit('La referencia no fija t_ref.')
            grid = []
            for status in ('OPEN', 'IN_PROGRESS', 'CLOSED'):
                for created_label, created_hours in GRID_OFFSETS.items():
                    for closed_label, closed_hours in GRID_OFFSETS.items():
                        created = None if created_hours is None else (t_ref + timedelta(hours=created_hours)).isoformat(' ')
                        closed = None if closed_hours is None else (t_ref + timedelta(hours=closed_hours)).isoformat(' ')
                        outcome, _ = examples_module.reference_outcome(cursor, ref, status, created, closed)
                        grid.append({'status': status, 'created': created_label, 'closed': closed_label,
                                     'created_at': created, 'closed_at': closed, 'reference': outcome})
            for name, sql in variants.items():
                differences, failures = [], []
                for case in grid:
                    value, _ = examples_module.counted(cursor, ref, sql.strip().rstrip(';'), 'UTC', case['status'],
                                                       case['created_at'], case['closed_at'], None)
                    if value is None:
                        failures.append(case)
                    elif value != (case['reference'] == 'breached'):
                        differences.append({k: case[k] for k in ('status', 'created', 'closed', 'created_at', 'closed_at',
                                                                 'reference')} | {'contado': value})
                e2 = {}
                for key, ex in criteria.items():
                    outcome, _ = examples_module.reference_outcome(cursor, ref, ex['status'], ex['created_at'], ex['closed_at'])
                    value, _ = examples_module.counted(cursor, ref, sql.strip().rstrip(';'), ex['zone'], ex['status'],
                                                       ex['created_at'], ex['closed_at'], ex.get('updated_at'))
                    e2[key] = value is not None and value == (outcome == 'breached')
                report['variantes'][name] = {
                    'rejilla_casos': len(grid), 'rejilla_diferencias': len(differences), 'rejilla_sin_medida': len(failures),
                    'ejemplos_diferencia': differences[:5], 'contraejemplos_e2_fallidos': sorted(k for k, ok in e2.items() if not ok)}
        connection.rollback()
    finally:
        connection.close()
    (HERE / 'seleccion_guarda.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    for name, v in report['variantes'].items():
        print(f"{name:30} diferencias rejilla {v['rejilla_diferencias']:3}/{v['rejilla_casos']}  sin medida {v['rejilla_sin_medida']}  "
              f"E2 fallidos {v['contraejemplos_e2_fallidos']}  ej: {[(d['status'], d['created'], d['closed'], d['reference'], d['contado']) for d in v['ejemplos_diferencia'][:2]]}")


if __name__ == '__main__':
    main()
