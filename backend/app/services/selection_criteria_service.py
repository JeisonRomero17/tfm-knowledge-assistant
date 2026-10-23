"""Separación entre criterios de pertenencia y preferencias de salida."""
import copy
import re


PRESENTATION_KEYS = frozenset({
    "count_request", "list_request", "requested_operation", "presentation",
    "output_columns", "result_format", "order_by", "requested_fields", "limit",
    "output_request",
})


def assert_selection_criteria(criteria):
    invalid = [key for key in criteria if key.strip().casefold() in PRESENTATION_KEYS]
    if invalid:
        raise ValueError(
            "Claves de presentación dentro de los criterios de selección: "
            + ", ".join(invalid)
            + ". No las conviertas en condiciones WHERE ni inventes IS NOT NULL. "
            "Los campos van en columns; la cantidad en limit y el orden en order_by."
        )


def _legacy_output_columns(statement):
    # Migración conservadora de descripciones simples conocidas. No interpretar
    # libremente frases que puedan contener restricciones de pertenencia.
    fields = {
        "identificador del caso": "case_id", "identificador": "case_id",
        "identificadores del caso": "case_id", "identificadores": "case_id",
        "case_id": "case_id", "prioridad": "priority", "priority": "priority",
        "estado": "status", "status": "status",
    }
    parts = re.split(r"\s*(?:,|;|\by\b|\be\b)\s*", statement.strip().rstrip(".").casefold())
    if not parts or any(part not in fields for part in parts):
        return None
    return {fields[part] for part in parts}


def normalize_legacy_selection(state):
    """Retira solo preferencias históricas inequívocas; no modifica el original."""
    result = copy.deepcopy(state)
    removed = []
    for scope in (result or {}).get("scopes", []):
        criteria = scope.get("criteria", {})
        contract = scope.get("selection_contract") or {}
        bindings = contract.get("bindings") or {}
        for key in list(criteria):
            kind = key.strip().casefold()
            if kind not in {"requested_fields", "limit"}:
                continue
            criterion = criteria[key]
            statement = criterion.get("statement", "")
            saved = bindings.get(key) or {}
            conditions = (saved.get("binding") or {}).get("conditions", [])
            safe = False
            if criterion.get("origin") == "user" and kind == "limit":
                safe = bool(re.fullmatch(
                    r"(?:mostrar|listar|devolver)\s+(?:hasta\s+)?[1-9]\d*\s+"
                    r"(?:registros|casos|filas|resultados)\.?", statement.strip(), re.I,
                )) and not conditions
            elif criterion.get("origin") == "user" and kind == "requested_fields":
                columns = _legacy_output_columns(statement)
                explicit_null_filter = re.search(
                    r"\b(?:not[_\s]+null|is[_\s]+not[_\s]+null|no\s+nul\w*|no\s+vac[ií]\w*)\b",
                    criterion.get("evidence_quote", ""), re.I,
                )
                safe = bool(columns) and not explicit_null_filter and all(
                    c.get("kind") == "column" and c.get("column") in columns
                    and c.get("operator") == "not_null" and c.get("duration") is None
                    and c.get("values") == [] for c in conditions
                )
            if not safe:
                raise ValueError(
                    "El análisis guardado mezcla preferencias de salida con posibles filtros. "
                    "Indica de nuevo la población y los filtros que deseas conservar; "
                    "no es seguro quitar automáticamente esa entrada histórica."
                )
            del criteria[key]
            bindings.pop(key, None)
            removed.append(key)
    if removed:
        print("[ANALYSIS STATE] Normalización histórica: retiradas claves de salida:", removed)
    return result
