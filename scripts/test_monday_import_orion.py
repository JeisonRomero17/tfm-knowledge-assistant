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


# ============================================================
# GraphQL
# ============================================================

def execute_query(
    query: str,
    variables: dict | None = None,
) -> dict:

    if not MONDAY_NEW_API_TOKEN:
        raise RuntimeError(
            "MONDAY_NEW_API_TOKEN "
            "no está configurado."
        )

    response = requests.post(
        MONDAY_API_URL,
        headers={
            "Authorization":
                MONDAY_NEW_API_TOKEN,
            "Content-Type":
                "application/json",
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
# Cargar export
# ============================================================

def load_orion():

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
        boards = json.load(file)

    for board in boards:

        if (
            board.get("name")
            == "Proyecto Orion"
        ):
            return board

    raise RuntimeError(
        "Proyecto Orion no fue encontrado "
        "en monday_export.json."
    )


# ============================================================
# Crear board
# ============================================================

def create_board(
    name: str,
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
            "boardName": name,
        },
    )

    return data["create_board"]


# ============================================================
# Main
# ============================================================

def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST IMPORT MONDAY - ORION"
    )

    print(
        "=" * 80
    )

    orion = load_orion()

    print(
        "\nORIGEN:"
    )

    print(
        f"Nombre: {orion['name']}"
    )

    print(
        f"ID antiguo: {orion['id']}"
    )

    print(
        f"Grupos exportados: "
        f"{len(orion.get('groups', []))}"
    )

    print(
        f"Columnas exportadas: "
        f"{len(orion.get('columns', []))}"
    )

    items = (
        orion.get(
            "items_page",
            {},
        ).get(
            "items",
            [],
        )
    )

    print(
        f"Items exportados: "
        f"{len(items)}"
    )

    print(
        "\n"
        + "-" * 80
    )

    print(
        "CREANDO BOARD PILOTO..."
    )

    new_board = create_board(
        "Proyecto Orion"
    )

    print(
        "\nBOARD CREADO:"
    )

    print(
        f"Nombre: "
        f"{new_board['name']}"
    )

    print(
        f"ID nuevo: "
        f"{new_board['id']}"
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
        "\nSe creó únicamente el board "
        "Proyecto Orion."
    )

    print(
        "Todavía NO se crearon grupos, "
        "columnas ni items."
    )

    print(
        "\nRevisa manualmente la cuenta "
        "Developer de Monday."
    )


if __name__ == "__main__":
    main()