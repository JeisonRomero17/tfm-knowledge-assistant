
import argparse
import json

from backend.app.services.monday_service import MondayService


def main():
    parser = argparse.ArgumentParser(
        description="Consulta la metadata técnica de un tablero de Monday."
    )

    parser.add_argument(
        "--project",
        required=True,
        help="Dominio del proyecto, por ejemplo: cobalto",
    )

    parser.add_argument(
        "--output",
        help="Ruta opcional para exportar el reporte JSON",
    )

    args = parser.parse_args()

    # Descubre el tablero a partir del dominio del proyecto.
    # No requiere conocer el board_id.
    metadata = MondayService().get_project_metadata(
        args.project
    )

    # Mantiene los caracteres originales de Monday,
    # incluidos los emojis en las etiquetas.
    content = json.dumps(
        metadata,
        ensure_ascii=False,
        indent=2,
    )

    print(content)

    # La exportación es opcional: no modifica la BD
    # ni guarda reglas semánticas.
    if args.output:
        with open(args.output, "w", encoding="utf-8") as file:
            file.write(content)

        print(f"\nReporte exportado a: {args.output}")


if __name__ == "__main__":
    main()
