from backend.app.services.monday_confirmed_filters_service import (
    build_confirmed_monday_filters,
)


def get_confirmation_scopes(confirmation: dict) -> list[dict]:
    """Normaliza solicitudes nuevas y anteriores de un solo paso."""
    query_plan = confirmation["query_plan"]
    scopes = query_plan.get("confirmation_steps")

    if scopes is None:
        scopes = [{
            "step_id": query_plan["confirmed_step_id"],
            "project": confirmation["project"],
            "board_id": str(confirmation["board_id"]),
            "resolved_filters": query_plan.get("resolved_filters", []),
            "unresolved_filters": query_plan.get("unresolved_filters", []),
        }]

    if not isinstance(scopes, list) or not scopes:
        raise ValueError("No hay pasos pendientes válidos.")

    seen = set()

    for scope in scopes:
        for key in ("step_id", "project", "board_id"):
            if not isinstance(scope.get(key), str) or not scope[key]:
                raise ValueError(
                    "Un paso pendiente no identifica su contexto."
                )

        if scope["step_id"] in seen:
            raise ValueError("Hay pasos pendientes duplicados.")

        seen.add(scope["step_id"])
        unresolved = scope.get("unresolved_filters")

        if not isinstance(unresolved, list) or not unresolved:
            raise ValueError(
                "Un paso no contiene condiciones pendientes."
            )

        for item in unresolved:
            if any(
                not isinstance(item.get(key), str) or not item[key]
                for key in ("column_id", "column_name", "term")
            ):
                raise ValueError(
                    "Una condición pendiente es inválida."
                )

        ids = [item["column_id"] for item in unresolved]

        if len(ids) != len(set(ids)):
            raise ValueError(
                "Hay columnas pendientes duplicadas en un paso."
            )

    return scopes


def build_step_confirmations(
    confirmation: dict,
    selections: list[dict] | None = None,
) -> dict[str, dict]:
    """Separa y valida las selecciones por paso."""
    scopes = get_confirmation_scopes(confirmation)

    if selections is None:
        group = confirmation["confirmed_selection"]

        if group.get("status") != "confirmed":
            raise ValueError(
                "La selección todavía no está confirmada."
            )

        selections = group.get("selections")

        if selections is None and "column_id" in group:
            selections = [group]

    if not isinstance(selections, list) or not selections:
        raise ValueError("No hay selecciones válidas.")

    by_step = {
        scope["step_id"]: []
        for scope in scopes
    }

    for selection in selections:
        step_id = selection.get("step_id")

        # Compatibilidad con solicitudes anteriores de un paso.
        if step_id is None and len(scopes) == 1:
            step_id = scopes[0]["step_id"]

        if step_id not in by_step:
            raise ValueError(
                "Una selección no identifica un paso pendiente."
            )

        by_step[step_id].append(selection)

    result = {}

    for scope in scopes:
        group = {
            "status": "confirmed",
            "selections": by_step[scope["step_id"]],
        }

        # Reutilizar cobertura exacta y filtros literales.
        build_confirmed_monday_filters(scope, group)

        result[scope["step_id"]] = {
            "status": "confirmed",
            "project": scope["project"],
            "board_id": scope["board_id"],
            "original_question": confirmation.get("original_question"),
            "query_plan": scope,
            "confirmed_selection": group,
        }

    return result