
from unittest.mock import patch

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


def main():
    service = ConfluenceSyncService()

    space = {
        "id": "space_1",
        "key": "TEST",
        "name": "Espacio de prueba",
    }

    pages = [
        {
            "id": str(index),
            "title": f"Página {index}",
            "version": {
                "number": 2 if index == 1 else 1
            },
        }
        for index in range(1, 37)
    ]

    changes = {
        "space": space,
        "new": [],
        "updated": [
            {
                "page_id": "1",
                "page_title": "Página 1",
                "version": 2,
                "synced_version": 1,
            }
        ],
        "deleted": [],
        "unchanged": [
            {
                "page_id": str(index),
                "page_title": f"Página {index}",
            }
            for index in range(2, 37)
        ],
    }

    with (
        patch(
            "backend.app.services.confluence_sync_service.get_space",
            return_value=space,
        ),
        patch(
            "backend.app.services.confluence_sync_service.get_pages",
            return_value=pages,
        ),
        patch.object(
            service,
            "detect_changes",
            return_value=changes,
        ),
        patch(
            "backend.app.services.confluence_sync_service.ProjectCatalogService"
        ) as catalog_mock,
        patch.object(
            service,
            "_sync_page_with_retry",
            return_value={
                "page_id": "1",
                "page_title": "Página 1",
                "status": "synced",
                "attempts": 1,
                "chunk_count": 3,
            },
        ) as sync_mock,
        patch.object(
            service,
            "delete_page",
        ) as delete_mock,
    ):
        catalog_mock.return_value._discover_confluence_projects.return_value = {}

        result = service.sync()

        assert result["summary"] == {
            "new": 0,
            "updated": 1,
            "deleted": 0,
            "unchanged": 35,
            "succeeded": 1,
            "failed": 0,
        }

        sync_mock.assert_called_once()

        call_kwargs = sync_mock.call_args.kwargs

        assert call_kwargs["page"]["id"] == "1"
        assert call_kwargs["page"]["version"]["number"] == 2
        assert len(call_kwargs["pages_by_id"]) == 36

        delete_mock.assert_not_called()

    print("Resumen:", result["summary"])
    print("PASS: solo se solicitó sincronizar la página 1.")
    print("PASS: las otras 35 páginas permanecieron sin procesar.")
    print("PASS: no se ejecutó ninguna eliminación.")


if __name__ == "__main__":
    main()
