from unittest.mock import patch

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


FAKE_SPACE = {
    "id": "98332",
    "key": "NOVACORP",
    "name": "NovaCorp Test",
}


FAKE_PAGE = {
    "id": "100",
    "title": "Atlas - Reglas de negocio",
    "status": "current",
    "parentId": None,
    "createdAt": "2026-09-20T10:00:00Z",

    "version": {
        "number": 5,
        "createdAt": "2026-09-27T10:00:00Z",
    },

    "_links": {
        "webui": "/wiki/spaces/NOVACORP/pages/100"
    },

    "body": {
        "storage": {
            "value": (
                "<h1>Reglas de negocio</h1>"
                "<p>El máximo permitido es de "
                "tres intentos funcionales.</p>"
            )
        }
    },
}


FAKE_DOCUMENT = {
    "source": "confluence",
    "space_id": "98332",
    "space_key": "NOVACORP",
    "page_id": "100",
    "page_title": "Atlas - Reglas de negocio",
    "status": "current",
    "labels": [],
    "parent_id": None,
    "parent_title": None,
    "ancestors": [],
    "path": "Atlas - Reglas de negocio",
    "version": 5,
    "created_at": "2026-09-20T10:00:00Z",
    "updated_at": "2026-09-27T10:00:00Z",
    "web_url": (
        "https://example.atlassian.net/"
        "wiki/spaces/NOVACORP/pages/100"
    ),
    "content": (
        "# Reglas de negocio\n"
        "El máximo permitido es de tres "
        "intentos funcionales."
    ),
}


FAKE_CHUNKS = [
    {
        "chunk_id": "confluence_100_0000",
        "source": "confluence",
        "space_id": "98332",
        "space_key": "NOVACORP",
        "page_id": "100",
        "page_title": "Atlas - Reglas de negocio",
        "parent_id": None,
        "parent_title": None,
        "path": "Atlas - Reglas de negocio",
        "section": "Reglas de negocio",
        "heading_level": 1,
        "chunk_index": 0,
        "version": 5,
        "updated_at": "2026-09-27T10:00:00Z",
        "web_url": (
            "https://example.atlassian.net/"
            "wiki/spaces/NOVACORP/pages/100"
        ),
        "text": (
            "El máximo permitido es de tres "
            "intentos funcionales."
        ),
    }
]


FAKE_EMBEDDINGS = [
    [0.1, 0.2, 0.3]
]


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

    service = (
        ConfluenceSyncService()
    )

    connection = FakeConnection()

    pages_by_id = {
        "100": FAKE_PAGE
    }

    with (
        patch(
            "backend.app.services."
            "confluence_sync_service.build_document",
            return_value=FAKE_DOCUMENT,
        ),

        patch(
            "backend.app.services."
            "confluence_sync_service.is_indexable",
            return_value=True,
        ),

        patch(
            "backend.app.services."
            "confluence_sync_service.chunk_document",
            return_value=FAKE_CHUNKS,
        ),

        patch(
            "backend.app.services."
            "confluence_sync_service."
            "EmbeddingService"
        ) as embedding_class,

        patch(
            "backend.app.services."
            "confluence_sync_service.get_connection",
            return_value=connection,
        ),

        patch(
            "backend.app.services."
            "confluence_sync_service."
            "replace_page_chunks"
        ) as replace_mock,

        patch(
            "backend.app.services."
            "confluence_sync_service."
            "upsert_sync_page"
        ) as sync_state_mock,
    ):

        embedding_service = (
            embedding_class.return_value
        )

        embedding_service.embed_chunks.return_value = (
            FAKE_EMBEDDINGS
        )

        result = service.sync_page(
            space=FAKE_SPACE,
            page=FAKE_PAGE,
            pages_by_id=pages_by_id,
        )

    # ========================================================
    # Validaciones
    # ========================================================

    assert result[
        "page_id"
    ] == "100"

    assert result[
        "version"
    ] == 5

    assert result[
        "chunk_count"
    ] == 1

    assert result[
        "status"
    ] == "synced"

    replace_mock.assert_called_once()

    sync_state_mock.assert_called_once()

    assert (
        connection.committed
        is True
    )

    assert (
        connection.rolled_back
        is False
    )

    assert (
        connection.closed
        is True
    )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST SINCRONIZACIÓN DE UNA PÁGINA - MOCK"
    )

    print(
        "=" * 80
    )

    print(
        "\nResultado:"
    )

    print(
        result
    )

    print(
        "\nReplace chunks:"
    )

    print(
        "OK"
    )

    print(
        "\nUpdate sync state:"
    )

    print(
        "OK"
    )

    print(
        "\nCommit:"
    )

    print(
        connection.committed
    )

    print(
        "\nRollback:"
    )

    print(
        connection.rolled_back
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "La página se preparó y reemplazó "
        "dentro de una única transacción."
    )


if __name__ == "__main__":
    main()