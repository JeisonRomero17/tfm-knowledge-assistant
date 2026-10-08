import json
import os
from pathlib import Path

import requests
from dotenv import load_dotenv


load_dotenv()


MONDAY_API_URL = "https://api.monday.com/v2"
MONDAY_NEW_API_TOKEN = os.getenv("MONDAY_NEW_API_TOKEN")

ORION_BOARD_ID = "18433803487"


def execute_query(
    query: str,
    variables: dict | None = None,
) -> dict:

    if not MONDAY_NEW_API_TOKEN:
        raise RuntimeError(
            "MONDAY_NEW_API_TOKEN no está configurado."
        )

    response = requests.post(
        MONDAY_API_URL,
        headers={
            "Authorization": MONDAY_NEW_API_TOKEN,
            "Content-Type": "application/json",
        },
        json={
            "query": query,
            "variables": variables or {},
        },
        timeout=30,
    )

    response.raise_for_status()

    result = response.json()

    if result.get("errors"):
        raise RuntimeError(
            "Monday GraphQL error:\n"
            + json.dumps(
                result["errors"],
                indent=2,
                ensure_ascii=False,
            )
        )

    return result["data"]


def load_orion_export() -> dict:

    input_file = (
        Path(__file__).resolve().parents[1]
        / "data"
        / "monday"
        / "monday_export.json"
    )

    with input_file.open(
        "r",
        encoding="utf-8",
    ) as file:
        boards = json.load(file)

    for board in boards:

        if board.get("name") == "Proyecto Orion":
            return board

    raise RuntimeError(
        "Proyecto Orion no fue encontrado "
        "en monday_export.json."
    )


def get_board_structure() -> dict:

    query = """
    query GetBoard(
        $boardIds: [ID!]
    ) {
        boards(ids: $boardIds) {
            id
            name

            groups {
                id
                title
            }

            columns {
                id
                title
                type
                settings_str
            }

            items_page(limit: 100) {
                items {
                    id
                    name

                    group {
                        id
                        title
                    }

                    column_values {
                        id
                        text
                        type
                        value
                    }
                }
            }
        }
    }
    """

    data = execute_query(
        query,
        {
            "boardIds": [
                ORION_BOARD_ID
            ],
        },
    )

    if not data["boards"]:
        raise RuntimeError(
            "No se encontró Proyecto Orion."
        )

    return data["boards"][0]


def delete_item(
    item_id: str,
):

    mutation = """
    mutation DeleteItem(
        $itemId: ID!
    ) {
        delete_item(
            item_id: $itemId
        ) {
            id
        }
    }
    """

    execute_query(
        mutation,
        {
            "itemId": item_id,
        },
    )


def create_item(
    group_id: str,
    item_name: str,
) -> dict:

    mutation = """
    mutation CreateItem(
        $boardId: ID!
        $groupId: String!
        $itemName: String!
    ) {
        create_item(
            board_id: $boardId
            group_id: $groupId
            item_name: $itemName
        ) {
            id
            name
        }
    }
    """

    data = execute_query(
        mutation,
        {
            "boardId": ORION_BOARD_ID,
            "groupId": group_id,
            "itemName": item_name,
        },
    )

    return data["create_item"]


def change_column_value(
    item_id: str,
    column_id: str,
    value: dict,
):

    mutation = """
    mutation ChangeColumnValue(
        $boardId: ID!
        $itemId: ID!
        $columnId: String!
        $value: JSON!
    ) {
        change_column_value(
            board_id: $boardId
            item_id: $itemId
            column_id: $columnId
            value: $value
        ) {
            id
        }
    }
    """

    execute_query(
        mutation,
        {
            "boardId": ORION_BOARD_ID,
            "itemId": item_id,
            "columnId": column_id,
            "value": json.dumps(
                value,
                ensure_ascii=False,
            ),
        },
    )


def get_old_value(
    item: dict,
    column_title: str,
    old_columns_by_id: dict,
):

    for column_value in item["column_values"]:

        old_column = old_columns_by_id.get(
            column_value["id"]
        )

        if (
            old_column
            and old_column["title"]
            == column_title
        ):
            return column_value

    return None


def set_status_value(
    item_id: str,
    column_id: str,
    label: str | None,
):

    if not label:
        return

    change_column_value(
        item_id,
        column_id,
        {
            "label": label,
        },
    )


def set_date_value(
    item_id: str,
    column_id: str,
    column_value: dict | None,
):

    if not column_value:
        return

    text = column_value.get("text")

    if not text:
        return

    change_column_value(
        item_id,
        column_id,
        {
            "date": text,
        },
    )


def set_timeline_value(
    item_id: str,
    column_id: str,
    column_value: dict | None,
):

    if not column_value:
        return

    raw_value = column_value.get(
        "value"
    )

    if not raw_value:
        return

    parsed = json.loads(
        raw_value
    )

    from_date = parsed.get(
        "from"
    )

    to_date = parsed.get(
        "to"
    )

    if not from_date or not to_date:
        return

    change_column_value(
        item_id,
        column_id,
        {
            "from": from_date,
            "to": to_date,
        },
    )


