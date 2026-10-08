from backend.app.connectors.monday import (
    get_boards,
    get_board,
)


def main():

    boards = get_boards()

    print("\n-----------------------------")
    print("BOARDS DISPONIBLES")
    print("-----------------------------")

    for board in boards:
        print(
            f"{board['id']} "
            f"| {board['name']} "
            f"| {board['state']}"
        )

    project_boards = [
        board
        for board in boards
        if board["name"].lower().startswith(
            "proyecto "
        )
    ]

    print("\n-----------------------------")
    print("BOARDS DE PROYECTOS")
    print("-----------------------------")

    for board in project_boards:
        print(
            f"\n{board['name']} "
            f"({board['id']})"
        )

        detail = get_board(
            board["id"]
        )

        print("\nColumnas:")

        for column in detail["columns"]:
            print(
                f"  - {column['title']} "
                f"| id={column['id']} "
                f"| type={column['type']}"
            )

        print("\nGrupos:")

        for group in detail["groups"]:
            print(
                f"  - {group['title']} "
                f"| id={group['id']}"
            )

        print("\nTareas:")

        for item in detail["items_page"]["items"]:

            print(
                f"\n  Tarea: {item['name']}"
            )

            group = item.get("group")

            print(
                f"  Grupo: "
                f"{group['title'] if group else None}"
            )

            print("  Valores:")

            for column in item["column_values"]:

                print(
                    f"    - id={column['id']} "
                    f"| type={column['type']} "
                    f"| text={repr(column.get('text'))} "
                    f"| value={repr(column.get('value'))}"
                )

                if column["type"] == "dependency":

                    print(
                        f"      display_value="
                        f"{repr(column.get('display_value'))}"
                    )

                    print(
                        f"      linked_item_ids="
                        f"{column.get('linked_item_ids')}"
                    )

                    print(
                        f"      linked_items="
                        f"{column.get('linked_items')}"
        )


if __name__ == "__main__":
    main()