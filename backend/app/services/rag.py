from backend.app.repositories.vector_repository import (
    get_connection,
    search_similar,
    search_by_metadata,
)

from backend.app.services.embedding_service import (
    EmbeddingService,
)

from backend.app.services.document_reference_parser import (
    DocumentReferenceParser,
)


DEFAULT_TOP_K = 5
DEFAULT_MIN_SIMILARITY = 0.55


class RAGService:

    def __init__(self):
        self.embedding_service = (
            EmbeddingService()
        )

        self.reference_parser = (
            DocumentReferenceParser()
        )

    def search(
        self,
        query: str,
        top_k: int = DEFAULT_TOP_K,
        min_similarity: float = DEFAULT_MIN_SIMILARITY,
        domain: str | None = None,
    ):
        """
        Recupera evidencia documental relevante mediante
        dos mecanismos complementarios:

        1. Recuperación semántica con BGE-M3 + pgvector.
        2. Recuperación estructurada cuando la consulta
           contiene referencias documentales explícitas.

        Los resultados se combinan y deduplican por chunk_id.
        """

        # ========================================================
        # 1. Recuperación semántica
        # ========================================================

        query_embedding = (
            self.embedding_service.embed_query(
                query
            )
        )

        connection = get_connection()

        try:

            semantic_results = search_similar(
                connection,
                query_embedding,
                top_k=top_k,
                domain=domain,
            )

            semantic_results = [
                result
                for result in semantic_results
                if float(
                    result["similarity"]
                ) >= min_similarity
            ]

            # ====================================================
            # 2. Recuperación estructurada por metadata
            # ====================================================

            reference = (
                self.reference_parser.parse(
                    query
                )
            )

            metadata_results = []

            if reference.has_filters():

                metadata_results = (
                    search_by_metadata(
                        connection,
                        attachment_filename=(
                            reference.attachment_filename
                        ),
                        sheet_name=(
                            reference.sheet_name
                        ),
                        page_number=(
                            reference.page_number
                        ),
                        slide_number=(
                            reference.slide_number
                        ),
                        domain=domain,
                        limit=20,
                    )
                )

        finally:

            connection.close()

        # ========================================================
        # 3. Merge + deduplicación
        # ========================================================

        merged = {}

        # Primero preservamos el ranking semántico.
        for result in semantic_results:

            result["retrieval_method"] = (
                "semantic"
            )

            merged[
                result["chunk_id"]
            ] = result

        # Una coincidencia explícita de metadata se conserva
        # aunque no supere el threshold semántico.
        for result in metadata_results:

            chunk_id = result["chunk_id"]

            if chunk_id in merged:

                merged[
                    chunk_id
                ][
                    "retrieval_method"
                ] = "semantic+metadata"

            else:

                result[
                    "retrieval_method"
                ] = "metadata"

                merged[
                    chunk_id
                ] = result

        return list(
            merged.values()
        )