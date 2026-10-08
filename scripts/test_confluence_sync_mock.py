from unittest.mock import (
    MagicMock,
    patch,
)

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


SPACE = {
    "id": "98332",
    "key": "NOVACORP",
    "name": "NovaCorp Test",
}


REMOTE_PAGES = [
    {
        "id": "100",
        "title": "Página nueva",
    },
    {
        "id": "200",
        "title": "Página modificada",
    },
    {
        "id": "300",
        "title": "Página sin cambios",
    },
]


CHANGES = {
    "space": SPACE,

    "summary": {
        "remote_pages": 3,
        "synced_pages": 3,
        "new": 1,
        "updated": 1,
        "unchanged": 1,
        "deleted": 1,
    },

    "new": [
        {
            "page_id": "100",
            "page_title": "Página nueva",
        }
    ],

    "updated": [
        {
            "page_id": "200",
            "page_title": "Página modificada",
        }
    ],

    "unchanged": [
        {
            "page_id": "300",
            "page_title": "Página sin cambios",
        }
    ],

    "deleted": [
        {
            "page_id": "400",
            "page_title": "Página eliminada",
        }
    ],
}


def main():

    service = ConfluenceSyncService()

    with (
        patch.object(
            service,
            "detect_changes",
            return_value=CHANGES,
        ),

        patch(
            "backend.app.services."
            "confluence_sync_service.get_space",
            return_value=SPACE,
        ),

        patch(
            "backend.app.services."
            "confluence_sync_service.get_pages",
            return_value=REMOTE_PAGES,
        ),

        patch.object(
            service,
            "sync_page",
        ) as sync_page_mock,

        patch.object(
            service,
            "delete_page",
        ) as delete_page_mock,
    ):

        sync_page_mock.side_effect = [
            {
                "page_id": "100",
                "status": "synced",
            },
            {
                "page_id": "200",
                "status": "synced",
            },
        ]

        delete_page_mock.return_value = {
            "page_id": "400",
            "status": "deleted",
        }

        result = service.sync()

    # ========================================================
    # Validaciones
    # ========================================================

    assert (
        sync_page_mock.call_count
        == 2
    )

    assert (
        delete_page_mock.call_count
        == 1
    )

    pages_by_id = {
        str(page["id"]): page
        for page in REMOTE_PAGES
    }

    sync_page_mock.assert_any_call(
        space=SPACE,
        page=REMOTE_PAGES[0],
        pages_by_id=pages_by_id,
    )

    sync_page_mock.assert_any_call(
        space=SPACE,
        page=REMOTE_PAGES[1],
        pages_by_id=pages_by_id,
    )

    delete_page_mock.assert_called_once_with(
        page_id="400"
    )

    assert (
        result["summary"]["new"]
        == 1
    )

    assert (
        result["summary"]["updated"]
        == 1
    )

    assert (
        result["summary"]["deleted"]
        == 1
    )

    assert (
        result["summary"]["unchanged"]
        == 1
    )

    # ========================================================
    # Resultado
    # ========================================================

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST SINCRONIZACIÓN INCREMENTAL "
        "CONFLUENCE - MOCK"
    )

    print(
        "=" * 80
    )

    print("\nNEW procesadas:")
    print(
        result["summary"]["new"]
    )

    print("\nUPDATED procesadas:")
    print(
        result["summary"]["updated"]
    )

    print("\nDELETED procesadas:")
    print(
        result["summary"]["deleted"]
    )

    print("\nUNCHANGED ignoradas:")
    print(
        result["summary"]["unchanged"]
    )

    print("\nLlamadas a sync_page:")
    print(
        sync_page_mock.call_count
    )

    print("\nLlamadas a delete_page:")
    print(
        delete_page_mock.call_count
    )

    print("\nRESULTADO: OK")

    print(
        "sync() entrega correctamente space, page y "
        "pages_by_id a sync_page()."
    )


if __name__ == "__main__":
    main()