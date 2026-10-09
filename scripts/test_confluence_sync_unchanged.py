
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
            "version": {"number": 1},
        }
        for index in range(1, 37)
    ]

    changes = {
        "space": space,
        "new": [],
        "updated": [],
        "deleted": [],
        "unchanged": [
            {
                "page_id": str(index),
                "page_title": f"Página {index}",
            }
            for index in range(1, 37)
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
        patch.object(service, "_sync_page_with_retry") as sync_mock,
        patch.object(service, "delete_page") as delete_mock,
    ):
        catalog_mock.return_value._discover_confluence_projects.return_value = {}

        result = service.sync()

        assert result["summary"]["unchanged"] == 36
        assert result["summary"]["new"] == 0
        assert result["summary"]["updated"] == 0
        assert result["summary"]["deleted"] == 0
        assert result["summary"]["failed"] == 0

        sync_mock.assert_not_called()
        delete_mock.assert_not_called()

    print("Resumen:", result["summary"])
    print("PASS: las 36 páginas permanecieron sin cambios.")
    print("PASS: no se ejecutó reindexación ni eliminación.")


if __name__ == "__main__":
    main()
