import json
import os
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


MONDAY_NEW_API_TOKEN = os.getenv(
    "MONDAY_NEW_API_TOKEN"
)


def load_export():

    input_file = (
        Path(__file__).resolve().parents[1]
        / "data"
        / "monday"
        / "monday_export.json"
    )

    if not input_file.exists():
        raise FileNotFoundError(
            f"No se encontró el archivo: "
            f"{input_file}"
        )

    with input_file.open(
        "r",
        encoding="utf-8",
    ) as file:
        return json.load(file)


def count_dependencies(
    boards,
):

    total = 0

    for board in boards:

        items_page = (
            board.get("items_page")
            or {}
        )

        items = (
            items_page.get("items")
            or []
        )

        for item in items:

            for column in item.get(
                "column_values",
                [],
            ):

                if (
                    column.get("type")
                    != "dependency"
                ):
                    continue

                linked_item_ids = (
                    column.get(
                        "linked_item_ids"
                    )
                    or []
                )

                total += len(
                    linked_item_ids
                )

    return total


def validate_export(
    boards,
):

    if not isinstance(
        boards,
        list,
    ):
        raise ValueError(
            "El export de Monday "
            "debe contener una lista."
        )

    board_ids = set()
    item_ids = set()

    for board in boards:

        board_id = str(
            board["id"]
        )

        if board_id in board_ids:
            raise ValueError(
                f"Board duplicado: "
                f"{board_id}"
            )

        board_ids.add(
            board_id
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

        for item in items:

            item_id = str(
                item["id"]
            )

            if item_id in item_ids:
                raise ValueError(
                    f"Item duplicado: "
                    f"{item_id}"
                )

            item_ids.add(
                item_id
            )

    # Validar que las dependencias
    # apunten a items exportados.

    missing_dependencies = []

    for board in boards:

        items = (
            board.get(
                "items_page",
                {},
            ).get(
                "items",
                [],
            )
        )

        for item in items:

            for column in item.get(
                "column_values",
                [],
            ):

                if (
                    column.get("type")
                    != "dependency"
                ):
                    continue

                for linked_item_id in (
                    column.get(
                        "linked_item_ids"
                    )
                    or []
                ):

                    linked_item_id = str(
                        linked_item_id
                    )

                    if (
                        linked_item_id
                        not in item_ids
                    ):
                        missing_dependencies.append({
                            "item_id": str(
                                item["id"]
                            ),
                            "item_name": item[
                                "name"
                            ],
                            "missing_item_id":
                                linked_item_id,
                        })

    if missing_dependencies:

        raise ValueError(
            "Existen dependencias hacia "
            "items que no están incluidos "
            "en el export:\n"
            + json.dumps(
                missing_dependencies,
                indent=2,
                ensure_ascii=False,
            )
        )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "IMPORT MONDAY - DRY RUN"
    )

    print(
        "=" * 80
    )

    if not MONDAY_NEW_API_TOKEN:
        raise RuntimeError(
            "MONDAY_NEW_API_TOKEN "
            "no está configurado."
        )

    boards = load_export()

    validate_export(
        boards
    )

    total_groups = 0
    total_columns = 0
    total_items = 0

    for board in boards:

        groups = (
            board.get("groups")
            or []
        )

        columns = (
            board.get("columns")
            or []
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

        total_groups += len(
            groups
        )

        # "name" es la columna base
        # creada automáticamente por Monday.
        custom_columns = [
            column
            for column in columns
            if column.get("type")
            != "name"
        ]

        total_columns += len(
            custom_columns
        )

        total_items += len(
            items
        )

    total_dependencies = (
        count_dependencies(
            boards
        )
    )

    print(
        f"\nBoards a crear: "
        f"{len(boards)}"
    )

    print(
        f"Grupos a crear: "
        f"{total_groups}"
    )

    print(
        "Columnas personalizadas "
        f"a crear: {total_columns}"
    )

    print(
        f"Items a crear: "
        f"{total_items}"
    )

    print(
        f"Dependencias a restaurar: "
        f"{total_dependencies}"
    )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "DETALLE"
    )

    print(
        "=" * 80
    )

    for board in boards:

        groups = (
            board.get("groups")
            or []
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

        custom_columns = [
            column
            for column in (
                board.get("columns")
                or []
            )
            if column.get("type")
            != "name"
        ]

        print(
            "\n"
            + "-" * 80
        )

        print(
            f"Board: "
            f"{board['name']}"
        )

        print(
            f"ID antiguo: "
            f"{board['id']}"
        )

        print(
            f"Grupos: "
            f"{len(groups)}"
        )

        print(
            "Columnas personalizadas: "
            f"{len(custom_columns)}"
        )

        print(
            f"Items: "
            f"{len(items)}"
        )

        for item in items:

            print(
                f"  - {item['name']} "
                f"[{item['group']['title']}]"
            )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "RESULTADO: OK"
    )

    print(
        "El export pasó las validaciones "
        "y puede utilizarse para la migración."
    )

    print(
        "\nIMPORTANTE:"
    )

    print(
        "Este script es únicamente un "
        "DRY RUN."
    )

    print(
        "No se realizó ninguna escritura "
        "en Monday."
    )


if __name__ == "__main__":
    main()