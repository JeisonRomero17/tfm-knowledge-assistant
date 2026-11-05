
from backend.app.services.monday_service import MondayService
from backend.app.services.monday_confirmed_filters_service import (
    build_confirmed_monday_filters,
)


def execute_confirmed_monday_query(
    confirmation: dict,
) -> dict:
    """
    Ejecuta una consulta de Monday previamente confirmada.

    Recibe la respuesta del servicio de confirmación.
    No modifica reglas empresariales ni PostgreSQL.
    """

    if confirmation.get("status") != "confirmed":
        raise ValueError(
            "La consulta todavía no está confirmada."
        )

    query_plan = confirmation.get("query_plan")
    confirmed_selection = confirmation.get(
        "confirmed_selection"
    )
    project = confirmation.get("project")

    if (
        not isinstance(query_plan, dict)
        or not isinstance(confirmed_selection, dict)
        or not isinstance(project, str)
        or not project
    ):
        raise ValueError(
            "La confirmación no contiene un plan válido."
        )

    # Combinar los filtros resueltos y confirmados.
    filters = build_confirmed_monday_filters(
        query_plan=query_plan,
        confirmed_selection=confirmed_selection,
    )

    service = MondayService()

    # Descubrir nuevamente el tablero del proyecto.
    metadata = service.get_project_metadata(project)

    # Verificar que seguimos consultando el mismo tablero
    # sobre el cual se confirmó la selección.
    confirmed_board_id = confirmation.get("board_id")

    if not isinstance(confirmed_board_id, str) or not confirmed_board_id:
        raise ValueError(
            "La confirmación no contiene el ID del tablero original."
        )

    if str(metadata["board_id"]) != confirmed_board_id:
        raise ValueError(
            "El tablero del proyecto cambió desde la confirmación."
        )

    # Validar los filtros contra la metadata actual de Monday.
    # Si una columna o etiqueta cambió desde la confirmación,
    # detenemos la ejecución para evitar resultados incorrectos.

    current_columns = {
        str(column["id"]): column
        for column in metadata["columns"]
    }

    for filter_item in filters:
        column_id = str(filter_item["column_id"])

        if column_id not in current_columns:
            raise ValueError(
                f"La columna {column_id} ya no existe en Monday."
            )

        column = current_columns[column_id]

        # Comprobar que la columna siga siendo compatible
        # al ejecutar la selección confirmada.
        if column.get("type") not in {"status", "dropdown"}:
            raise ValueError(
                "La columna ya no es de un tipo "
                "de opciones compatible."
            )

        available_label_ids = {
            str(label["id"])
            for label in column.get("labels", [])
        }

        for label_id in filter_item["label_ids"]:
            if str(label_id) not in available_label_ids:
                raise ValueError(
                    f"La etiqueta {label_id} ya no existe "
                    f"en la columna {column.get('name', column_id)}."
                )

    # Ejecutar la búsqueda con los filtros combinados.
    result = service.search_by_column_filters(
        project=project,
        board_id=metadata["board_id"],
        filters=filters,
    )

    return {
        "status": "success",
        "project": project,
        "original_question": confirmation.get(
            "original_question"
        ),
        "count": result["count"],
        "returned_count": result.get("returned_count"),
        "truncated": result.get("truncated"),
        "items": result["items"],
        "filters": filters,
        "applied_criteria": result.get("applied_criteria", []),
    }
