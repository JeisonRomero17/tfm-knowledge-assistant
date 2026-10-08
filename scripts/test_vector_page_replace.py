from unittest.mock import MagicMock, patch

from backend.app.repositories.vector_repository import (
    replace_page_chunks,
)


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST REEMPLAZO DE CHUNKS POR PÁGINA"
    )

    print(
        "=" * 80
    )

    connection = MagicMock()

    chunks = [
        {
            "chunk_id": "confluence_200_0000",
            "page_id": "200",
        },
        {
            "chunk_id": "confluence_200_0001",
            "page_id": "200",
        },
    ]

    embeddings = [
        [0.1, 0.2, 0.3],
        [0.4, 0.5, 0.6],
    ]

    with patch(
        "backend.app.repositories."
        "vector_repository.upsert_chunk"
    ) as mock_upsert:

        replace_page_chunks(
            connection=connection,
            page_id="200",
            chunks=chunks,
            embeddings=embeddings,
        )

        # ================================================
        # Debe haberse ejecutado el DELETE
        # ================================================

        assert (
            connection.execute.call_count
            == 1
        )

        sql = (
            connection.execute
            .call_args[0][0]
        )

        parameters = (
            connection.execute
            .call_args[0][1]
        )

        assert (
            "DELETE FROM knowledge_chunks"
            in sql
        )

        assert (
            parameters["page_id"]
            == "200"
        )

        assert (
            parameters["source"]
            == "confluence"
        )

        # ================================================
        # Deben insertarse exactamente dos chunks
        # ================================================

        assert (
            mock_upsert.call_count
            == 2
        )

        first_call = (
            mock_upsert.call_args_list[0]
        )

        second_call = (
            mock_upsert.call_args_list[1]
        )

        assert (
            first_call.kwargs["chunk"]
            ["chunk_id"]
            == "confluence_200_0000"
        )

        assert (
            second_call.kwargs["chunk"]
            ["chunk_id"]
            == "confluence_200_0001"
        )

        # ================================================
        # El repositorio NO controla la transacción
        # ================================================

        connection.commit.assert_not_called()

        connection.rollback.assert_not_called()

    print(
        "\nDELETE página anterior: OK"
    )

    print(
        "INSERT nuevos chunks: OK"
    )

    print(
        "Commit interno: NO"
    )

    print(
        "Rollback interno: NO"
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "El repositorio permite reemplazar los chunks "
        "de una página dentro de una transacción externa."
    )


if __name__ == "__main__":
    main()