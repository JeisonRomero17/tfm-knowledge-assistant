from unittest.mock import patch

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


FAKE_SPACE = {
    "id": "98332",
    "key": "NOVACORP",
    "name": "NovaCorp Test",
}


PAGES = [
    {
        "id": "100",
        "title": "Página nueva A",
    },
    {
        "id": "200",
        "title": "Página modificada B",
    },
    {
        "id": "300",
        "title": "Página nueva C",
    },
]


CHANGES = {
    "space": FAKE_SPACE,

    "summary": {
        "remote_pages": 3,
        "synced_pages": 2,
        "new": 2,
        "updated": 1,
        "unchanged": 1,
        "deleted": 1,
    },

    "new": [
        {
            "page_id": "100",
            "page_title": "Página nueva A",
        },
        {
            "page_id": "300",
            "page_title": "Página nueva C",
        },
    ],

    "updated": [
        {
            "page_id": "200",
            "page_title": "Página modificada B",
        },
    ],

    "deleted": [
        {
            "page_id": "400",
            "page_title": "Página eliminada D",
        },
    ],

    "unchanged": [
        {
            "page_id": "500",
            "page_title": "Página sin cambios E",
        },
    ],
}


def main():

    service = ConfluenceSyncService()

    processed_pages = []

    def fake_sync_with_retry(
        space,
        page,
        pages_by_id,
        max_attempts=3,
        retry_delay_seconds=1.0,
    ):

        page_id = str(
            page["id"]
        )

        processed_pages.append(
            page_id
        )

        if page_id == "200":

            return {
                "page_id": page_id,
                "page_title": page["title"],
                "status": "failed",
                "attempts": 3,
                "error": (
                    "Error temporal simulado "
                    "después de 3 intentos."
                ),
            }

        return {
            "page_id": page_id,
            "page_title": page["title"],
            "status": "synced",
            "attempts": 1,
            "chunk_count": 1,
        }

    deleted_pages = []

    def fake_delete_page(
        page_id,
    ):

        deleted_pages.append(
            str(page_id)
        )

        return {
            "page_id": str(page_id),
            "status": "deleted",
        }

    with (
        patch.object(
            service,
            "detect_changes",
            return_value=CHANGES,
        ),
        patch(
            "backend.app.services."
            "confluence_sync_service.get_space",
            return_value=FAKE_SPACE,
        ),
        patch(
            "backend.app.services."
            "confluence_sync_service.get_pages",
            return_value=PAGES,
        ),
        patch.object(
            service,
            "_sync_page_with_retry",
            side_effect=fake_sync_with_retry,
        ),
        patch.object(
            service,
            "delete_page",
            side_effect=fake_delete_page,
        ),
    ):

        result = service.sync()

    # ========================================================
    # Validaciones
    # ========================================================

    assert processed_pages == [
        "100",
        "300",
        "200",
    ]

    assert deleted_pages == [
        "400",
    ]

    assert (
        result["results"]["new"][0]["status"]
        == "synced"
    )

    assert (
        result["results"]["new"][1]["status"]
        == "synced"
    )

    assert (
        result["results"]["updated"][0]["status"]
        == "failed"
    )

    assert (
        result["results"]["updated"][0]["attempts"]
        == 3
    )

    assert (
        result["results"]["deleted"][0]["status"]
        == "deleted"
    )

    assert (
        result["results"]["unchanged"][0]["status"]
        == "unchanged"
    )

    assert (
        result["summary"]["succeeded"]
        == 3
    )

    assert (
        result["summary"]["failed"]
        == 1
    )

    # ========================================================
    # Salida
    # ========================================================

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST AISLAMIENTO DE FALLOS CONFLUENCE - MOCK"
    )

    print(
        "=" * 80
    )

    print(
        "\nPáginas procesadas:"
    )

    print(
        processed_pages
    )

    print(
        "\nPágina con fallo definitivo:"
    )

    print(
        result["results"]["updated"][0]
    )

    print(
        "\nPágina procesada después del fallo:"
    )

    print(
        result["results"]["deleted"][0]
    )

    print(
        "\nResumen:"
    )

    print(
        result["summary"]
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "El fallo definitivo de una página no impide "
        "procesar las demás operaciones de sincronización."
    )


if __name__ == "__main__":
    main()