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


def create_status_column(
    title: str,
    labels: list[dict],
):

    # --------------------------------------------------------
    # GraphQL no permite enviar enums como strings dentro
    # de una variable JSON para este input tipado.
    #
    # Por eso construimos únicamente el fragmento de labels
    # como sintaxis GraphQL.
    # --------------------------------------------------------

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

        label_parts.append(
            part
        )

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


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST CREATE STATUS COLUMNS - ORION"
    )

    print(
        "=" * 80
    )

    # --------------------------------------------------------
    # Configuración obtenida del Orion original.
    #
    # index aquí representa POSICIÓN VISUAL.
    # --------------------------------------------------------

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
    
    print(
        "\nCREANDO Estado TEST..."
    )

    estado = create_status_column(
        title="Estado TEST",
        labels=estado_labels,
    )

    print(
        "OK"
    )

    print(
        json.dumps(
            estado,
            indent=2,
            ensure_ascii=False,
        )
    )

    print(
        "\nCREANDO Prioridad TEST..."
    )

    prioridad = create_status_column(
        title="Prioridad TEST",
        labels=prioridad_labels,
    )

    print(
        "OK"
    )

    print(
        json.dumps(
            prioridad,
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
        "\nLas columnas status de prueba "
        "fueron creadas correctamente."
    )


if __name__ == "__main__":
    main()