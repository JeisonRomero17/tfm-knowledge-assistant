from pprint import pprint

from backend.app.connectors.monday import (
    get_boards,
    get_board,
)
from backend.app.services.monday_normalizer import (
    normalize_board,
)


def main():

    boards = get_boards()

    total_items = 0

    for board_summary in boards:

        board = get_board(
            board_summary["id"]
        )

        items = normalize_board(board)

        print("\n" + "=" * 70)
        print(board["name"])
        print("=" * 70)

        for item in items:
            pprint(
                item,
                sort_dicts=False,
            )

        total_items += len(items)

    print("\n" + "=" * 70)
    print(
        f"TOTAL DE TAREAS NORMALIZADAS: "
        f"{total_items}"
    )
    print("=" * 70)


if __name__ == "__main__":
    main()