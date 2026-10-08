import json
from pathlib import Path

from backend.app.connectors.confluence import (
    get_space,
    get_pages,
)

from backend.app.services.confluence_document_service import (
    build_document,
)


def load_confluence_documents():
    space = get_space()

    print(
        f"Espacio: {space['name']} "
        f"({space['key']})"
    )

    pages = get_pages(space["id"])
    
    print(
        f"Páginas descubiertas: {len(pages)}"
    )

    pages_by_id = {
        str(page["id"]): page
        for page in pages
    }

    documents = []

    for index, page in enumerate(
        pages,
        start=1,
    ):
        document = build_document(
            space,
            page,
            pages_by_id,
        )

        documents.append(document)

        print(
            f"[{index}/{len(pages)}] "
            f"{document['path']}"
        )

    return documents

def save_documents(documents):
    """
    Guarda los documentos normalizados obtenidos desde
    Confluence para inspección y procesamiento posterior.
    """

    output_dir = (
        Path(__file__).resolve().parents[1]
        / "data"
        / "confluence"
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_file = (
        output_dir
        / "documents.json"
    )

    with output_file.open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            documents,
            file,
            ensure_ascii=False,
            indent=2,
        )

    return output_file

if __name__ == "__main__":
    documents = load_confluence_documents()

    output_file = save_documents(
        documents
    )

    print("\n-----------------------------")
    print("INGESTA COMPLETADA")
    print("-----------------------------")
    print(
        f"Documentos generados: "
        f"{len(documents)}"
    )
    print(
        f"Archivo generado: "
        f"{output_file}"
    )