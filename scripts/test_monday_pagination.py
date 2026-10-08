from backend.app.connectors.monday import (
    get_boards,
    get_board,
)


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST PAGINACIÓN MONDAY"
    )

    print(
        "=" * 80
    )

    boards = get_boards()

    print(
        f"\nBoards recuperados: "
        f"{len(boards)}"
    )

    total_items = 0

    for board_summary in boards:

        board = get_board(
            board_summary["id"]
        )

        items = (
            board
            .get(
                "items_page",
                {},
            )
            .get(
                "items",
                [],
            )
        )

        total_items += len(
            items
        )

        print(
            "\n"
            + "-" * 80
        )

        print(
            f"Board: "
            f"{board['name']}"
        )

        print(
            f"ID: "
            f"{board['id']}"
        )

        print(
            f"Items recuperados: "
            f"{len(items)}"
        )

        for item in items:

            print(
                f"  - "
                f"{item['name']}"
            )

    print(
        "\n"
        + "=" * 80
    )

    print(
        f"TOTAL ITEMS RECUPERADOS: "
        f"{total_items}"
    )

    print(
        "=" * 80
    )


if __name__ == "__main__":
    main()