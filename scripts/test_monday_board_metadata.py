from backend.app.connectors.monday import (
    get_boards,
)


def main():

    boards = get_boards()

    print("=" * 80)
    print("MONDAY BOARD METADATA")
    print("=" * 80)

    for board in boards:

        print()
        print("ID:", board.get("id"))
        print("NAME:", board.get("name"))
        print(
            "DESCRIPTION:",
            repr(
                board.get("description")
            ),
        )
        print(
            "STATE:",
            board.get("state"),
        )
        print(
            "KIND:",
            board.get("board_kind"),
        )


if __name__ == "__main__":
    main()