"""Cableado del evaluador de E6 por nombre de columna sobre el arnés de la base (revalidacion_r8), sin modificar sus ficheros. Sin red ni LLM.

El arnés de la base lee el recuento como el primer entero de cada fila (`by_label`) y pasa el SQL tal cual a las herramientas de contraste.
`cargar()` devuelve el módulo del arnés con:
- `by_label` sustituido por el del evaluador, que identifica etiqueta y recuento por su nombre;
- el criterio `columnas_identificadas_por_nombre` añadido a los de E6;
- `evaluador_e6.py` y este fichero entre los ficheros congelados del arnés, de modo que una congelación anterior deja de valer;
- `EVALUATION_DEPENDENCIES`, que envuelve `evaluate_e3a` para que las herramientas solo reciban la proyección normalizada.
Solo cambia cómo se evalúa E6. El backend, el revisor y los demás casos no cambian.
"""
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
R18 = HERE.parent.parent
HARNESS = R18 / 'cierre_pre_mediciones' / 'revalidacion_r8' / 'revalidacion_r8.py'
CHECK = 'columnas_identificadas_por_nombre'


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


evaluador = _load('evaluador_e6', HERE / 'evaluador_e6.py')


def cargar(name='revalidacion_r8_por_nombre'):
    """Una instancia propia del arnés, cableada. No altera otras instancias ya cargadas."""
    rv = _load(name, HARNESS)
    rv.by_label = evaluador.by_label
    rv.CRITERIA = {**rv.CRITERIA, 'e6': [*rv.CRITERIA['e6'], CHECK]}
    base_files = rv.harness_files
    rv.harness_files = lambda: [*base_files(), HERE / 'evaluador_e6.py', Path(__file__)]
    rv.EVALUATION_DEPENDENCIES = {'evaluate_e3a': lambda result, out: evaluador.evaluate_e3a_by_name(rv.e3.evaluate_e3a, result, out)}
    return rv
