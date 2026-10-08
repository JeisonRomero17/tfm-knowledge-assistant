from unittest.mock import MagicMock, patch

from backend.app.services.rag import (
    RAGService,
)


FAKE_RESULTS = [
    {
        "page_id": "100",
        "page_title": "Chunk muy relevante",
        "section": "Sección A",
        "text": "Evidencia A",
        "similarity": 0.72,
    },
    {
        "page_id": "200",
        "page_title": "Chunk relevante",
        "section": "Sección B",
        "text": "Evidencia B",
        "similarity": 0.55,
    },
    {
        "page_id": "300",
        "page_title": "Chunk débil",
        "section": "Sección C",
        "text": "Evidencia C",
        "similarity": 0.5499,
    },
    {
        "page_id": "400",
        "page_title": "Chunk irrelevante",
        "section": "Sección D",
        "text": "Evidencia D",
        "similarity": 0.31,
    },
]


def make_service():

    # Evitamos __init__ para no cargar
    # el modelo real de embeddings.
    service = RAGService.__new__(
        RAGService
    )

    service.embedding_service = MagicMock()

    service.embedding_service.embed_query.return_value = [
        0.1,
        0.2,
        0.3,
    ]

    return service


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST FILTRO DE SIMILITUD RAG - MOCK"
    )

    print(
        "=" * 80
    )

    service = make_service()

    fake_connection = MagicMock()

    # ========================================================
    # CASO 1
    # Umbral por defecto = 0.55
    # ========================================================

    with (
        patch(
            "backend.app.services.rag.get_connection",
            return_value=fake_connection,
        ),
        patch(
            "backend.app.services.rag.search_similar",
            return_value=FAKE_RESULTS,
        ) as search_mock,
    ):

        results = service.search(
            query="consulta de prueba",
        )

        print(
            "\nCASO 1 - UMBRAL 0.55"
        )

        for result in results:
            print(
                f"{result['page_title']}: "
                f"{result['similarity']}"
            )

        assert len(results) == 2

        assert (
            results[0]["similarity"]
            == 0.72
        )

        # El límite exacto debe conservarse.
        assert (
            results[1]["similarity"]
            == 0.55
        )

        search_mock.assert_called_once()

        assert (
            search_mock.call_args.kwargs[
                "top_k"
            ]
            == 5
        )

    # ========================================================
    # CASO 2
    # Umbral configurable
    # ========================================================

    fake_connection = MagicMock()

    with (
        patch(
            "backend.app.services.rag.get_connection",
            return_value=fake_connection,
        ),
        patch(
            "backend.app.services.rag.search_similar",
            return_value=FAKE_RESULTS,
        ),
    ):

        results = service.search(
            query="consulta de prueba",
            top_k=10,
            min_similarity=0.70,
        )

        print(
            "\nCASO 2 - UMBRAL 0.70"
        )

        print(
            "Resultados:",
            len(results),
        )

        assert len(results) == 1

        assert (
            results[0]["similarity"]
            == 0.72
        )

    # ========================================================
    # CASO 3
    # Ningún chunk supera el umbral
    # ========================================================

    weak_results = [
        {
            "page_id": "500",
            "page_title": "Chunk débil A",
            "section": "A",
            "text": "Texto A",
            "similarity": 0.48,
        },
        {
            "page_id": "600",
            "page_title": "Chunk débil B",
            "section": "B",
            "text": "Texto B",
            "similarity": 0.42,
        },
    ]

    fake_connection = MagicMock()

    with (
        patch(
            "backend.app.services.rag.get_connection",
            return_value=fake_connection,
        ),
        patch(
            "backend.app.services.rag.search_similar",
            return_value=weak_results,
        ),
    ):

        results = service.search(
            query="consulta sin evidencia",
        )

        print(
            "\nCASO 3 - SIN EVIDENCIA SUFICIENTEMENTE SIMILAR"
        )

        print(
            "Resultados:",
            results,
        )

        assert results == []

    # ========================================================
    # CASO 4
    # top_k y min_similarity son independientes
    # ========================================================

    fake_connection = MagicMock()

    with (
        patch(
            "backend.app.services.rag.get_connection",
            return_value=fake_connection,
        ),
        patch(
            "backend.app.services.rag.search_similar",
            return_value=FAKE_RESULTS,
        ) as search_mock,
    ):

        results = service.search(
            query="consulta de prueba",
            top_k=20,
            min_similarity=0.55,
        )

        assert (
            search_mock.call_args.kwargs[
                "top_k"
            ]
            == 20
        )

        assert len(results) == 2

        print(
            "\nCASO 4 - TOP_K INDEPENDIENTE DEL UMBRAL"
        )

        print(
            "top_k enviado al repositorio: 20"
        )

        print(
            "chunks conservados después del filtro:",
            len(results),
        )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "RESULTADO: OK"
    )

    print(
        "=" * 80
    )

    print(
        "\nEl RAG filtra evidencia débil sin "
        "confundir min_similarity con top_k."
    )


if __name__ == "__main__":
    main()