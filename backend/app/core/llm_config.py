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
import json
import os

DEFAULT_MODEL = "gpt-5.4-mini"
SETTINGS = {
    "extraction": ("DOCUMENTARY_EXTRACTION_MODEL", "DOCUMENTARY_EXTRACTION_EFFORT"),
    "check": ("DOCUMENTARY_CHECK_MODEL", "DOCUMENTARY_CHECK_EFFORT"),
    "sql_generation": ("SQL_GENERATION_MODEL", "SQL_GENERATION_EFFORT"),
    "synthesis": ("SYNTHESIS_MODEL", "SYNTHESIS_EFFORT"),
}
EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh", "max"}

PROFILE_VARIABLE = "LLM_PROFILE"
PROFILES = {"default", "validated", "custom"}
# Configuración con la que se validó el flujo completo (README, sección 5.1).
VALIDATED_ENV = {
    name: value
    for model_name, effort_name in SETTINGS.values()
    for name, value in ((model_name, "gpt-6.1-sol"), (effort_name, "medium"))
}
# Etapas con modelo fijo en su servicio: no dependen de estas variables. Solo para informar.
FIXED_STAGES = {
    stage: DEFAULT_MODEL
    for stage in ("planner", "analysis_state", "predicate_review", "output_plan",
                  "criteria_review", "operation_review", "retrieval_assertion_review")
}


class LLMConfigurationError(ValueError):
    """La configuración de modelos es contradictoria o incompleta: el backend no debe arrancar."""


def _read(environ, name):
    return (environ.get(name) or "").strip() or None


def effective_configuration(environ=None):
    """Configuración efectiva y sus problemas, sin efectos. Solo nombres de modelo: nunca credenciales.

    Sin ninguna variable se usa el modelo predeterminado, como hasta ahora. LLM_PROFILE declara la intención:
    default (predeterminados, sin variables), validated (las 8 variables validadas) o custom (cada etapa
    definida o predeterminada a propósito). Sin perfil, un conjunto parcial o distinto del validado no se
    interpreta: se informa como problema.
    """
    environ = os.environ if environ is None else environ
    values = {name: _read(environ, name) for name in VALIDATED_ENV}
    declared = _read(environ, PROFILE_VARIABLE)
    defined = sorted(name for name, value in values.items() if value)
    missing = sorted(name for name, value in values.items() if not value)
    different = sorted(name for name, value in values.items() if value and value != VALIDATED_ENV[name])
    matches_validated = not missing and not different
    problems = []
    stages = {}
    for stage, (model_name, effort_name) in SETTINGS.items():
        model, effort = values[model_name], values[effort_name]
        stages[stage] = {"model": model or DEFAULT_MODEL, "model_origin": "variable" if model else "predeterminado",
                         "effort": effort, "effort_origin": "variable" if effort else "predeterminado"}
        if effort and effort not in EFFORTS:
            problems.append(f"{effort_name} no válido.")
    if declared is not None and declared not in PROFILES:
        problems.append(f"{PROFILE_VARIABLE} no válido: use default, validated o custom.")
    if declared == "default" and defined:
        problems.append(f"{PROFILE_VARIABLE}=default es incompatible con variables definidas: {defined}.")
    elif declared == "validated" and not matches_validated:
        problems.append(f"{PROFILE_VARIABLE}=validated requiere las 8 variables validadas. Faltan: {missing}. Distintas: {different}.")
    elif declared == "custom":
        for stage, (model_name, effort_name) in SETTINGS.items():
            if values[effort_name] and not values[model_name]:
                problems.append(f"{effort_name} está definido sin {model_name}.")
    elif declared is None and defined and not matches_validated:
        problems.append("Configuración de modelos incompleta o no validada. "
                        f"Faltan: {missing}. Distintas: {different}. "
                        f"Complete las 8 variables o declare {PROFILE_VARIABLE}=custom.")
    profile = declared if declared in PROFILES else ("validated" if matches_validated else "default" if not defined else None)
    return {"profile": profile, "declared": declared, "validated": matches_validated and not problems,
            "stages": stages, "fixed_stages": FIXED_STAGES, "problems": problems}


def announce_configuration(environ=None):
    """Publica en el log la configuración efectiva y detiene el arranque si tiene problemas."""
    configuration = effective_configuration(environ)
    print("[LLM CONFIG]", json.dumps(configuration, ensure_ascii=False, sort_keys=True), flush=True)
    if configuration["problems"]:
        raise LLMConfigurationError(" ".join(configuration["problems"]))
    return configuration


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
