
import json

from backend.app.connectors.monday import get_boards, get_board
from backend.app.services.project_catalog_service import (
    extract_monday_project_domain,
)


def main():
    # Identificamos dinámicamente el tablero de Cobalto.
    boards = get_boards()

    board_summary = next(
        (
            board
            for board in boards
            if extract_monday_project_domain(
                board.get("description")
            ) == "cobalto"
        ),
        None,
    )

    if board_summary is None:
        print("No se encontró el tablero de Cobalto.")
        return

    # Recuperamos la estructura actual desde Monday.
    board = get_board(board_summary["id"])

    print(f"\nTABLERO: {board['name']}")
    print(f"ID: {board['id']}")

    print("\nCOLUMNAS Y METADATA:")

    for column in board.get("columns", []):
        print("\n--------------------------------")
        print(f"Columna: {column['title']}")
        print(f"ID: {column['id']}")
        print(f"Tipo: {column['type']}")

        settings_raw = column.get("settings_str")

        # Diagnóstico: comprobar si Monday devuelve el campo
        # y cuál es su valor real.
        print("Claves recibidas:", list(column.keys()))
        print("settings_str presente:", "settings_str" in column)
        print("settings_str valor:", repr(settings_raw))

        if not settings_raw:
            print("Sin configuración adicional.")
            continue

        try:
            settings = json.loads(settings_raw)
        except (json.JSONDecodeError, TypeError):
            print("Configuración no interpretable como JSON.")
            continue

        # Mostramos únicamente las etiquetas configuradas.
        labels = settings.get("labels")

        if isinstance(labels, dict):
            print("Etiquetas configuradas:")

            for label_id, label_name in labels.items():
                print(f"  {label_id}: {label_name}")

        else:
            print(
                "Propiedades disponibles:",
                list(settings.keys()),
            )


if __name__ == "__main__":
    main()
