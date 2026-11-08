"""Public scope descriptions from successful tool results, never from a proposed plan."""

def _text(value):
    return str(value).replace("\n", " ").replace("\r", " ").strip()


# Qué cuenta total_count en cada herramienta.
# population_matches: elementos que cumplen la consulta (Monday recorre el tablero).
# result_rows: filas del resultado del SQL ejecutado; LIMIT, agrupación o
# agregación hacen que no equivalgan a registros de la población.
_SIZE_SOURCES = {
    "monday_search": ("items", "count", "population_matches", "elementos"),
    "sql_query": ("rows", "total_row_count", "result_rows", "filas del resultado"),
}


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def result_size(tool, data):
    """Tamaño declarado por la herramienta; nunca deduce un total desconocido.

    returned_count: elementos o filas que la herramienta incluyó en el resultado.
    total_count: total según measures, o returned_count solo cuando la
    herramienta declaró explícitamente un resultado completo.
    truncated: True si es parcial, False si es completo, None si no puede
    acreditarse. Metadatos contradictorios anulan el total y la completitud.
    """
    if not isinstance(data, dict) or data.get("status") == "not_answerable":
        return None
    if tool not in _SIZE_SOURCES:
        return None
    entries_key, total_key, measures, unit = _SIZE_SOURCES[tool]
    entries = data.get(entries_key)
    if not isinstance(entries, list):
        return None
    returned = len(entries)
    raw_total = data.get(total_key)
    total = _count(raw_total)
    declared = data.get("truncated")
    consistent = (
        (raw_total is None or total is not None)
        # Por identidad: 0, 1, 0.0 o 1.0 no son declaraciones booleanas.
        and (declared is None or declared is True or declared is False)
        and (total is None or total >= returned)
        # Completo declarado con más coincidencias, o parcial sin ninguna faltante.
        and not (declared is False and total is not None and total > returned)
        and not (declared is True and total is not None and total == returned)
    )
    # La completitud solo procede de la declaración del productor; un resultado
    # vacío sin metadatos no se considera completo.
    if not consistent:
        total, truncated = None, None
    elif total is not None:
        truncated = total > returned
    else:
        truncated = declared
        if declared is False:
            total = returned
    return {
        "measures": measures,
        "unit": unit,
        "returned_count": returned,
        "total_count": total,
        "total_known": total is not None,
        "truncated": truncated,
        "metadata_consistent": consistent,
    }


def result_limit_notes(step_results):
    """Avisos deterministas sobre lo recuperado por la herramienta.

    Describen el resultado de la herramienta, no cuántos elementos enumera
    la respuesta redactada.
    """
    sources = {"monday_search": "Monday", "sql_query": "PostgreSQL"}
    notes = []
    for step in step_results.values():
        if step.get("status") != "success":
            continue
        tool = step.get("tool")
        size = result_size(tool, step.get("result"))
        if not size or size["truncated"] is False:
            continue
        domain = step.get("domain")
        label = sources[tool] + (f" · {_text(domain)}" if domain else "")
        returned, unit = size["returned_count"], size["unit"]
        if not size["metadata_consistent"]:
            detail = (
                f"la herramienta recuperó {returned} {unit}, pero sus datos de "
                "tamaño son incoherentes: no se puede confirmar el total ni "
                "que el resultado esté completo."
            )
        elif size["truncated"] is None:
            detail = (
                f"la herramienta recuperó {returned} {unit}; no se pudo "
                "confirmar que el resultado esté completo."
            )
        elif size["total_known"]:
            detail = (
                f"la herramienta recuperó {returned} de "
                f"{size['total_count']} {unit}."
            )
        else:
            detail = (
                f"la herramienta recuperó solo las primeras {returned} "
                f"{unit}; el total no se calculó."
            )
        notes.append(f"**{label}:** {detail}")
    return notes


RELATIVE_PERIOD_LABELS = {"before_current_day": "antes de hoy", "current_day": "hoy", "previous_day": "ayer",
                          "current_week": "esta semana", "last_seven_days": "últimos siete días"}


def _relative_bound_text(label, condition, reference):
    """Intervalo realmente aplicado, leído en la transacción de la consulta; nunca un límite sin comprobar."""
    reference = reference or {}
    name = RELATIVE_PERIOD_LABELS[condition["value_source"]]
    bound = next((item for item in reference.get("relative_bounds") or []
                  if item.get("column") == condition.get("column") and item.get("period") == condition["value_source"]), None)
    if bound is None or not reference.get("day_verified"):
        return f"{label}, {name} (límites no comprobados)"
    end = f"{bound['to']} 00:00 UTC (excluido)"
    if bound.get("from") is None:
        return f"{label}, {name}: anterior a {end}"
    return f"{label}, {name}: desde {bound['from']} 00:00 UTC (incluido) hasta {end}"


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
                    if condition.get("value_source") in RELATIVE_PERIOD_LABELS:
                        parts.append(_relative_bound_text(label, condition, data.get("temporal_reference")))
                    elif operator == "eq":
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


