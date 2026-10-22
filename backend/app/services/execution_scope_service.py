"""Public scope descriptions from successful tool results, never from a proposed plan."""

def _text(value):
    return str(value).replace("\n", " ").replace("\r", " ").strip()


def scope_descriptions(step_results):
    descriptions = []
    for step in step_results.values():
        if step.get("status") != "success":
            continue
        data = step.get("result")
        data = data if isinstance(data, dict) else {}
        if data.get("status") == "not_answerable":
            continue
        domain = step.get("domain") or data.get("project") or data.get("domain")
        domain = _text(domain) if domain else "proyecto no identificado"
        tool = step.get("tool")
        parts = []
        if tool == "monday_search":
            criteria = data.get("applied_criteria")
            if criteria is None:
                continue  # Older results cannot establish readable filters reliably.
            for item in criteria:
                values = " o ".join(_text(v) for v in item.get("values", []))
                parts.append(f"{_text(item.get('column', 'columna'))}: {values}")
            if data.get("text_search"):
                parts.append("búsqueda textual: " + _text(data["text_search"]))
            if not parts:
                parts.append("sin filtros adicionales")
            if data.get("truncated"):
                parts.append("listado limitado; no representa el total de coincidencias")
            display_domain = domain[:1].upper() + domain[1:]
            descriptions.append(f"**Tareas de {display_domain}:** " + "; ".join(parts))
        elif tool == "sql_query":
            contract = data.get("selection_contract")
            if not isinstance(contract, dict):
                continue  # Free SQL scope is explained by synthesis from executed SQL.
            for value in contract.get("bindings", {}).values():
                criterion = value.get("criterion", {})
                statement = criterion.get("statement")
                if statement:
                    origin = criterion.get("origin")
                    suffix = " (según documentación)" if origin == "documentation" else ""
                    parts.append(_text(statement).rstrip(".") + suffix)
                for condition in value.get("binding", {}).get("conditions", []):
                    if condition.get("kind") != "duration":
                        continue
                    duration = condition.get("duration") or {}
                    unit = {"hours": "horas", "minutes": "minutos", "days": "días"}.get(duration.get("unit"), "unidades")
                    operator = {"gt": "mayor que", "ge": "mayor o igual que", "lt": "menor que", "le": "menor o igual que", "eq": "igual a", "ne": "distinto de"}.get(condition.get("operator"), condition.get("operator"))
                    values = ", ".join(map(_text, condition.get("values", [])))
                    origin = "objetivo elegido por el usuario" if criterion.get("origin") == "user" else "objetivo documental"
                    parts.append(f"duración {operator} {values} {unit} ({origin})")
                    start = _text(duration.get("start_column", "inicio"))
                    end = _text(duration.get("end_column", "fin"))
                    names = {"created_at": "creación", "closed_at": "cierre"}
                    start, end = names.get(start, start), names.get(end, end)
                    finished = "/".join(duration.get("finished_values", []))
                    running = "/".join(duration.get("running_values", []))
                    if finished:
                        parts.append(f"{finished}: desde {start} hasta {end}")
                    if running:
                        parts.append(f"{running}: desde {start} hasta el momento de la consulta")
            if not any(
                value.get("binding", {}).get("conditions")
                for value in contract.get("bindings", {}).values()
            ):
                parts.append("sin filtros adicionales")
            if parts:
                display_domain = domain[:1].upper() + domain[1:]
                descriptions.append(f"**Registros de {display_domain}:** " + "; ".join(dict.fromkeys(parts)))
    return descriptions


def append_scope(answer, step_results):
    descriptions = scope_descriptions(step_results)
    if not descriptions:
        return answer
    return answer.rstrip() + "\n\n**Criterios aplicados**\n\n" + "\n".join("- " + text for text in descriptions)
