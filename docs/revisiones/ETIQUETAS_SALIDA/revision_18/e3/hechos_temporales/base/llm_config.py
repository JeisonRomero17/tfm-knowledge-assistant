"""Modelos configurables de la revisión documental (revisión 18).

Solo afectan a la extracción de reglas documentales y a su comprobación contra el SQL. El planificador, la
generación y la síntesis conservan su modelo. Se leen del entorno del proceso; sin valor, se usa el modelo
de producción actual y el esfuerzo por defecto del modelo (no se envía `reasoning`).
"""
import os

DEFAULT_MODEL = "gpt-5.4-mini"
SETTINGS = {
    "extraction": ("DOCUMENTARY_EXTRACTION_MODEL", "DOCUMENTARY_EXTRACTION_EFFORT"),
    "check": ("DOCUMENTARY_CHECK_MODEL", "DOCUMENTARY_CHECK_EFFORT"),
}
EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh", "max"}


def documentary_model(stage):
    """(modelo, esfuerzo o None) para 'extraction' o 'check'."""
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
