import json
from pathlib import Path

from backend.app.services.indexing_policy import (
    is_indexable,
)

from backend.app.services.chunker import (
    chunk_document,
)


BASE_DIR = (
    Path(__file__)
    .resolve()
    .parents[1]
)

DOCUMENTS_FILE = (
    BASE_DIR
    / "data"
    / "confluence"
    / "documents.json"
)

CHUNKS_FILE = (
    BASE_DIR
    / "data"
    / "confluence"
    / "chunks.json"
)


def load_documents():
    with DOCUMENTS_FILE.open(
        "r",
        encoding="utf-8",
    ) as file:
        return json.load(file)


def save_chunks(chunks):
    with CHUNKS_FILE.open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            chunks,
            file,
            ensure_ascii=False,
            indent=2,
        )


def main():
    documents = load_documents()

    indexable_documents = [
        document
        for document in documents
        if is_indexable(document)
    ]

    chunks = []

    for document in indexable_documents:
        document_chunks = chunk_document(
            document
        )

        chunks.extend(
            document_chunks
        )

        print(
            f"{document['page_title']}: "
            f"{len(document_chunks)} chunks"
        )

    save_chunks(chunks)

    print("\n-----------------------------")
    print("CHUNKING COMPLETADO")
    print("-----------------------------")
    print(
        f"Documentos descubiertos: "
        f"{len(documents)}"
    )
    print(
        f"Documentos indexables: "
        f"{len(indexable_documents)}"
    )
    print(
        f"Chunks generados: "
        f"{len(chunks)}"
    )
    print(
        f"Archivo generado: "
        f"{CHUNKS_FILE}"
    )


if __name__ == "__main__":
    main()