from unittest.mock import patch

from backend.app.connectors.monday import (
    get_board,
)


BOARD_ID = "test_board_123"


def create_item(
    item_id: int,
) -> dict:
    """
    Genera un item ficticio con la estructura mínima
    esperada por el connector.
    """

    return {
        "id": str(item_id),
        "name": f"Tarea {item_id}",
        "group": {
            "id": "group_1",
            "title": "Pendientes",
        },
        "column_values": [],
    }


def mock_execute_monday_query(
    query: str,
    variables: dict | None = None,
) -> dict:
    """
    Simula la paginación de Monday:

    Página 1 -> 100 items
    Página 2 -> 100 items
    Página 3 -> 35 items

    Total -> 235 items
    """

    # ========================================================
    # Primera página
    # ========================================================

    if "GetBoard" in query:

        return {
            "boards": [
                {
                    "id": BOARD_ID,
                    "name": "Proyecto Prueba",
                    "groups": [],
                    "columns": [],
                    "items_page": {
                        "cursor": "cursor_2",
                        "items": [
                            create_item(i)
                            for i in range(
                                1,
                                101,
                            )
                        ],
                    },
                }
            ]
        }

    # ========================================================
    # Páginas siguientes
    # ========================================================

    if "GetNextItems" in query:

        cursor = variables[
            "cursor"
        ]

        if cursor == "cursor_2":

            return {
                "next_items_page": {
                    "cursor": "cursor_3",
                    "items": [
                        create_item(i)
                        for i in range(
                            101,
                            201,
                        )
                    ],
                }
            }

        if cursor == "cursor_3":

            return {
                "next_items_page": {
                    "cursor": None,
                    "items": [
                        create_item(i)
                        for i in range(
                            201,
                            236,
                        )
                    ],
                }
            }

    raise AssertionError(
        "Se recibió una llamada inesperada "
        "a execute_monday_query."
    )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST PAGINACIÓN MONDAY - MOCK"
    )

    print(
        "=" * 80
    )

    with patch(
        (
            "backend.app.connectors."
            "monday.execute_monday_query"
        ),
        side_effect=mock_execute_monday_query,
    ):

        board = get_board(
            BOARD_ID
        )

    items = (
        board[
            "items_page"
        ][
            "items"
        ]
    )

    print(
        f"\nItems recuperados: "
        f"{len(items)}"
    )

    print(
        f"Primer item: "
        f"{items[0]['name']}"
    )

    print(
        f"Item 100: "
        f"{items[99]['name']}"
    )

    print(
        f"Item 101: "
        f"{items[100]['name']}"
    )

    print(
        f"Item 200: "
        f"{items[199]['name']}"
    )

    print(
        f"Último item: "
        f"{items[-1]['name']}"
    )

    # ========================================================
    # Validaciones automáticas
    # ========================================================

    assert len(items) == 235

    assert (
        items[0]["name"]
        == "Tarea 1"
    )

    assert (
        items[99]["name"]
        == "Tarea 100"
    )

    assert (
        items[100]["name"]
        == "Tarea 101"
    )

    assert (
        items[199]["name"]
        == "Tarea 200"
    )

    assert (
        items[-1]["name"]
        == "Tarea 235"
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "La paginación recuperó correctamente "
        "100 + 100 + 35 = 235 items."
    )


if __name__ == "__main__":
    main()