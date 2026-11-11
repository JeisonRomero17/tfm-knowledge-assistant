"""Pruebas SIN red, LLM ni base del ejecutor de la revalidación.

Ejecuta todas las pruebas del ejecutor de la batería (bateria_mediciones/prueba_bateria_offline.py, sin modificarlo) contra el
ejecutor de la revalidación, reproduciendo las mismas salidas reales grabadas, y añade las propias de la revalidación.
"""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, '.')
HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rev = load('ejecutar_revalidacion_prueba', HERE / 'ejecutar_revalidacion.py')
base_tests = load('prueba_bateria_base', HERE.parent / 'bateria_mediciones' / 'prueba_bateria_offline.py')
base_tests.eb, base_tests.vh = rev.eb, rev.eb.vh
for _name in dir(base_tests):
    _value = getattr(base_tests, _name)
    if isinstance(_value, type) and issubclass(_value, unittest.TestCase) and _value.__module__ == base_tests.__name__:
        globals()[_name] = _value


class RevalidacionPropiaTests(unittest.TestCase):
    def test_paths_and_frozen_files(self):
        self.assertEqual(rev.eb.FROZEN, HERE / 'congelado' / 'indice.json')
        self.assertEqual(rev.eb.SPEC, HERE / 'bateria.json')
        names = [path.name for path in rev.eb.harness_files()]
        self.assertIn('ejecutar_revalidacion.py', names)
        self.assertIn('ejecutar_bateria.py', names)

    def test_same_plan_as_the_executed_battery(self):
        executed = json.loads((HERE.parent / 'bateria_mediciones' / 'congelado' / 'indice.json').read_text(encoding='utf-8'))
        self.assertEqual(rev.eb.plan(), executed['plan'])

    def test_the_code_reference_is_r16(self):
        self.assertEqual(rev.eb.vh.codigo.REFERENCE.parent.name, 'referencia_r16')
        reference = json.loads(rev.eb.vh.codigo.REFERENCE.read_text(encoding='utf-8'))
        self.assertEqual(reference['code'], rev.eb.vh.codigo.backend_code())

    def test_the_executed_battery_is_untouched(self):
        executed = HERE.parent / 'bateria_mediciones'
        self.assertTrue((executed / 'salida' / 'resumen.json').exists())
        self.assertNotEqual(rev.eb.FROZEN, executed / 'congelado' / 'indice.json')


if __name__ == '__main__':
    unittest.main(verbosity=1)
