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
    "web_url": "https://example.test/100",
    "content": (
        "El máximo permitido es de tres "
        "intentos funcionales."
    ),
}


FAKE_CHUNKS = [
    {
        "chunk_id": "confluence_100_0000",
        "page_id": "100",
        "text": "Contenido actualizado",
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
            "upsert_sync_page",
            side_effect=RuntimeError(
                "Error simulado actualizando sync state."
            ),
        ) as sync_state_mock,
    ):

        embedding_service = (
            embedding_class.return_value
        )

        embedding_service.embed_chunks.return_value = (
            FAKE_EMBEDDINGS
        )

        error = None

        try:

            service.sync_page(
                space=FAKE_SPACE,
                page=FAKE_PAGE,
                pages_by_id=pages_by_id,
            )

        except RuntimeError as exc:

            error = str(exc)

    # ========================================================
    # Validaciones
    # ========================================================

    assert error is not None

    assert (
        error
        == "Error simulado actualizando sync state."
    )

    replace_mock.assert_called_once()

    sync_state_mock.assert_called_once()

    assert (
        connection.committed
        is False
    )

    assert (
        connection.rolled_back
        is True
    )

    assert (
        connection.closed
        is True
    )

    # ========================================================
    # Resultado
    # ========================================================

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST ROLLBACK SINCRONIZACIÓN DE PÁGINA - MOCK"
    )

    print(
        "=" * 80
    )

    print(
        "\nError simulado:"
    )

    print(
        error
    )

    print(
        "\nReplace chunks ejecutado:"
    )

    print(
        "Sí"
    )

    print(
        "\nUpdate sync state ejecutado:"
    )

    print(
        "Sí"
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
        "\nConnection closed:"
    )

    print(
        connection.closed
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "El fallo provoca rollback y evita "
        "confirmar un reemplazo parcial."
    )


if __name__ == "__main__":
    main()