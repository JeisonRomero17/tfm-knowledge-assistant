from backend.app.repositories.vector_repository import (
    get_connection,
    search_similar,
)

from backend.app.services.embedding_service import (
    EmbeddingService,
)


QUERY = (
    "¿Cuáles son los montos que aparecen "
    "en la Hoja2 del archivo Excel?"
)


def main():

    print("=" * 80)
    print("DEBUG - SCORES RAG ENRIQUECIDO")
    print("=" * 80)

    embedding_service = EmbeddingService()

    query_embedding = (
        embedding_service.embed_query(
            QUERY
        )
    )

    connection = get_connection()

    try:

        results = search_similar(
            connection,
            query_embedding,
            top_k=20,
        )

    finally:

        connection.close()

    print()
    print("Pregunta:")
    print(QUERY)

    print()
    print("TOP 20 SIN FILTRO DE 0.55")
    print("=" * 80)

    for index, result in enumerate(
        results,
        start=1,
    ):

        metadata = (
            result.get(
                "content_metadata"
            )
            or {}
        )

        print()
        print("-" * 80)

        print(
            f"Posición: {index}"
        )

        print(
            "Similarity:",
            round(
                float(
                    result["similarity"]
                ),
                4,
            ),
        )

        print(
            "Página:",
            result.get(
                "page_title"
            ),
        )

        print(
            "Tipo:",
            result.get(
                "content_type"
            ),
        )

        print(
            "Archivo:",
            metadata.get(
                "attachment_filename"
            ),
        )

        print(
            "Hoja:",
            metadata.get(
                "sheet_name"
            ),
        )

        print(
            "Página PDF:",
            metadata.get(
                "page_number"
            ),
        )

        print(
            "Slide:",
            metadata.get(
                "slide_number"
            ),
        )

        text = (
            result.get("text")
            or ""
        )

        print(
            "Texto:",
            text[:250],
        )

    print()
    print("=" * 80)


if __name__ == "__main__":
    main()