def set_text_value(
    item_id: str,
    column_id: str,
    column_value: dict | None,
):

    if not column_value:
        return

    text = (
        column_value.get("text")
        or ""
    )

    if not text:
        return

    change_column_value(
        item_id,
        column_id,
        text,
    )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST IMPORT ITEMS MONDAY - ORION"
    )

    print(
        "=" * 80
    )

    old_board = load_orion_export()

    board = get_board_structure()

    # ========================================================
    # Mapas de estructura
    # ========================================================

    groups_by_title = {
        group["title"]: group["id"]
        for group in board["groups"]
    }

    columns_by_title = {
        column["title"]: column["id"]
        for column in board["columns"]
    }

    old_columns_by_id = {
        column["id"]: column
        for column in old_board["columns"]
    }

    required_groups = [
        "Pendientes",
        "Completado",
    ]

    required_columns = [
        "Estado",
        "Vencimiento",
        "Prioridad",
        "Cronograma",
        "Descripción",
    ]

    for title in required_groups:

        if title not in groups_by_title:
            raise RuntimeError(
                f"No existe el grupo {title}."
            )

    for title in required_columns:

        if title not in columns_by_title:
            raise RuntimeError(
                f"No existe la columna {title}."
            )

    # ========================================================
    # Limpiar únicamente Task 1 inicial
    # ========================================================

    print(
        "\nLIMPIEZA:"
    )

    deleted_default = 0

    for item in board[
        "items_page"
    ]["items"]:

        if (
            item["name"] == "Task 1"
            and item["group"]["title"]
            == "Group Title"
        ):

            delete_item(
                item["id"]
            )

            deleted_default += 1

            print(
                "Task 1 eliminado."
            )

    if deleted_default == 0:
        print(
            "No se encontró Task 1."
        )

    # ========================================================
    # Crear items
    # ========================================================

    print(
        "\n"
        + "-" * 80
    )

    print(
        "CREANDO ITEMS"
    )

    print(
        "-" * 80
    )

    created_items = {}

    source_items = old_board[
        "items_page"
    ]["items"]

    for old_item in source_items:

        group_title = (
            old_item["group"]["title"]
        )

        new_item = create_item(
            groups_by_title[
                group_title
            ],
            old_item["name"],
        )

        new_item_id = str(
            new_item["id"]
        )

        created_items[
            str(old_item["id"])
        ] = new_item_id

        # ----------------------------------------------------
        # Estado
        # ----------------------------------------------------

        old_value = get_old_value(
            old_item,
            "Estado",
            old_columns_by_id,
        )

        if old_value:
            set_status_value(
                new_item_id,
                columns_by_title[
                    "Estado"
                ],
                old_value.get("text"),
            )

        # ----------------------------------------------------
        # Vencimiento
        # ----------------------------------------------------

        old_value = get_old_value(
            old_item,
            "Vencimiento",
            old_columns_by_id,
        )

        set_date_value(
            new_item_id,
            columns_by_title[
                "Vencimiento"
            ],
            old_value,
        )

        # ----------------------------------------------------
        # Prioridad
        # ----------------------------------------------------

        old_value = get_old_value(
            old_item,
            "Prioridad",
            old_columns_by_id,
        )

        if old_value:
            set_status_value(
                new_item_id,
                columns_by_title[
                    "Prioridad"
                ],
                old_value.get("text"),
            )

        # ----------------------------------------------------
        # Cronograma
        # ----------------------------------------------------

        old_value = get_old_value(
            old_item,
            "Cronograma",
            old_columns_by_id,
        )

        set_timeline_value(
            new_item_id,
            columns_by_title[
                "Cronograma"
            ],
            old_value,
        )

        # ----------------------------------------------------
        # Descripción
        # ----------------------------------------------------

        old_value = get_old_value(
            old_item,
            "Descripción",
            old_columns_by_id,
        )

        set_text_value(
            new_item_id,
            columns_by_title[
                "Descripción"
            ],
            old_value,
        )

        print(
            f"{old_item['name']}: OK "
            f"({new_item_id})"
        )

    # ========================================================
    # Validación final
    # ========================================================

    final_board = (
        get_board_structure()
    )

    final_items = (
        final_board[
            "items_page"
        ]["items"]
    )

    final_by_name = {
        item["name"]: item
        for item in final_items
    }

    print(
        "\n"
        + "=" * 80
    )

    print(
        "VALIDACIÓN FINAL"
    )

    print(
        "=" * 80
    )

    for old_item in source_items:

        item_name = old_item[
            "name"
        ]

        if item_name not in final_by_name:
            raise AssertionError(
                f"No se encontró "
                f"{item_name} en Monday."
            )

        new_item = (
            final_by_name[
                item_name
            ]
        )

        expected_group = (
            old_item[
                "group"
            ]["title"]
        )

        actual_group = (
            new_item[
                "group"
            ]["title"]
        )

        if actual_group != expected_group:
            raise AssertionError(
                f"Grupo incorrecto para "
                f"{item_name}: "
                f"{actual_group}"
            )

        print(
            f"\n{item_name}"
        )

        print(
            f"ID nuevo: "
            f"{new_item['id']}"
        )

        print(
            f"Grupo: "
            f"{actual_group}"
        )

        values_by_id = {
            value["id"]: value
            for value in new_item[
                "column_values"
            ]
        }

        for title in [
            "Estado",
            "Vencimiento",
            "Prioridad",
            "Cronograma",
            "Descripción",
        ]:

            column_id = (
                columns_by_title[
                    title
                ]
            )

            value = (
                values_by_id.get(
                    column_id
                )
            )

            if value:
                print(
                    f"{title}: "
                    f"{value.get('text')}"
                )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "RESULTADO: OK"
    )

    print(
        "=" * 80
    )

    print(
        "\nLos items de Orion fueron "
        "migrados correctamente."
    )

    print(
        "\nMAPEO DE IDs:"
    )

    for (
        old_id,
        new_id,
    ) in created_items.items():

        print(
            f"{old_id} -> {new_id}"
        )


if __name__ == "__main__":
    main()