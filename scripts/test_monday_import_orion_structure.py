import json
import os

import requests
from dotenv import load_dotenv


load_dotenv()


MONDAY_API_URL = "https://api.monday.com/v2"
MONDAY_NEW_API_TOKEN = os.getenv("MONDAY_NEW_API_TOKEN")

ORION_BOARD_ID = "18433803487"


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


def create_column(
    board_id: str,
    title: str,
    column_type: str,
) -> dict:

    # El tipo de columna forma parte del enum GraphQL,
    # por eso se inserta en la mutation y NO como String.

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


def get_board_structure(
    board_id: str,
) -> dict:

    query = """
    query GetBoard(
        $boardIds: [ID!]
    ) {
        boards(
            ids: $boardIds
        ) {
            id
            name

            groups {
                id
                title
            }

            columns {
                id
                title
                type
            }

            items_page(
                limit: 100
            ) {
                items {
                    id
                    name

                    group {
                        id
                        title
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

    boards = data["boards"]

    if not boards:
        raise RuntimeError(
            f"No se encontró el board {board_id}."
        )

    return boards[0]


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST ESTRUCTURA MONDAY - ORION"
    )

    print(
        "=" * 80
    )

    # ========================================================
    # 1. Verificar estado inicial
    # ========================================================

    initial = get_board_structure(
        ORION_BOARD_ID
    )

    print(
        "\nBOARD:"
    )

    print(
        f"{initial['name']} "
        f"({initial['id']})"
    )

    print(
        "\nESTRUCTURA INICIAL:"
    )

    print(
        f"Grupos: "
        f"{len(initial['groups'])}"
    )

    print(
        f"Columnas: "
        f"{len(initial['columns'])}"
    )

    print(
        f"Items: "
        f"{len(initial['items_page']['items'])}"
    )

    # Evitamos ejecutar accidentalmente
    # este script dos veces.

    existing_group_titles = {
        group["title"]
        for group in initial["groups"]
    }

    existing_column_titles = {
        column["title"]
        for column in initial["columns"]
    }

    expected_groups = {
        "Pendientes",
        "Completado",
    }

    expected_columns = {
        "Estado",
        "Vencimiento",
        "Prioridad",
        "Cronograma",
        "Depende de",
        "Descripción",
    }

    if (
        existing_group_titles
        & expected_groups
    ):
        raise RuntimeError(
            "Orion ya contiene alguno de los "
            "grupos de migración. "
            "No se ejecutará nuevamente."
        )

    if (
        existing_column_titles
        & expected_columns
    ):
        raise RuntimeError(
            "Orion ya contiene alguna de las "
            "columnas de migración. "
            "No se ejecutará nuevamente."
        )

    # ========================================================
    # 2. Crear grupos
    # ========================================================

    print(
        "\n"
        + "-" * 80
    )

    print(
        "CREANDO GRUPOS"
    )

    print(
        "-" * 80
    )

    group_map = {}

    for title in [
        "Pendientes",
        "Completado",
    ]:

        group = create_group(
            ORION_BOARD_ID,
            title,
        )

        group_map[title] = group["id"]

        print(
            f"{title}: {group['id']}"
        )

    # ========================================================
    # 3. Crear columnas
    # ========================================================

    print(
        "\n"
        + "-" * 80
    )

    print(
        "CREANDO COLUMNAS"
    )

    print(
        "-" * 80
    )

    columns_to_create = [
        (
            "Estado",
            "status",
        ),
        (
            "Vencimiento",
            "date",
        ),
        (
            "Prioridad",
            "status",
        ),
        (
            "Cronograma",
            "timeline",
        ),
        (
            "Depende de",
            "dependency",
        ),
        (
            "Descripción",
            "long_text",
        ),
    ]

    column_map = {}

    for (
        title,
        column_type,
    ) in columns_to_create:

        column = create_column(
            ORION_BOARD_ID,
            title,
            column_type,
        )

        column_map[title] = column["id"]

        print(
            f"{title}: "
            f"{column['id']} "
            f"[{column['type']}]"
        )

    # ========================================================
    # 4. Leer nuevamente desde Monday
    # ========================================================

    final = get_board_structure(
        ORION_BOARD_ID
    )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "ESTRUCTURA RECUPERADA DESDE MONDAY"
    )

    print(
        "=" * 80
    )

    print(
        "\nGRUPOS:"
    )

    for group in final["groups"]:

        print(
            f"- {group['title']} "
            f"({group['id']})"
        )

    print(
        "\nCOLUMNAS:"
    )

    for column in final["columns"]:

        print(
            f"- {column['title']} "
            f"[{column['type']}] "
            f"({column['id']})"
        )

    print(
        "\nITEMS:"
    )

    for item in (
        final["items_page"]["items"]
    ):

        print(
            f"- {item['name']} "
            f"[{item['group']['title']}]"
        )

    # ========================================================
    # 5. Validación
    # ========================================================

    final_group_titles = {
        group["title"]
        for group in final["groups"]
    }

    final_columns = {
        column["title"]:
            column["type"]
        for column in final["columns"]
    }

    assert (
        expected_groups
        <= final_group_titles
    )

    assert (
        final_columns["Estado"]
        == "status"
    )

    assert (
        final_columns["Vencimiento"]
        == "date"
    )

    assert (
        final_columns["Prioridad"]
        == "status"
    )

    assert (
        final_columns["Cronograma"]
        == "timeline"
    )

    assert (
        final_columns["Depende de"]
        == "dependency"
    )

    assert (
        final_columns["Descripción"]
        == "long_text"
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
        "\nLa estructura personalizada "
        "de Orion fue creada."
    )

    print(
        "Todavía NO se migraron "
        "los items."
    )


if __name__ == "__main__":
    main()