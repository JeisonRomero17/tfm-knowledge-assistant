"""Cableado de los evaluadores por nombre de columna sobre el arnés de la base (revalidacion_r8), sin modificar sus ficheros. Sin red ni LLM.

El arnés de la base lee el recuento por posición: en E6, como el primer entero de cada fila (`by_label`); en E3b, como el primer texto y el
primer entero (`comprobar_e3.evaluate_e3b`). En E6, además, la respuesta solo debía contener algún entero de cada fila.
`cargar()` devuelve una instancia propia del arnés con:
- E6: `by_label` por nombre, `EVALUATION_DEPENDENCIES` (las herramientas solo reciben la proyección normalizada) y
  `respuesta_contiene_cada_fila` como asociación agente-recuento;
- E3b: `evaluate_e3b` con `resultado_igual_referencia` por nombre;
- el criterio `columnas_identificadas_por_nombre` añadido a E6 y a E3b;
- los evaluadores y este fichero entre los ficheros congelados, así que una congelación anterior deja de valer.
Solo cambia cómo se evalúa. El backend, el revisor, las preguntas y las referencias no cambian.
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
por_nombre = _load('evaluador_por_nombre', HERE / 'evaluador_por_nombre.py')


def cargar(name='revalidacion_r8_por_nombre'):
    """Una instancia propia del arnés, cableada. No altera otras instancias ya cargadas."""
    rv = _load(name, HARNESS)
    rv.by_label = evaluador.by_label
    rv.CRITERIA = {**rv.CRITERIA, 'e6': [*rv.CRITERIA['e6'], CHECK], 'e3b': [*rv.CRITERIA['e3b'], CHECK]}
    base_files = rv.harness_files
    rv.harness_files = lambda: [*base_files(), HERE / 'evaluador_e6.py', HERE / 'evaluador_por_nombre.py', Path(__file__)]
    base_e3b = rv.e3.evaluate_e3b
    rv.e3.evaluate_e3b = lambda result, reference_rows, guard: por_nombre.evaluate_e3b_by_name(base_e3b, result, reference_rows, guard)
    rv.EVALUATION_DEPENDENCIES = {'evaluate_e3a': lambda result, out: por_nombre.evaluate_e3a_with_association(
        rv.e3.evaluate_e3a, rv.ve.state_total_pairs_match, result, out)}
    return rv
