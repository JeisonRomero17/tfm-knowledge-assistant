import json
import os
from pathlib import Path

import requests
from dotenv import load_dotenv


load_dotenv()


MONDAY_API_URL = "https://api.monday.com/v2"

MONDAY_OLD_API_TOKEN = os.getenv(
    "MONDAY_OLD_API_TOKEN"
)


# ============================================================
# Cliente GraphQL
# ============================================================

def execute_query(
    query: str,
    variables: dict | None = None,
) -> dict:

    if not MONDAY_OLD_API_TOKEN:
        raise ValueError(
            "No se encontró MONDAY_OLD_API_TOKEN "
            "en el archivo .env"
        )

    response = requests.post(
        MONDAY_API_URL,
        headers={
            "Authorization": MONDAY_OLD_API_TOKEN,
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

    if "errors" in result:
        raise RuntimeError(
            f"Monday GraphQL error: "
            f"{result['errors']}"
        )

    return result["data"]


# ============================================================
# Boards
# ============================================================

def get_boards() -> list[dict]:

    query = """
    query GetBoards(
        $limit: Int!,
        $page: Int!
    ) {
        boards(
            limit: $limit,
            page: $page
        ) {
            id
            name
            state
            board_kind
        }
    }
    """

    limit = 100
    page = 1

    all_boards = []

    while True:

        data = execute_query(
            query,
            {
                "limit": limit,
                "page": page,
            },
        )

        boards = data.get(
            "boards",
            [],
        )

        all_boards.extend(
            boards
        )

        if len(boards) < limit:
            break

        page += 1

    return all_boards


# ============================================================
# Board completo
# ============================================================

def get_board(
    board_id: str,
) -> dict:

    query = """
    query GetBoard($boardIds: [ID!]!) {
        boards(ids: $boardIds) {

            id
            name
            state
            board_kind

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

                cursor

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

                        ... on DependencyValue {
                            display_value
                            linked_item_ids

                            linked_items {
                                id
                                name
                            }
                        }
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
                board_id
            ],
        },
    )

    boards = data.get(
        "boards",
        [],
    )

    if not boards:
        raise RuntimeError(
            f"No se encontró el board "
            f"{board_id}"
        )

    board = boards[0]

    items_page = board.get(
        "items_page",
        {},
    )

    all_items = list(
        items_page.get(
            "items",
            [],
        )
    )

    cursor = items_page.get(
        "cursor"
    )

    # --------------------------------------------------------
    # Paginación de items
    # --------------------------------------------------------

    next_query = """
    query GetNextItems($cursor: String!) {

        next_items_page(
            limit: 100,
            cursor: $cursor
        ) {

            cursor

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

                    ... on DependencyValue {
                        display_value
                        linked_item_ids

                        linked_items {
                            id
                            name
                        }
                    }
                }
            }
        }
    }
    """

    while cursor:

        next_data = execute_query(
            next_query,
            {
                "cursor": cursor,
            },
        )

        next_page = next_data.get(
            "next_items_page",
            {},
        )

        all_items.extend(
            next_page.get(
                "items",
                [],
            )
        )

        cursor = next_page.get(
            "cursor"
        )

    board["items_page"] = {
        "cursor": None,
        "items": all_items,
    }

    return board


# ============================================================
# Main
# ============================================================

def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "EXPORT MONDAY - CUENTA ANTIGUA"
    )

    print(
        "=" * 80
    )

    boards = get_boards()

    # --------------------------------------------------------
    # Solo exportaremos nuestros boards del TFM
    # --------------------------------------------------------

    target_boards = {
        "Proyecto Atlas",
        "Proyecto Boreal",
        "Proyecto Cobalto",
        "Proyecto Orion",
    }

    selected_boards = [
        board
        for board in boards
        if board["name"] in target_boards
    ]

    print(
        f"\nBoards encontrados en la cuenta: "
        f"{len(boards)}"
    )

    print(
        f"Boards del TFM encontrados: "
        f"{len(selected_boards)}"
    )

    export_data = []

    total_items = 0

    for board_summary in selected_boards:

        board = get_board(
            board_summary["id"]
        )

        items = (
            board.get(
                "items_page",
                {},
            ).get(
                "items",
                [],
            )
        )

        total_items += len(items)

        export_data.append(
            board
        )

        print(
            "\n"
            + "-" * 80
        )

        print(
            f"Board: {board['name']}"
        )

        print(
            f"ID: {board['id']}"
        )

        print(
            f"Grupos: "
            f"{len(board.get('groups', []))}"
        )

        print(
            f"Columnas: "
            f"{len(board.get('columns', []))}"
        )

        print(
            f"Items: "
            f"{len(items)}"
        )

        for item in items:

            group = (
                item.get("group")
                or {}
            )

            print(
                f"  - {item['name']} "
                f"[{group.get('title')}]"
            )

    # --------------------------------------------------------
    # Validaciones
    # --------------------------------------------------------

    expected_boards = 4
    expected_items = 17

    if len(selected_boards) != expected_boards:

        raise RuntimeError(
            "No se encontraron los 4 boards "
            "esperados del TFM."
        )

    if total_items != expected_items:

        raise RuntimeError(
            f"Se esperaban {expected_items} items, "
            f"pero se encontraron {total_items}."
        )

    # --------------------------------------------------------
    # Guardar respaldo
    # --------------------------------------------------------

    output_directory = (
        Path(__file__).resolve().parents[1]
        / "data"
        / "monday"
    )

    output_directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_file = (
        output_directory
        / "monday_export.json"
    )

    with output_file.open(
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            export_data,
            file,
            ensure_ascii=False,
            indent=2,
        )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "RESUMEN"
    )

    print(
        "=" * 80
    )

    print(
        f"\nBoards exportados: "
        f"{len(export_data)}"
    )

    print(
        f"Items exportados: "
        f"{total_items}"
    )

    print(
        "\nArchivo generado:"
    )

    print(
        output_file
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "La exportación fue realizada únicamente "
        "en modo lectura."
    )


if __name__ == "__main__":
    main()