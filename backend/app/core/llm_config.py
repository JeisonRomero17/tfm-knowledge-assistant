"""Modelos configurables por etapa (revisión 18).

- 'extraction' y 'check': extracción de reglas documentales y su comprobación contra el SQL.
- 'sql_generation': la llamada final de generación de SQL y la de reparación (TextToSQLService.generate y
  repair). No afecta a la revisión de predicados ni al plan de salida previos a la generación, ni a las revisiones
  de criterios y de operación, que conservan su modelo.
- 'synthesis': la generación inicial de la síntesis y su única corrección (SynthesisService.synthesize). No afecta
  al revisor de afirmaciones de recuperación, que conserva su modelo.

El planificador y el estado de análisis conservan su modelo. Se leen del entorno del proceso; sin
valor, se usa el modelo de producción actual y el esfuerzo por defecto del modelo (no se envía `reasoning`), de
modo que las peticiones son las mismas que sin esta configuración.
"""
import os

DEFAULT_MODEL = "gpt-5.4-mini"
SETTINGS = {
    "extraction": ("DOCUMENTARY_EXTRACTION_MODEL", "DOCUMENTARY_EXTRACTION_EFFORT"),
    "check": ("DOCUMENTARY_CHECK_MODEL", "DOCUMENTARY_CHECK_EFFORT"),
    "sql_generation": ("SQL_GENERATION_MODEL", "SQL_GENERATION_EFFORT"),
    "synthesis": ("SYNTHESIS_MODEL", "SYNTHESIS_EFFORT"),
}
EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh", "max"}


def documentary_model(stage):
    """(modelo, esfuerzo o None) de la etapa ('extraction', 'check', 'sql_generation' o 'synthesis')."""
    model_name, effort_name = SETTINGS[stage]
    model = (os.environ.get(model_name) or DEFAULT_MODEL).strip()
    effort = (os.environ.get(effort_name) or "").strip() or None
    if effort is not None and effort not in EFFORTS:
        raise ValueError(f"{effort_name} no válido: {effort!r}.")
    return model, effort


def request_options(stage):
    """Argumentos de responses.parse para la etapa: modelo y, si se configuró, el esfuerzo."""
    model, effort = documentary_model(stage)
    return {"model": model, **({"reasoning": {"effort": effort}} if effort else {})}
