
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app


def main():
    expected_result = {
        "space": {
            "id": "space_1",
            "key": "TEST",
            "name": "Espacio de prueba",
        },
        "summary": {
            "new": 0,
            "updated": 0,
            "deleted": 0,
            "unchanged": 36,
            "succeeded": 0,
            "failed": 0,
        },
        "results": {
            "new": [],
            "updated": [],
            "deleted": [],
            "unchanged": [],
        },
    }

    with patch(
        "backend.app.api.confluence_sync.ConfluenceSyncService.sync",
        return_value=expected_result,
    ) as sync_mock:
        with TestClient(app) as client:
            response = client.post("/api/confluence/sync")

        assert response.status_code == 200, response.text
        assert response.json() == expected_result

        sync_mock.assert_called_once_with(
            allow_deletions=False
        )

    print("PASS: el endpoint respondió HTTP 200.")
    print("PASS: devolvió correctamente el JSON esperado.")
    print("PASS: la sincronización se invocó sin permitir eliminaciones.")
    print("PASS: no se ejecutó una sincronización real.")


if __name__ == "__main__":
    main()
