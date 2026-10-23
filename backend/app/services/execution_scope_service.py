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
            bindings = contract.get("bindings", {})
            conditions = [
                (condition, value.get("criterion", {}))
                for value in bindings.values()
                for condition in value.get("binding", {}).get("conditions", [])
            ]
            labels = {"priority": "Prioridad", "status": "Estado"}
            operators = {"eq": "igual a", "ne": "distinto de", "gt": "mayor que",
                "ge": "mayor o igual que", "lt": "menor que", "le": "menor o igual que",
                "in": "uno de", "not_in": "ninguno de", "is_null": "sin valor",
                "not_null": "con valor", "between": "entre"}
            for condition, criterion in conditions:
                kind = condition.get("kind")
                operator = condition.get("operator")
                values = ", ".join(map(_text, condition.get("values", [])))
                if kind == "column":
                    column = _text(condition.get("column", "Campo"))
                    label = labels.get(column, column)
                    if operator == "eq":
                        parts.append(f"{label}: {values}")
                    else:
                        parts.append(f"{label}: {operators.get(operator, operator)} {values}".rstrip())
                elif kind == "duration":
                    duration = condition.get("duration") or {}
                    unit = {"hours": "horas", "minutes": "minutos", "days": "días"}.get(duration.get("unit"), "unidades")
                    origin = "objetivo elegido por el usuario" if criterion.get("origin") == "user" else "objetivo documental"
                    parts.append(f"duración {operators.get(operator, operator)} {values} {unit} ({origin})")
                    names = {"created_at": "creación", "closed_at": "cierre"}
                    start = _text(duration.get("start_column", "inicio"))
                    end = _text(duration.get("end_column", "fin"))
                    start, end = names.get(start, start), names.get(end, end)
                    allowed = None
                    for other, _ in conditions:
                        if (other.get("kind") == "column"
                            and other.get("column") == duration.get("status_column")
                            and other.get("operator") in {"eq", "in"}):
                            values_set = set(map(str, other.get("values", [])))
                            allowed = values_set if allowed is None else allowed & values_set
                    finished = [v for v in duration.get("finished_values", []) if allowed is None or str(v) in allowed]
                    running = [v for v in duration.get("running_values", []) if allowed is None or str(v) in allowed]
                    if finished:
                        parts.append(f"{'/'.join(finished)}: desde {start} hasta {end}")
                    if running:
                        parts.append(f"{'/'.join(running)}: desde {start} hasta el momento de la consulta")
                else:
                    # No ocultar condiciones desconocidas con una descripción inventada.
                    statement = criterion.get("statement")
                    if statement:
                        parts.append(_text(statement))
            if not conditions:
                parts.append("sin filtros adicionales")
            if parts:
                display_domain = domain[:1].upper() + domain[1:]
                details = "\n".join("  - " + item for item in dict.fromkeys(parts))
                descriptions.append(f"**Registros de {display_domain}:**\n" + details)
    return descriptions


def append_scope(answer, step_results):
    descriptions = scope_descriptions(step_results)
    if not descriptions:
        return answer
    return answer.rstrip() + "\n\n**Criterios aplicados**\n\n" + "\n".join("- " + text for text in descriptions)
