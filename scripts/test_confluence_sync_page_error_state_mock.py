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
        "text": "Contenido versión 5.",
    }
]


EMBEDDINGS = [
    [0.1, 0.2, 0.3]
]


def main():

    service = ConfluenceSyncService()

    # Primera conexión:
    # registra mark_sync_attempt.
    attempt_connection = MagicMock()

    # Segunda conexión:
    # reemplazo de chunks + success.
    # Aquí simularemos el fallo.
    sync_connection = MagicMock()

    # Tercera conexión:
    # registra mark_sync_error después del rollback.
    error_connection = MagicMock()

    connections = [
        attempt_connection,
        sync_connection,
        error_connection,
    ]

    simulated_error = RuntimeError(
        "Error simulado actualizando estado synced."
    )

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
            side_effect=simulated_error,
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

        captured_error = None

        try:

            service.sync_page(
                space=SPACE,
                page=PAGE,
                pages_by_id={
                    "100": PAGE,
                },
            )

        except RuntimeError as error:

            captured_error = error

    # ========================================================
    # Validaciones
    # ========================================================

    assert captured_error is not None

    mark_attempt_mock.assert_called_once()

    replace_mock.assert_called_once()

    mark_success_mock.assert_called_once()

    mark_error_mock.assert_called_once()

    # El intento se confirma.
    assert (
        attempt_connection.commit.call_count
        == 1
    )

    assert (
        attempt_connection.rollback.call_count
        == 0
    )

    # La transacción que reemplazaba el índice debe
    # deshacerse completamente.
    assert (
        sync_connection.commit.call_count
        == 0
    )

    assert (
        sync_connection.rollback.call_count
        == 1
    )

    # El error debe registrarse posteriormente
    # en una transacción independiente.
    assert (
        error_connection.commit.call_count
        == 1
    )

    assert (
        error_connection.rollback.call_count
        == 0
    )

    # Todas las conexiones deben cerrarse.
    assert (
        attempt_connection.close.call_count
        == 1
    )

    assert (
        sync_connection.close.call_count
        == 1
    )

    assert (
        error_connection.close.call_count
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
        "TEST ERROR DE SYNC Y PRESERVACIÓN TRANSACCIONAL - MOCK"
    )

    print(
        "=" * 80
    )

    print("\nmark_sync_attempt:")
    print("OK")

    print("\nreplace_page_chunks:")
    print("EJECUTADO")

    print("\nmark_sync_success:")
    print("FALLÓ COMO SE ESPERABA")

    print("\nRollback del reemplazo:")
    print(
        sync_connection.rollback.called
    )

    print("\nmark_sync_error:")
    print("OK")

    print("\nCommit del estado error:")
    print(
        error_connection.commit.called
    )

    print("\nError propagado:")
    print(
        captured_error
    )

    print("\nRESULTADO: OK")

    print(
        "El fallo revierte la transacción de reemplazo "
        "y registra posteriormente el estado error."
    )


if __name__ == "__main__":
    main()