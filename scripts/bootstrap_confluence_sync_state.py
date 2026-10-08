from backend.app.repositories.vector_repository import (
    get_connection,
    get_indexed_pages,
)

from backend.app.repositories.confluence_sync_repository import (
    upsert_sync_page,
)


def main():

    connection = get_connection()

    try:

        indexed_pages = get_indexed_pages(
            connection,
            source="confluence",
        )

        for (
            page_id,
            page,
        ) in indexed_pages.items():

            upsert_sync_page(
                connection=connection,
                page_id=page_id,
                space_id=page["space_id"],
                page_title=page["page_title"],
                version=page["version"],
                updated_at=page["updated_at"],
                sync_status="synced",
                chunk_count=page[
                    "chunk_count"
                ],
                error_message=None,
            )

        connection.commit()

    except Exception:

        connection.rollback()

        raise

    finally:

        connection.close()

    print(
        "\n"
        + "=" * 80
    )

    print(
        "BOOTSTRAP CONFLUENCE SYNC"
    )

    print(
        "=" * 80
    )

    print(
        f"\nPáginas migradas: "
        f"{len(indexed_pages)}"
    )


if __name__ == "__main__":
    main()