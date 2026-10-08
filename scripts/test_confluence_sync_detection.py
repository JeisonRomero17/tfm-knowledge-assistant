from pprint import pprint

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


def print_pages(
    title: str,
    pages: list[dict],
):

    print(
        "\n"
        + "=" * 80
    )

    print(
        title
    )

    print(
        "=" * 80
    )

    if not pages:

        print(
            "Ninguna"
        )

        return

    for page in pages:

        pprint(
            page
        )


def main():

    service = (
        ConfluenceSyncService()
    )

    result = (
        service.detect_changes()
    )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "DETECCIÓN DE CAMBIOS - CONFLUENCE"
    )

    print(
        "=" * 80
    )

    print(
        "\nESPACIO:"
    )

    pprint(
        result["space"]
    )

    print(
        "\nRESUMEN:"
    )

    pprint(
        result["summary"]
    )

    print_pages(
        "PÁGINAS NUEVAS",
        result["new"],
    )

    print_pages(
        "PÁGINAS MODIFICADAS",
        result["updated"],
    )

    print_pages(
        "PÁGINAS SIN CAMBIOS",
        result["unchanged"],
    )

    print_pages(
        "PÁGINAS ELIMINADAS",
        result["deleted"],
    )


if __name__ == "__main__":
    main()