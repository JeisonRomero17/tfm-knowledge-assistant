from backend.app.repositories.vector_repository import (
    get_connection,
    search_similar,
    search_by_metadata,
    search_page_neighbors,
)

from backend.app.services.embedding_service import (
    EmbeddingService,
)

from backend.app.services.document_reference_parser import (
    DocumentReferenceParser,
)

import logging
import time

logger = logging.getLogger(__name__)

DEFAULT_TOP_K = 5
DEFAULT_MIN_SIMILARITY = 0.50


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
        rag_start = time.perf_counter()
        embedding_start = time.perf_counter()
        logger.warning(
            "[RAG PERF] Query recibida: %r | Caracteres: %d",
            query,
            len(query),
        )
        
        query_embedding = (
            self.embedding_service.embed_query(
                query
            )
        )

        logger.warning(
            "[RAG PERF] Embedding: %.3fs",
            time.perf_counter() - embedding_start,
        )

        connection_start = time.perf_counter()

        connection = get_connection()

        logger.warning(
            "[RAG PERF] Conexion PostgreSQL: %.3fs",
            time.perf_counter() - connection_start,
        )
        
        try:
            search_start = time.perf_counter()

            semantic_results = search_similar(
                connection,
                query_embedding,
                top_k=top_k,
                domain=domain,
            )

            logger.warning(
                "[RAG PERF] Busqueda vectorial: %.3fs",
                time.perf_counter() - search_start,
            )

            logger.warning(
                "[RAG DIAG] domain=%s top_k=%s min_similarity=%s candidatos=%s",
                domain,
                top_k,
                min_similarity,
                [
                    {
                        "chunk_id": item.get("chunk_id"),
                        "domain": item.get("domain"),
                        "page_title": item.get("page_title"),
                        "similarity": item.get("similarity"),
                    }
                    for item in semantic_results
                ],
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
            
            neighbor_seed_ids = [
                result["chunk_id"]
                for result in semantic_results
                if result.get("source") == "confluence"
                and result.get("content_type") == "page_text"
                and result.get("page_id") is not None
            ]

            neighbor_results = search_page_neighbors(
                connection,
                neighbor_seed_ids,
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

        for result in neighbor_results:
            chunk_id = result["chunk_id"]

            if chunk_id not in merged:
                result["retrieval_method"] = (
                    "neighbor_context"
                )
                merged[chunk_id] = result

        logger.warning(
            "[RAG DIAG] aceptados=%d metadata=%d vecinos=%d finales=%d ids=%s",
            len(semantic_results),
            len(metadata_results),
            len(neighbor_results),
            len(merged),
            list(merged),
        )

        logger.warning(
            "[RAG PERF] Tiempo total: %.3fs",
            time.perf_counter() - rag_start,
        )
        
        return list(
            merged.values()
        )