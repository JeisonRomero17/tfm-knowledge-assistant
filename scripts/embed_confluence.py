import json
from pathlib import Path

from backend.app.repositories.vector_repository import (
    get_connection,
    upsert_chunk,
    delete_chunks_by_source,
)

from backend.app.services.embedding_service import (
    EmbeddingService,
)

def load_chunks():
    input_file = (
        Path(__file__).resolve().parents[1]
        / "data"
        / "confluence"
        / "chunks.json"
    )

    with input_file.open(
        "r",
        encoding="utf-8",
    ) as file:
        return json.load(file)


def main():
    chunks = load_chunks()

    print(
        f"Chunks encontrados: "
        f"{len(chunks)}"
    )

    embedding_service = EmbeddingService()

    embeddings = (
        embedding_service.embed_chunks(
            chunks
        )
    )

    print(
        f"Embeddings generados: "
        f"{len(embeddings)}"
    )

    if len(embeddings) != len(chunks):
        raise RuntimeError(
            "La cantidad de embeddings generados "
            "no coincide con la cantidad de chunks."
        )

    if len(embeddings) > 0:
        print(
            f"Dimensión del embedding: "
            f"{len(embeddings[0])}"
        )

    connection = get_connection()

    try:
        delete_chunks_by_source(
            connection,
            "confluence",
        )

        for index, (
            chunk,
            embedding,
        ) in enumerate(
            zip(chunks, embeddings),
            start=1,
        ):
            upsert_chunk(
                connection,
                chunk,
                embedding,
            )

            print(
                f"[{index}/{len(chunks)}] "
                f"{chunk['chunk_id']}"
            )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    print("\n-----------------------------")
    print("INDEXACIÓN VECTORIAL COMPLETADA")
    print("-----------------------------")
    print(
        f"Chunks indexados: "
        f"{len(chunks)}"
    )


if __name__ == "__main__":
    main()