import json
import os

import requests
from dotenv import load_dotenv


load_dotenv()


MONDAY_API_URL = "https://api.monday.com/v2"
MONDAY_NEW_API_TOKEN = os.getenv("MONDAY_NEW_API_TOKEN")

ORION_BOARD_ID = "18433803487"

# Columnas incorrectas creadas originalmente con create_column
OLD_COLUMNS = {
    "Estado": "color_mm7r8fx3",
    "Prioridad": "color_mm7rwpym",
}

# Columnas temporales que acabamos de probar
TEST_COLUMNS = {
    "Estado TEST": "color_mm7ra9cb",
    "Prioridad TEST": "color_mm7r9w13",
}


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


def delete_column(
    column_id: str,
):

    mutation = """
    mutation DeleteColumn(
        $boardId: ID!
        $columnId: String!
    ) {
        delete_column(
            board_id: $boardId
            column_id: $columnId
        ) {
            id
        }
    }
    """

    data = execute_query(
        mutation,
        {
            "boardId": ORION_BOARD_ID,
            "columnId": column_id,
        },
    )

    return data["delete_column"]


def create_status_column(
    title: str,
    labels: list[dict],
):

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
            settings
        }}
    }}
    """

    data = execute_query(
        mutation,
        {
            "boardId": ORION_BOARD_ID,
            "title": title,
        },
    )

    return data[
        "create_status_column"
    ]


def get_board_columns():

    query = """
    query GetColumns(
        $boardIds: [ID!]
    ) {
        boards(ids: $boardIds) {
            id
            name
            columns {
                id
                title
                type
                settings
            }
        }
    }
    """

    data = execute_query(
        query,
        {
            "boardIds": [
                ORION_BOARD_ID
            ],
        },
    )

    if not data["boards"]:
        raise RuntimeError(
            "Proyecto Orion no fue encontrado."
        )

    return data["boards"][0]


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "FINALIZAR COLUMNAS STATUS - ORION"
    )

    print(
        "=" * 80
    )

    # ========================================================
    # 1. Eliminar columnas incorrectas
    # ========================================================

    print(
        "\nELIMINANDO COLUMNAS INCORRECTAS"
    )

    for title, column_id in OLD_COLUMNS.items():

        result = delete_column(
            column_id
        )

        print(
            f"{title}: OK "
            f"({result['id']})"
        )

    # ========================================================
    # 2. Eliminar columnas temporales
    # ========================================================

    print(
        "\nELIMINANDO COLUMNAS TEST"
    )

    for title, column_id in TEST_COLUMNS.items():

        result = delete_column(
            column_id
        )

        print(
            f"{title}: OK "
            f"({result['id']})"
        )

    # ========================================================
    # 3. Configuración definitiva
    # ========================================================

    estado_labels = [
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

    prioridad_labels = [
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

    # ========================================================
    # 4. Crear columnas definitivas
    # ========================================================

    print(
        "\nCREANDO COLUMNAS DEFINITIVAS"
    )

    estado = create_status_column(
        "Estado",
        estado_labels,
    )

    print(
        f"Estado: OK ({estado['id']})"
    )

    prioridad = create_status_column(
        "Prioridad",
        prioridad_labels,
    )

    print(
        f"Prioridad: OK ({prioridad['id']})"
    )

    # ========================================================
    # 5. Validación final
    # ========================================================

    board = get_board_columns()

    columns_by_title = {
        column["title"]: column
        for column in board["columns"]
    }

    print(
        "\n"
        + "=" * 80
    )

    print(
        "VALIDACIÓN FINAL"
    )

    print(
        "=" * 80
    )

    for title in [
        "Estado",
        "Prioridad",
    ]:

        if title not in columns_by_title:
            raise AssertionError(
                f"No se encontró {title}."
            )

        column = columns_by_title[
            title
        ]

        print(
            f"\n{title}"
        )

        print(
            f"ID: {column['id']}"
        )

        print(
            f"Tipo: {column['type']}"
        )

        labels = (
            column.get("settings", {})
            .get("labels", [])
        )

        for label in sorted(
            labels,
            key=lambda value:
                value["index"],
        ):
            print(
                f"  [{label['index']}] "
                f"{label['label']} "
                f"| id={label['id']} "
                f"| color={label['hex']} "
                f"| done={label['is_done']}"
            )

    # Comprobar que no quedaron las columnas TEST.

    for title in [
        "Estado TEST",
        "Prioridad TEST",
    ]:
        if title in columns_by_title:
            raise AssertionError(
                f"La columna temporal "
                f"{title} todavía existe."
            )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "RESULTADO: OK"
    )

    print(
        "=" * 80
    )

    print(
        "\nOrion tiene las columnas Estado "
        "y Prioridad definitivas."
    )

    print(
        "\nIDs DEFINITIVOS:"
    )

    print(
        f"Estado: {estado['id']}"
    )

    print(
        f"Prioridad: {prioridad['id']}"
    )


if __name__ == "__main__":
    main()