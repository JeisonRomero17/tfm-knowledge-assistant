import json
import os

import requests
from dotenv import load_dotenv


load_dotenv()


MONDAY_API_URL = "https://api.monday.com/v2"

MONDAY_OLD_API_TOKEN = os.getenv(
    "MONDAY_OLD_API_TOKEN"
)

OLD_ORION_BOARD_ID = "18432922095"


def execute_query(
    query: str,
    variables: dict | None = None,
):

    if not MONDAY_OLD_API_TOKEN:
        raise RuntimeError(
            "MONDAY_OLD_API_TOKEN "
            "no está configurado."
        )

    response = requests.post(
        MONDAY_API_URL,
        headers={
            "Authorization":
                MONDAY_OLD_API_TOKEN,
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


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST SETTINGS STATUS - ORION ANTIGUO"
    )

    print(
        "=" * 80
    )

    query = """
    query GetStatusSettings(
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
                OLD_ORION_BOARD_ID
            ]
        },
    )

    if not data["boards"]:
        raise RuntimeError(
            "No se encontró Orion "
            "en la cuenta antigua."
        )

    board = data["boards"][0]

    print(
        f"\nBoard: "
        f"{board['name']} "
        f"({board['id']})"
    )

    status_columns = [
        column
        for column in board["columns"]
        if column["type"] == "status"
    ]

    print(
        f"\nColumnas status: "
        f"{len(status_columns)}"
    )

    for column in status_columns:

        print(
            "\n"
            + "-" * 80
        )

        print(
            f"{column['title']} "
            f"({column['id']})"
        )

        print(
            "\nSETTINGS:"
        )

        print(
            json.dumps(
                column["settings"],
                indent=2,
                ensure_ascii=False,
            )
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
        "\nConsulta realizada únicamente "
        "en modo lectura."
    )


if __name__ == "__main__":
    main()