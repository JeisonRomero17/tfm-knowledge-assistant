import json
import os
from pathlib import Path

import requests
from dotenv import load_dotenv


load_dotenv()


MONDAY_API_URL = "https://api.monday.com/v2"
MONDAY_NEW_API_TOKEN = os.getenv("MONDAY_NEW_API_TOKEN")

ORION_BOARD_ID = "18433803487"

NEW_COLUMN_IDS = {
    "Estado": "color_mm7r8fx3",
    "Prioridad": "color_mm7rwpym",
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


def load_orion_export():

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

        if board.get("name") == "Proyecto Orion":
            return board

    raise RuntimeError(
        "Proyecto Orion no fue encontrado "
        "en monday_export.json."
    )


def parse_settings(
    column: dict,
) -> dict:

    settings_str = (
        column.get("settings_str")
        or "{}"
    )

    try:
        return json.loads(settings_str)

    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"No se pudo interpretar settings_str "
            f"de {column.get('title')}."
        ) from exc


def extract_labels(
    column: dict,
) -> dict[str, str]:

    settings = parse_settings(column)

    labels = (
        settings.get("labels")
        or {}
    )

    return {
        str(index): str(label)
        for index, label in labels.items()
        if label
    }


def get_new_columns():

    query = """
    query GetBoardColumns(
        $boardIds: [ID!]
    ) {
        boards(ids: $boardIds) {
            columns {
                id
                title
                type
                settings_str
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
            "No se encontró Proyecto Orion."
        )

    return data["boards"][0]["columns"]


def change_column_settings(
    column_id: str,
    settings: dict,
):

    mutation = """
    mutation ChangeColumnSettings(
        $boardId: ID!
        $columnId: ID!
        $settings: JSON!
    ) {
        change_column_settings(
            board_id: $boardId
            column_id: $columnId
            settings: $settings
        ) {
            id
            title
            type
            settings_str
        }
    }
    """

    data = execute_query(
        mutation,
        {
            "boardId": ORION_BOARD_ID,
            "columnId": column_id,
            "settings": json.dumps(
                settings,
                ensure_ascii=False,
            ),
        },
    )

    return data["change_column_settings"]


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST LABELS STATUS MONDAY - ORION"
    )

    print(
        "=" * 80
    )

    old_board = load_orion_export()

    old_columns = {
        column["title"]: column
        for column in old_board["columns"]
    }

    # --------------------------------------------------------
    # Leer configuración original
    # --------------------------------------------------------

    original = {}

    for title in [
        "Estado",
        "Prioridad",
    ]:

        if title not in old_columns:
            raise RuntimeError(
                f"No existe la columna "
                f"{title} en el export."
            )

        column = old_columns[title]

        labels = extract_labels(
            column
        )

        original[title] = {
            "settings":
                parse_settings(column),
            "labels":
                labels,
        }

    print(
        "\nCONFIGURACIÓN ORIGINAL:"
    )

    for title in [
        "Estado",
        "Prioridad",
    ]:

        print(
            f"\n{title}:"
        )

        for (
            index,
            label,
        ) in original[
            title
        ]["labels"].items():

            print(
                f"  {index}: {label}"
            )

    # --------------------------------------------------------
    # Configurar columnas nuevas
    # --------------------------------------------------------

    print(
        "\n"
        + "-" * 80
    )

    print(
        "CONFIGURANDO COLUMNAS NUEVAS"
    )

    print(
        "-" * 80
    )

    for title in [
        "Estado",
        "Prioridad",
    ]:

        old_settings = (
            original[
                title
            ]["settings"]
        )

        # Solo copiamos la parte relacionada
        # con labels y colores.
        #
        # Evitamos copiar configuración interna
        # innecesaria de la cuenta anterior.

        new_settings = {}

        if "labels" in old_settings:
            new_settings["labels"] = (
                old_settings["labels"]
            )

        if "labels_colors" in old_settings:
            new_settings[
                "labels_colors"
            ] = old_settings[
                "labels_colors"
            ]

        result = (
            change_column_settings(
                NEW_COLUMN_IDS[title],
                new_settings,
            )
        )

        print(
            f"{title}: OK "
            f"({result['id']})"
        )

    # --------------------------------------------------------
    # Volver a leer desde Monday
    # --------------------------------------------------------

    new_columns = (
        get_new_columns()
    )

    new_columns_by_title = {
        column["title"]: column
        for column in new_columns
    }

    print(
        "\n"
        + "=" * 80
    )

    print(
        "VALIDACIÓN"
    )

    print(
        "=" * 80
    )

    for title in [
        "Estado",
        "Prioridad",
    ]:

        column = (
            new_columns_by_title[
                title
            ]
        )

        actual_labels = (
            extract_labels(
                column
            )
        )

        expected_labels = (
            original[
                title
            ]["labels"]
        )

        print(
            f"\n{title}:"
        )

        print(
            "Esperados:"
        )

        for (
            index,
            label,
        ) in expected_labels.items():

            print(
                f"  {index}: {label}"
            )

        print(
            "Recuperados:"
        )

        for (
            index,
            label,
        ) in actual_labels.items():

            print(
                f"  {index}: {label}"
            )

        if (
            actual_labels
            != expected_labels
        ):
            raise AssertionError(
                f"Los labels de {title} "
                "no coinciden."
            )

        print(
            "Coincidencia: OK"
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
        "\nEstado y Prioridad conservan "
        "los labels del board original."
    )


if __name__ == "__main__":
    main()