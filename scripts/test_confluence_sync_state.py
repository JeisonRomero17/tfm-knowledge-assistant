from pprint import pprint

from backend.app.repositories.vector_repository import (
    get_connection,
)

from backend.app.repositories.confluence_sync_repository import (
    get_synced_pages,
)


def main():

    connection = get_connection()

    try:

        pages = get_synced_pages(
            connection
        )

    finally:

        connection.close()

    print(
        "\n"
        + "=" * 80
    )

    print(
        "ESTADO DE SINCRONIZACIÓN - CONFLUENCE"
    )

    print(
        "=" * 80
    )

    print(
        f"\nPáginas registradas: "
        f"{len(pages)}"
    )

    status_counts = {}

    total_chunks = 0

    for page in pages.values():

        status = page[
            "sync_status"
        ]

        status_counts[status] = (
            status_counts.get(
                status,
                0,
            )
            + 1
        )

        total_chunks += (
            page["chunk_count"]
            or 0
        )

    print(
        f"Chunks representados: "
        f"{total_chunks}"
    )

    print(
        "\nESTADOS:"
    )

    pprint(
        status_counts
    )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "PÁGINAS"
    )

    print(
        "=" * 80
    )

    for page_id in sorted(
        pages,
        key=lambda value: int(value),
    ):

        page = pages[
            page_id
        ]

        print(
            "\n"
            + "-" * 80
        )

        print(
            f"Page ID: "
            f"{page['page_id']}"
        )

        print(
            f"Título: "
            f"{page['page_title']}"
        )

        print(
            f"Space ID: "
            f"{page['space_id']}"
        )

        print(
            f"Versión: "
            f"{page['version']}"
        )

        print(
            f"Updated at: "
            f"{page['updated_at']}"
        )

        print(
            f"Estado: "
            f"{page['sync_status']}"
        )

        print(
            f"Chunks: "
            f"{page['chunk_count']}"
        )

        print(
            f"Última sincronización: "
            f"{page['last_synced_at']}"
        )

        print(
            f"Error: "
            f"{page['error_message']}"
        )


if __name__ == "__main__":
    main()