from unittest.mock import patch

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


class FakeConnection:

    def __init__(self):
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


def main():

    service = ConfluenceSyncService()

    connection = FakeConnection()

    with (
        patch(
            "backend.app.services."
            "confluence_sync_service.get_connection",
            return_value=connection,
        ),

        patch(
            "backend.app.services."
            "confluence_sync_service."
            "delete_chunks_by_page"
        ) as delete_chunks_mock,

        patch(
            "backend.app.services."
            "confluence_sync_service."
            "delete_sync_page"
        ) as delete_sync_mock,
    ):

        result = service.delete_page(
            page_id="400"
        )

    # ========================================================
    # Validaciones
    # ========================================================

    delete_chunks_mock.assert_called_once_with(
        connection=connection,
        page_id="400",
        source="confluence",
    )

    delete_sync_mock.assert_called_once_with(
        connection=connection,
        page_id="400",
    )

    assert result == {
        "page_id": "400",
        "status": "deleted",
    }

    assert connection.committed is True
    assert connection.rolled_back is False
    assert connection.closed is True

    # ========================================================
    # Resultado
    # ========================================================

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST ELIMINACIÓN DE PÁGINA CONFLUENCE - MOCK"
    )

    print(
        "=" * 80
    )

    print("\nPage ID:")
    print(result["page_id"])

    print("\nDelete chunks:")
    print("OK")

    print("\nDelete sync state:")
    print("OK")

    print("\nCommit:")
    print(connection.committed)

    print("\nRollback:")
    print(connection.rolled_back)

    print("\nConnection closed:")
    print(connection.closed)

    print("\nRESULTADO: OK")

    print(
        "La eliminación del índice y del estado de "
        "sincronización se realiza en una misma transacción."
    )


if __name__ == "__main__":
    main()