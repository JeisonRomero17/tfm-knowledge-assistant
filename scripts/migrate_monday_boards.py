import json
import os
from pathlib import Path

import requests
from dotenv import load_dotenv


load_dotenv()


MONDAY_API_URL = "https://api.monday.com/v2"

MONDAY_NEW_API_TOKEN = os.getenv(
    "MONDAY_NEW_API_TOKEN"
)

# Orion ya fue migrado y validado manualmente.
ORION_NEW_BOARD_ID = "18433803487"


# ============================================================
# GraphQL
# ============================================================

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


# ============================================================
# Export
# ============================================================

def load_export() -> list[dict]:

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
        return json.load(file)


# ============================================================
# Board
# ============================================================

def create_board(
    board_name: str,
) -> dict:

    mutation = """
    mutation CreateBoard(
        $boardName: String!
    ) {
        create_board(
            board_name: $boardName
            board_kind: public
        ) {
            id
            name
        }
    }
    """

    data = execute_query(
        mutation,
        {
            "boardName": board_name,
        },
    )

    return data["create_board"]


# ============================================================
# Groups
# ============================================================

def create_group(
    board_id: str,
    title: str,
) -> dict:

    mutation = """
    mutation CreateGroup(
        $boardId: ID!
        $groupName: String!
    ) {
        create_group(
            board_id: $boardId
            group_name: $groupName
        ) {
            id
            title
        }
    }
    """

    data = execute_query(
        mutation,
        {
            "boardId": board_id,
            "groupName": title,
        },
    )

    return data["create_group"]


# ============================================================
# Columns
# ============================================================

def create_column(
    board_id: str,
    title: str,
    column_type: str,
) -> dict:

    mutation = f"""
    mutation CreateColumn(
        $boardId: ID!
        $title: String!
    ) {{
        create_column(
            board_id: $boardId
            title: $title
            column_type: {column_type}
        ) {{
            id
            title
            type
        }}
    }}
    """

    data = execute_query(
        mutation,
        {
            "boardId": board_id,
            "title": title,
        },
    )

    return data["create_column"]


def create_status_column(
    board_id: str,
    title: str,
    labels: list[dict],
) -> dict:

    label_parts = []

    for label in labels:

        part = (
            "{ "
            f'label: {json.dumps(label["label"], ensure_ascii=False)} '
            f'color: {label["color"]} '
            f'index: {label["index"]} '
        )

        if label.get("is_done"):
            part += "is_done: true "

        part += "}"

        label_parts.append(part)

    labels_graphql = "\n".join(
        label_parts
    )

    mutation = f"""
    mutation CreateStatusColumn(
        $boardId: ID!
        $title: String!
    ) {{
        create_status_column(
            board_id: $boardId
            title: $title
            defaults: {{
                labels: [
                    {labels_graphql}
                ]
            }}
        ) {{
            id
            title
            type
        }}
    }}
    """

    data = execute_query(
        mutation,
        {
            "boardId": board_id,
            "title": title,
        },
    )

    return data[
        "create_status_column"
    ]


# ============================================================
# Items
# ============================================================

def create_item(
    board_id: str,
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
            "boardId": board_id,
            "groupId": group_id,
            "itemName": item_name,
        },
    )

    return data["create_item"]


def change_column_value(
    board_id: str,
    item_id: str,
    column_id: str,
    value,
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
            "boardId": board_id,
            "itemId": item_id,
            "columnId": column_id,
            "value": json.dumps(
                value,
                ensure_ascii=False,
            ),
        },
    )


# ============================================================
# Valores del export
# ============================================================

def get_old_value(
    item: dict,
    column_title: str,
    old_columns_by_id: dict,
):

    for column_value in item.get(
        "column_values",
        [],
    ):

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
    board_id: str,
    item_id: str,
    column_id: str,
    label: str | None,
):

    if not label:
        return

    change_column_value(
        board_id,
        item_id,
        column_id,
        {
            "label": label,
        },
    )


def set_date_value(
    board_id: str,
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
        board_id,
        item_id,
        column_id,
        {
            "date": text,
        },
    )


def set_timeline_value(
    board_id: str,
    item_id: str,
    column_id: str,
    column_value: dict | None,
):

    if not column_value:
        return

    raw_value = column_value.get("value")

    if not raw_value:
        return

    parsed = json.loads(
        raw_value
    )

    from_date = parsed.get("from")
    to_date = parsed.get("to")

    if not from_date or not to_date:
        return

    change_column_value(
        board_id,
        item_id,
        column_id,
        {
            "from": from_date,
            "to": to_date,
        },
    )


def set_text_value(
    board_id: str,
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
        board_id,
        item_id,
        column_id,
        {
            "text": text,
        },
    )

# ============================================================
# Configuración status
# ============================================================

