"""Referencia de P8 calculada de forma independiente: definición del registro y recuento por estado. Solo lectura, sin LLM."""
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('r14', HERE / 'validacion_periodos_r14.py')
r14 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r14)
from backend.app.core.schema_registry import SCHEMA_REGISTRY  # noqa: E402

table = SCHEMA_REGISTRY['cobalto']['tables']['support.cases']
definition = re.search(r"'Casos abiertos' incluye ([A-Z_]+) e ([A-Z_]+)\.", json.dumps(table, ensure_ascii=False))
states = set(definition.groups()) if definition else set()
catalog = set(table['categorical_values']['status'])
rows = dict(r14.rv.e4._read_only([('SELECT status, count(*) FROM support.cases GROUP BY status', None)])[0])
by_definition = sum(int(rows.get(state, 0)) for state in states)
reference = r14.rv.references_now()['P8']
print('definicion_registrada:', sorted(states))
print('catalogo_de_estados:', sorted(catalog))
print('recuento_por_estado:', {key: int(value) for key, value in sorted(rows.items())})
print('suma_segun_definicion:', by_definition)
print('referencia_congelable:', reference)
checks = {'la_definicion_coincide_con_el_arnes': states == set(r14.OPEN_STATES), 'los_estados_son_del_catalogo': states <= catalog,
          'no_hay_estados_fuera_del_catalogo': set(rows) <= catalog, 'la_suma_coincide_con_la_referencia': by_definition == reference}
print('comprobaciones:', checks)
print('RESULTADO:', 'CUMPLE' if all(checks.values()) else 'NO CUMPLE')
sys.exit(0 if all(checks.values()) else 1)
