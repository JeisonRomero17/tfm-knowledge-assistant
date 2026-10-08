from unittest.mock import patch

from backend.app.connectors.monday import (
    get_boards,
)


def create_board(
    board_id: int,
) -> dict:

    return {
        "id": str(board_id),
        "name": f"Proyecto {board_id}",
        "state": "active",
        "board_kind": "public",
    }


def mock_execute_monday_query(
    query: str,
    variables: dict | None = None,
) -> dict:

    page = variables["page"]
    limit = variables["limit"]

    assert limit == 100

    # ========================================================
    # Página 1
    # ========================================================

    if page == 1:

        return {
            "boards": [
                create_board(i)
                for i in range(
                    1,
                    101,
                )
            ]
        }

    # ========================================================
    # Página 2
    # ========================================================

    if page == 2:

        return {
            "boards": [
                create_board(i)
                for i in range(
                    101,
                    201,
                )
            ]
        }

    # ========================================================
    # Página 3
    # ========================================================

    if page == 3:

        return {
            "boards": [
                create_board(i)
                for i in range(
                    201,
                    236,
                )
            ]
        }

    raise AssertionError(
        f"Se solicitó una página inesperada: {page}"
    )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST PAGINACIÓN BOARDS MONDAY - MOCK"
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

        boards = get_boards()

    print(
        f"\nBoards recuperados: "
        f"{len(boards)}"
    )

    print(
        f"Primer board: "
        f"{boards[0]['name']}"
    )

    print(
        f"Board 100: "
        f"{boards[99]['name']}"
    )

    print(
        f"Board 101: "
        f"{boards[100]['name']}"
    )

    print(
        f"Board 200: "
        f"{boards[199]['name']}"
    )

    print(
        f"Último board: "
        f"{boards[-1]['name']}"
    )

    # ========================================================
    # Validaciones
    # ========================================================

    assert len(boards) == 235

    assert (
        boards[0]["name"]
        == "Proyecto 1"
    )

    assert (
        boards[99]["name"]
        == "Proyecto 100"
    )

    assert (
        boards[100]["name"]
        == "Proyecto 101"
    )

    assert (
        boards[199]["name"]
        == "Proyecto 200"
    )

    assert (
        boards[-1]["name"]
        == "Proyecto 235"
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "La paginación recuperó correctamente "
        "100 + 100 + 35 = 235 boards."
    )


if __name__ == "__main__":
    main()