ESTADO_LABELS = [
    {
        "label": "Listo",
        "color": "done_green",
        "index": 0,
        "is_done": True,
    },
    {
        "label": "En curso",
        "color": "working_orange",
        "index": 1,
        "is_done": False,
    },
    {
        "label": "Bloqueado",
        "color": "stuck_red",
        "index": 2,
        "is_done": False,
    },
    {
        "label": "No iniciado",
        "color": "american_gray",
        "index": 3,
        "is_done": False,
    },
]


PRIORIDAD_LABELS = [
    {
        "label": "Crítica ⚠️",
        "color": "blackish",
        "index": 0,
        "is_done": False,
    },
    {
        "label": "Alta",
        "color": "dark_indigo",
        "index": 1,
        "is_done": False,
    },
    {
        "label": "Media",
        "color": "indigo",
        "index": 2,
        "is_done": False,
    },
    {
        "label": "Baja",
        "color": "bright_blue",
        "index": 3,
        "is_done": False,
    },
]


# ============================================================
# Migración de un board
# ============================================================

def migrate_board(
    old_board: dict,
):

    board_name = old_board["name"]

    print(
        "\n"
        + "=" * 80
    )

    print(
        f"MIGRANDO: {board_name}"
    )

    print(
        "=" * 80
    )

    # --------------------------------------------------------
    # Board
    # --------------------------------------------------------

    new_board = create_board(
        board_name
    )

    new_board_id = str(
        new_board["id"]
    )

    print(
        f"\nBoard creado: {new_board_id}"
    )

    # --------------------------------------------------------
    # Groups
    # --------------------------------------------------------

    group_map = {}

    print(
        "\nGRUPOS:"
    )

    for old_group in old_board[
        "groups"
    ]:

        new_group = create_group(
            new_board_id,
            old_group["title"],
        )

        group_map[
            old_group["title"]
        ] = new_group["id"]

        print(
            f"- {old_group['title']}: "
            f"{new_group['id']}"
        )

    # --------------------------------------------------------
    # Columns
    # --------------------------------------------------------

    column_map = {}

    print(
        "\nCOLUMNAS:"
    )

    estado = create_status_column(
        new_board_id,
        "Estado",
        ESTADO_LABELS,
    )

    column_map["Estado"] = estado["id"]

    print(
        f"- Estado: {estado['id']}"
    )

    vencimiento = create_column(
        new_board_id,
        "Vencimiento",
        "date",
    )

    column_map[
        "Vencimiento"
    ] = vencimiento["id"]

    print(
        f"- Vencimiento: "
        f"{vencimiento['id']}"
    )

    prioridad = create_status_column(
        new_board_id,
        "Prioridad",
        PRIORIDAD_LABELS,
    )

    column_map[
        "Prioridad"
    ] = prioridad["id"]

    print(
        f"- Prioridad: "
        f"{prioridad['id']}"
    )

    cronograma = create_column(
        new_board_id,
        "Cronograma",
        "timeline",
    )

    column_map[
        "Cronograma"
    ] = cronograma["id"]

    print(
        f"- Cronograma: "
        f"{cronograma['id']}"
    )

    dependencia = create_column(
        new_board_id,
        "Depende de",
        "dependency",
    )

    column_map[
        "Depende de"
    ] = dependencia["id"]

    print(
        f"- Depende de: "
        f"{dependencia['id']}"
    )

    descripcion = create_column(
        new_board_id,
        "Descripción",
        "long_text",
    )

    column_map[
        "Descripción"
    ] = descripcion["id"]

    print(
        f"- Descripción: "
        f"{descripcion['id']}"
    )

    # --------------------------------------------------------
    # Items - primera pasada
    # --------------------------------------------------------

    old_columns_by_id = {
        column["id"]: column
        for column in old_board[
            "columns"
        ]
    }

    item_map = {}

    print(
        "\nITEMS:"
    )

    source_items = (
        old_board.get(
            "items_page",
            {},
        ).get(
            "items",
            [],
        )
    )

    for old_item in source_items:

        group_title = (
            old_item[
                "group"
            ]["title"]
        )

        new_item = create_item(
            new_board_id,
            group_map[group_title],
            old_item["name"],
        )

        new_item_id = str(
            new_item["id"]
        )

        old_item_id = str(
            old_item["id"]
        )

        item_map[
            old_item_id
        ] = new_item_id

        # Estado

        value = get_old_value(
            old_item,
            "Estado",
            old_columns_by_id,
        )

        if value:
            set_status_value(
                new_board_id,
                new_item_id,
                column_map["Estado"],
                value.get("text"),
            )

        # Vencimiento

        value = get_old_value(
            old_item,
            "Vencimiento",
            old_columns_by_id,
        )

        set_date_value(
            new_board_id,
            new_item_id,
            column_map[
                "Vencimiento"
            ],
            value,
        )

        # Prioridad

        value = get_old_value(
            old_item,
            "Prioridad",
            old_columns_by_id,
        )

        if value:
            set_status_value(
                new_board_id,
                new_item_id,
                column_map[
                    "Prioridad"
                ],
                value.get("text"),
            )

        # Cronograma

        value = get_old_value(
            old_item,
            "Cronograma",
            old_columns_by_id,
        )

        set_timeline_value(
            new_board_id,
            new_item_id,
            column_map[
                "Cronograma"
            ],
            value,
        )

        # Descripción

        value = get_old_value(
            old_item,
            "Descripción",
            old_columns_by_id,
        )

        set_text_value(
            new_board_id,
            new_item_id,
            column_map[
                "Descripción"
            ],
            value,
        )

        print(
            f"- {old_item['name']}: "
            f"{old_item_id} -> "
            f"{new_item_id}"
        )

    return {
        "old_board_id": str(
            old_board["id"]
        ),
        "new_board_id": new_board_id,
        "board_name": board_name,
        "group_map": group_map,
        "column_map": column_map,
        "item_map": item_map,
        "old_board": old_board,
    }


