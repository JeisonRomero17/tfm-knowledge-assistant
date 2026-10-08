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


PAGE = {
    "id": "100",
    "title": "Atlas - Reglas de negocio",
}


DOCUMENT = {
    "page_id": "100",
    "page_title": "Atlas - Reglas de negocio",
    "version": 5,
    "updated_at": "2026-09-28T10:00:00Z",
}


CHUNKS = [
    {
        "chunk_id": "100_0000",
        "page_id": "100",
        "text": "Contenido de prueba.",
    }
]


EMBEDDINGS = [
    [0.1, 0.2, 0.3]
]


def main():

    service = ConfluenceSyncService()

    attempt_connection = MagicMock()
    sync_connection = MagicMock()

    connections = [
        attempt_connection,
        sync_connection,
    ]

    with (
        patch(
            "backend.app.services."
            "confluence_sync_service.build_document",
            return_value=DOCUMENT,
        ),

        patch(
            "backend.app.services."
            "confluence_sync_service.is_indexable",
            return_value=True,
        ),

        patch(
            "backend.app.services."
            "confluence_sync_service.chunk_document",
            return_value=CHUNKS,
        ),

        patch(
            "backend.app.services."
            "confluence_sync_service.EmbeddingService",
        ) as embedding_service_mock,

        patch(
            "backend.app.services."
            "confluence_sync_service.get_connection",
            side_effect=connections,
        ),

        patch(
            "backend.app.services."
            "confluence_sync_service.mark_sync_attempt",
        ) as mark_attempt_mock,

        patch(
            "backend.app.services."
            "confluence_sync_service.mark_sync_success",
        ) as mark_success_mock,

        patch(
            "backend.app.services."
            "confluence_sync_service.mark_sync_error",
        ) as mark_error_mock,

        patch(
            "backend.app.services."
            "confluence_sync_service.replace_page_chunks",
        ) as replace_mock,
    ):

        embedding_service_mock.return_value.embed_chunks.return_value = (
            EMBEDDINGS
        )

        result = service.sync_page(
            space=SPACE,
            page=PAGE,
            pages_by_id={
                "100": PAGE,
            },
        )

    # ========================================================
    # Validaciones
    # ========================================================

    mark_attempt_mock.assert_called_once()

    replace_mock.assert_called_once()

    mark_success_mock.assert_called_once()

    mark_error_mock.assert_not_called()

    assert (
        attempt_connection.commit.call_count
        == 1
    )

    assert (
        attempt_connection.rollback.call_count
        == 0
    )

    assert (
        sync_connection.commit.call_count
        == 1
    )

    assert (
        sync_connection.rollback.call_count
        == 0
    )

    assert result["page_id"] == "100"
    assert result["version"] == 5
    assert result["status"] == "synced"
    assert result["chunk_count"] == 1

    # ========================================================
    # Resultado
    # ========================================================

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST ESTADO DE SYNC EXITOSO - MOCK"
    )

    print(
        "=" * 80
    )

    print("\nmark_sync_attempt:")
    print("OK")

    print("\nreplace_page_chunks:")
    print("OK")

    print("\nmark_sync_success:")
    print("OK")

    print("\nmark_sync_error:")
    print("NO EJECUTADO")

    print("\nCommit intento:")
    print(
        attempt_connection.commit.called
    )

    print("\nCommit sincronización:")
    print(
        sync_connection.commit.called
    )

    print("\nRESULTADO:")
    print(result)

    print("\nRESULTADO: OK")

    print(
        "El flujo exitoso registra el intento y luego "
        "confirma atómicamente el índice y el estado synced."
    )


if __name__ == "__main__":
    main()