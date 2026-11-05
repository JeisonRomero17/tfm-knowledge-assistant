"""Reúne cada TestCase definido en verificar_*.py una sola vez y lo ejecuta.

Se lanza a través de run_offline.py para heredar el bloqueo de .env y red.
"""
import importlib
import inspect
import pathlib
import sys
import unittest

root = pathlib.Path.cwd()
loader = unittest.TestLoader()
suite = unittest.TestSuite()
seen = set()
for path in sorted(root.glob("verificar_*.py")):
    module = importlib.import_module(path.stem)
    for _, cls in inspect.getmembers(module, inspect.isclass):
        # Solo clases definidas en su propio archivo: evita duplicar la cadena.
        if not issubclass(cls, unittest.TestCase) or cls.__module__ != module.__name__:
            continue
        key = (cls.__module__, cls.__qualname__)
        if key not in seen:
            seen.add(key)
            suite.addTests(loader.loadTestsFromTestCase(cls))
print(f"Clases TestCase únicas: {len(seen)}", file=sys.stderr)
result = unittest.TextTestRunner(verbosity=1).run(suite)
sys.exit(0 if result.wasSuccessful() else 1)