# ============================================================
# Dependencias - segunda pasada
# ============================================================

def restore_dependencies(
    migration: dict,
):

    old_board = migration[
        "old_board"
    ]

    new_board_id = migration[
        "new_board_id"
    ]

    item_map = migration[
        "item_map"
    ]

    dependency_column_id = (
        migration[
            "column_map"
        ]["Depende de"]
    )

    old_columns_by_id = {
        column["id"]: column
        for column in old_board[
            "columns"
        ]
    }

    restored = 0

    for old_item in (
        old_board.get(
            "items_page",
            {},
        ).get(
            "items",
            [],
        )
    ):

        dependency_value = (
            get_old_value(
                old_item,
                "Depende de",
                old_columns_by_id,
            )
        )

        if not dependency_value:
            continue

        old_linked_ids = (
            dependency_value.get(
                "linked_item_ids"
            )
            or []
        )

        if not old_linked_ids:
            continue

        new_linked_ids = []

        for old_linked_id in (
            old_linked_ids
        ):

            old_linked_id = str(
                old_linked_id
            )

            if (
                old_linked_id
                not in item_map
            ):
                raise RuntimeError(
                    "No existe mapeo para "
                    f"dependencia "
                    f"{old_linked_id}."
                )

            new_linked_ids.append(
                int(
                    item_map[
                        old_linked_id
                    ]
                )
            )

        new_item_id = item_map[
            str(old_item["id"])
        ]

        change_column_value(
            new_board_id,
            new_item_id,
            dependency_column_id,
            {
                "item_ids":
                    new_linked_ids
            },
        )

        restored += len(
            new_linked_ids
        )

        print(
            f"- {old_item['name']}: "
            f"{len(new_linked_ids)} "
            "dependencia(s)"
        )

    return restored


# ============================================================
# Main
# ============================================================

def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "MIGRACIÓN MONDAY - CUENTA DEVELOPER"
    )

    print(
        "=" * 80
    )

    boards = load_export()

    boards_to_migrate = [
        board
        for board in boards
        if board["name"]
        != "Proyecto Orion"
    ]

    print(
        "\nOrion ya migrado:"
    )

    print(
        ORION_NEW_BOARD_ID
    )

    print(
        "\nBoards pendientes:"
    )

    for board in boards_to_migrate:
        print(
            f"- {board['name']}"
        )

    migrations = []

    # ========================================================
    # PASADA 1
    # ========================================================

    print(
        "\n"
        + "#" * 80
    )

    print(
        "PASADA 1 - BOARDS, GRUPOS, "
        "COLUMNAS E ITEMS"
    )

    print(
        "#" * 80
    )

    for board in boards_to_migrate:

        migration = migrate_board(
            board
        )

        migrations.append(
            migration
        )

    # ========================================================
    # PASADA 2
    # ========================================================

    print(
        "\n"
        + "#" * 80
    )

    print(
        "PASADA 2 - DEPENDENCIAS"
    )

    print(
        "#" * 80
    )

    total_dependencies = 0

    for migration in migrations:

        print(
            "\n"
            + migration[
                "board_name"
            ]
        )

        restored = (
            restore_dependencies(
                migration
            )
        )

        total_dependencies += (
            restored
        )

    # ========================================================
    # Resultado
    # ========================================================

    print(
        "\n"
        + "=" * 80
    )

    print(
        "MIGRACIÓN FINALIZADA"
    )

    print(
        "=" * 80
    )

    print(
        f"\nBoards nuevos: "
        f"{len(migrations)}"
    )

    total_items = sum(
        len(
            migration[
                "item_map"
            ]
        )
        for migration
        in migrations
    )

    print(
        f"Items nuevos: "
        f"{total_items}"
    )

    print(
        "Dependencias restauradas: "
        f"{total_dependencies}"
    )

    print(
        "\nMAPEO DE BOARDS:"
    )

    print(
        f"Proyecto Orion -> "
        f"{ORION_NEW_BOARD_ID}"
    )

    for migration in migrations:

        print(
            f"{migration['board_name']} "
            f"-> "
            f"{migration['new_board_id']}"
        )

    print(
        "\nRESULTADO: OK"
    )


if __name__ == "__main__":
    main()