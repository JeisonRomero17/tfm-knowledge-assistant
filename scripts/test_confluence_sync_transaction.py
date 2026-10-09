
from unittest.mock import MagicMock, patch

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


MODULE = "backend.app.services.confluence_sync_service"


def test_success():
    service = ConfluenceSyncService()

    space = {
        "id": "space_1",
        "key": "TEST",
        "name": "Espacio de prueba",
    }

    page = {
        "id": "1",
        "title": "Página 1",
        "version": {"number": 2},
    }

    document = {
        "page_id": "1",
        "page_title": "Página 1",
        "version": 2,
        "updated_at": "2026-10-08T10:00:00Z",
    }

    chunks = [{"chunk_id": "chunk_1"}]
    embeddings = [[0.1, 0.2, 0.3]]

    attempt_connection = MagicMock()
    update_connection = MagicMock()

    with (
        patch(
            f"{MODULE}.build_document",
            return_value=document,
        ),
        patch(
            f"{MODULE}.is_indexable",
            return_value=True,
        ),
        patch(
            f"{MODULE}.ConfluenceContentService"
        ) as content_mock,
        patch(
            f"{MODULE}.EmbeddingService"
        ) as embedding_mock,
        patch(
            f"{MODULE}.get_connection",
            side_effect=[
                attempt_connection,
                update_connection,
            ],
        ),
        patch(
            f"{MODULE}.mark_sync_attempt"
        ) as attempt_mock,
        patch(
            f"{MODULE}.replace_page_chunks"
        ) as replace_mock,
        patch(
            f"{MODULE}.mark_sync_success"
        ) as success_mock,
    ):
        content_mock.return_value.build_chunks.return_value = chunks
        embedding_mock.return_value.embed_chunks.return_value = embeddings

        result = service.sync_page(
            space=space,
            page=page,
            pages_by_id={"1": page},
        )

        assert result["status"] == "synced"
        assert result["chunk_count"] == 1

        attempt_mock.assert_called_once()
        replace_mock.assert_called_once()
        success_mock.assert_called_once()

        assert replace_mock.call_args.kwargs["page_id"] == "1"
        assert replace_mock.call_args.kwargs["chunks"] == chunks
        assert replace_mock.call_args.kwargs["embeddings"] == embeddings

        assert (
            replace_mock.call_args.kwargs["connection"]
            is update_connection
        )

        assert (
            success_mock.call_args.kwargs["connection"]
            is update_connection
        )

        attempt_connection.commit.assert_called_once()
        update_connection.commit.assert_called_once()

        attempt_connection.rollback.assert_not_called()
        update_connection.rollback.assert_not_called()

    print("PASS: reemplazo y registro de éxito usan la misma conexión.")
    print("PASS: la transacción se confirmó correctamente.")


def test_failure():
    service = ConfluenceSyncService()

    space = {
        "id": "space_1",
        "key": "TEST",
        "name": "Espacio de prueba",
    }

    page = {
        "id": "1",
        "title": "Página 1",
        "version": {"number": 2},
    }

    document = {
        "page_id": "1",
        "page_title": "Página 1",
        "version": 2,
        "updated_at": "2026-10-08T10:00:00Z",
    }

    attempt_connection = MagicMock()
    update_connection = MagicMock()
    error_connection = MagicMock()

    with (
        patch(
            f"{MODULE}.build_document",
            return_value=document,
        ),
        patch(
            f"{MODULE}.is_indexable",
            return_value=True,
        ),
        patch(
            f"{MODULE}.ConfluenceContentService"
        ) as content_mock,
        patch(
            f"{MODULE}.EmbeddingService"
        ) as embedding_mock,
        patch(
            f"{MODULE}.get_connection",
            side_effect=[
                attempt_connection,
                update_connection,
                error_connection,
            ],
        ),
        patch(f"{MODULE}.mark_sync_attempt"),
        patch(
            f"{MODULE}.replace_page_chunks",
            side_effect=RuntimeError("Error simulado"),
        ),
        patch(
            f"{MODULE}.mark_sync_success"
        ) as success_mock,
        patch(
            f"{MODULE}.mark_sync_error"
        ) as error_mock,
    ):
        content_mock.return_value.build_chunks.return_value = [
            {"chunk_id": "chunk_1"}
        ]
        embedding_mock.return_value.embed_chunks.return_value = [
            [0.1, 0.2, 0.3]
        ]

        try:
            service.sync_page(
                space=space,
                page=page,
                pages_by_id={"1": page},
            )
            raise AssertionError("Se esperaba un RuntimeError")

        except RuntimeError as error:
            assert str(error) == "Error simulado"

        update_connection.rollback.assert_called_once()
        update_connection.commit.assert_not_called()

        success_mock.assert_not_called()

        error_mock.assert_called_once()
        assert (
            error_mock.call_args.kwargs["connection"]
            is error_connection
        )

        error_connection.commit.assert_called_once()

    print("PASS: el error provocó rollback.")
    print("PASS: no se registró una sincronización exitosa.")
    print("PASS: el error se registró en otra transacción.")


if __name__ == "__main__":
    test_success()
    test_failure()
    print("PASS: todas las pruebas de transacción finalizaron.")
