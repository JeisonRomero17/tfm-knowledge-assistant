from backend.app.connectors.confluence import (
    get_space,
    get_pages,
)

from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
)

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


def main():

    print("=" * 80)
    print("REINDEXACIÓN CONTROLADA - DOMAIN CONFLUENCE")
    print("=" * 80)

    space = get_space()

    pages = get_pages(
        space["id"]
    )

    pages_by_id = {
        str(page["id"]): page
        for page in pages
    }

    confluence_projects = (
        ProjectCatalogService()
        ._discover_confluence_projects()
    )

    print()
    print(
        "Páginas remotas:",
        len(pages),
    )

    print(
        "Proyectos:",
        sorted(
            confluence_projects.keys()
        ),
    )

    print()
    print("=" * 80)

    service = ConfluenceSyncService()

    succeeded = 0
    failed = 0

    results = []

    for index, page in enumerate(
        pages,
        start=1,
    ):

        page_id = str(
            page["id"]
        )

        page_title = page.get(
            "title"
        )

        print()
        print(
            f"[{index}/{len(pages)}] "
            f"{page_title}"
        )

        result = (
            service._sync_page_with_retry(
                space=space,
                page=page,
                pages_by_id=pages_by_id,
                confluence_projects=confluence_projects,
            )
        )

        results.append(result)

        if result.get("status") == "synced":

            succeeded += 1

            print(
                "  status:",
                result.get("status"),
            )

            print(
                "  chunks:",
                result.get(
                    "chunk_count"
                ),
            )

            print(
                "  attempts:",
                result.get(
                    "attempts"
                ),
            )

        else:

            failed += 1

            print(
                "  STATUS: FAILED"
            )

            print(
                "  page_id:",
                page_id,
            )

            print(
                "  attempts:",
                result.get(
                    "attempts"
                ),
            )

            print(
                "  error:",
                result.get(
                    "error"
                ),
            )

    print()
    print("=" * 80)
    print("RESUMEN")
    print("=" * 80)

    print(
        "Total:",
        len(pages),
    )

    print(
        "Succeeded:",
        succeeded,
    )

    print(
        "Failed:",
        failed,
    )

    if failed:

        print()
        print("PÁGINAS FALLIDAS:")

        for result in results:

            if (
                result.get("status")
                == "failed"
            ):

                print(
                    "-",
                    result.get(
                        "page_title"
                    ),
                    ":",
                    result.get(
                        "error"
                    ),
                )

        raise RuntimeError(
            "La reindexación terminó "
            "con páginas fallidas."
        )

    print()
    print("RESULTADO: OK")


if __name__ == "__main__":
    main()