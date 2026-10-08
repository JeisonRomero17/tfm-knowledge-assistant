from unittest.mock import patch

from backend.app.services.monday_service import (
    MondayService,
)


def main():

    fake_board = {
        "id": "board-test",
        "name": "Transformación Digital 2027",
        "description": "project-domain: delta",
        "items_page": {
            "cursor": None,
            "items": [],
        },
    }

    with (
        patch(
            "backend.app.services.monday_service.get_boards"
        ) as mock_get_boards,
        patch(
            "backend.app.services.monday_service.get_board",
            return_value=fake_board,
        ) as mock_get_board,
        patch(
            "backend.app.services.monday_service.normalize_board",
            return_value=[],
        ) as mock_normalize,
    ):

        service = MondayService()

        items = service.get_all_items(
            project="delta",
            board_id="board-test",
        )

        assert items == []

        mock_get_boards.assert_not_called()
        mock_get_board.assert_called_once_with(
            "board-test"
        )

        assert mock_normalize.call_count == 1

        assert (
            mock_normalize.call_args.args[0]["domain"]
            == "delta"
        )

    print("PASS: Se reutiliza el board_id del catálogo.")
    print("PASS: No se vuelve a llamar a get_boards().")
    print("PASS")


if __name__ == "__main__":
    main()