# Frases fijas solo para causas verificadas por el backend. Las causas que
# proceden del juicio del modelo (unresolved_operation, model_judgment) o que
# ya se informan en otro bloque (failed_step) no reciben frase.
VERIFIED_CAUSE_NOTES = {
    "retrieval_limit": (
        "La operación solicitada necesita el resultado completo de la consulta "
        "y la recuperación fue parcial."
    ),
    "completeness_unconfirmed": (
        "La operación solicitada necesita el resultado completo de la consulta "
        "y no se pudo confirmar que la recuperación fuera completa."
    ),
    "unlinked_result": (
        "Una consulta ejecutada no quedó vinculada a ninguna parte de la respuesta."
    ),
    "unanswerable_part": (
        "Una parte de la solicitud no puede responderse con los datos autorizados."
    ),
}


def sufficiency_notes(causes):
    """Frases fijas para las causas verificadas; ninguna para las demás."""
    return [VERIFIED_CAUSE_NOTES[cause] for cause in causes if cause in VERIFIED_CAUSE_NOTES]


def temporal_notes(step_results):
    """Referencia temporal de las consultas que usaron el instante actual, redactada solo por el backend."""
    notes = []
    for step in step_results.values():
        data = step.get("result") if step.get("status") == "success" else None
        reference = data.get("temporal_reference") if isinstance(data, dict) else None
        if not reference:
            continue
        instant = reference["instant_utc"][:19].replace("T", " ")
        notes.append(f"**Referencia temporal:** {instant} UTC, instante de esta consulta. Las funciones de fecha y hora actuales se evaluaron con la sesión en UTC.")
        if reference.get("day_basis") == "utc_transaction_day":
            notes.append(f"**Día actual usado en la consulta:** {reference['transaction_day_utc']} (día UTC de esta transacción)."
                         if reference.get("day_verified") else
                         "**Día actual no comprobado:** no coincide con el día UTC de la transacción.")
        elif reference.get("day_basis") == "other_zone":
            notes.append("**Día actual:** calculado en la zona indicada abajo, no en UTC.")
        if reference["zones_applied_by_sql"]:
            notes.append("**Zona aplicada en la consulta:** " + ", ".join(reference["zones_applied_by_sql"]) + ".")
        if reference["columns_without_documented_zone"]:
            notes.append("**Sin zona documentada:** " + ", ".join(reference["columns_without_documented_zone"])
                         + ". PostgreSQL las compara con el instante actual convirtiendo el valor almacenado con la zona de la sesión (UTC). Si el dato corresponde a otra zona, el resultado puede desplazarse.")
        if not reference["schema_available"]:
            notes.append("**Zona de las columnas no comprobada** en esta consulta.")
    return list(dict.fromkeys(notes))


def _backend_blocks(step_results, sufficiency):
    """Bloques del backend: hechos de recuperación, suficiencia y criterios."""
    def block(title, lines):
        return f"**{title}**\n\n" + "\n".join("- " + text for text in lines) if lines else None
    return (
        # Independiente de la redacción del modelo: un listado parcial o
        # no confirmado nunca se presenta como completo.
        block("Resultados limitados o no confirmados", result_limit_notes(step_results)),
        block("Respuesta incompleta", list(sufficiency)),
        block("Criterios aplicados", scope_descriptions(step_results) + temporal_notes(step_results)),
    )


def append_scope(answer, step_results, sufficiency=()):
    """Compone la respuesta: hechos de recuperación, cuerpo, suficiencia y criterios.

    Los hechos de recuperación los redacta el backend una sola vez, al
    principio y desde metadatos verificados; el cuerpo del modelo no los
    repite. sufficiency contiene frases de causas verificadas.
    """
    limits, incomplete, criteria = _backend_blocks(step_results, sufficiency)
    parts = [limits, answer.strip(), incomplete, criteria]
    return "\n\n".join(part for part in parts if part is not None)


PARTIAL_SYNTHESIS_OPENING = (
    "No se pudo completar la respuesta solicitada. El texto generado no superó "
    "la validación y no se muestra; a continuación se indican solo los hechos "
    "verificados de la consulta."
)


def partial_answer(step_results, causes):
    """Respuesta parcial construida solo por el backend, sin texto del modelo.

    No contiene ningún listado ni afirma que se haya entregado: solo la
    apertura fija, los hechos de recuperación, las causas verificadas y los
    criterios aplicados.
    """
    limits, incomplete, criteria = _backend_blocks(step_results, sufficiency_notes(causes))
    parts = [PARTIAL_SYNTHESIS_OPENING, limits, incomplete, criteria]
    return "\n\n".join(part for part in parts if part is not None)


def published_fact_step_ids(step_results):
    """Pasos cuyos hechos aparecen en la respuesta parcial (para sus fuentes)."""
    return {
        step_id for step_id, step in step_results.items()
        if result_limit_notes({step_id: step}) or scope_descriptions({step_id: step})
    }
