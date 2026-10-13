import json


def parse_json_value(value):
    """
    Convierte el campo value de Monday a un objeto Python
    cuando contiene JSON válido.
    """

    if value is None:
        return None

    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return value


def build_column_map(board: dict) -> dict:
    """
    Construye un mapa:
        column_id -> metadata de la columna
    """

    return {
        column["id"]: {
            "title": column["title"],
            "type": column["type"],
        }
        for column in board.get("columns", [])
    }


def normalize_item(
    board: dict,
    item: dict,
) -> dict:
    """
    Convierte un item de Monday a una representación
    interna independiente de los IDs de las columnas.
    """

    column_map = build_column_map(board)

    normalized = {
        "source": "monday",
        "board_id": board["id"],
        "board_name": board["name"],
        "domain": board.get("domain"),
        "item_id": item["id"],
        "url": item.get("url"),
        "task": item["name"],
        "group": (
            item["group"]["title"]
            if item.get("group")
            else None
        ),
        "status": None,
        "due_date": None,
        "priority": None,
        "timeline": None,
        "dependencies": [],
        "description": None,
    }

    for column in item.get("column_values", []):

        metadata = column_map.get(
            column["id"],
            {}
        )

        title = metadata.get(
            "title",
            ""
        ).strip().lower()

        column_type = column.get("type")

        # ----------------------------------------------------
        # Estado
        # ----------------------------------------------------

        if (
            column_type == "status"
            and title == "estado"
        ):
            normalized["status"] = column.get(
                "text"
            )

        # ----------------------------------------------------
        # Prioridad
        # ----------------------------------------------------

        elif (
            column_type == "status"
            and title == "prioridad"
        ):
            normalized["priority"] = column.get(
                "text"
            )

        # ----------------------------------------------------
        # Vencimiento
        # ----------------------------------------------------

        elif (
            column_type == "date"
            and title == "vencimiento"
        ):
            value = parse_json_value(
                column.get("value")
            )

            if isinstance(value, dict):
                normalized["due_date"] = value.get(
                    "date"
                )
            else:
                normalized["due_date"] = column.get(
                    "text"
                )

        # ----------------------------------------------------
        # Cronograma
        # ----------------------------------------------------

        elif column_type == "timeline":

            value = parse_json_value(
                column.get("value")
            )

            if isinstance(value, dict):
                normalized["timeline"] = {
                    "from": value.get("from"),
                    "to": value.get("to"),
                }

        # ----------------------------------------------------
        # Dependencias
        # ----------------------------------------------------

        elif column_type == "dependency":

            normalized["dependencies"] = [
                {
                    "item_id": dependency["id"],
                    "task": dependency["name"],
                }
                for dependency
                in column.get(
                    "linked_items",
                    []
                )
            ]

        # ----------------------------------------------------
        # Descripción
        # ----------------------------------------------------

        elif (
            column_type == "text"
            and title == "descripción"
        ):
            normalized["description"] = column.get(
                "text"
            )

    return normalized


def normalize_board(board: dict) -> list[dict]:
    """
    Normaliza todos los items de un board.
    """

    return [
        normalize_item(
            board,
            item,
        )
        for item
        in board.get(
            "items_page",
            {}
        ).get(
            "items",
            []
        )
    ]