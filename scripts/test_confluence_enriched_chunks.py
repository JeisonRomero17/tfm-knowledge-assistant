from backend.app.connectors.confluence import (
    get_space,
    get_pages,
)

from backend.app.services.confluence_document_service import (
    build_document,
)

from backend.app.services.confluence_content_service import (
    ConfluenceContentService,
)


PAGE_ID = "6717441"


def main():

    print("=" * 80)
    print(
        "TEST - CHUNKS ENRIQUECIDOS DE CONFLUENCE"
    )
    print("=" * 80)

    space = get_space()

    pages = get_pages(
        space["id"]
    )

    pages_by_id = {
        str(page["id"]): page
        for page in pages
    }

    page = pages_by_id.get(
        PAGE_ID
    )

    assert page is not None, (
        f"No se encontró la página {PAGE_ID}"
    )

    document = build_document(
        space=space,
        page=page,
        pages_by_id=pages_by_id,
    )

    service = (
        ConfluenceContentService()
    )

    chunks = service.build_chunks(
        document
    )

    print()
    print("Página:", document["page_title"])
    print("Page ID:", document["page_id"])
    print("Chunks totales:", len(chunks))

    counts = {}

    for chunk in chunks:

        content_type = chunk[
            "content_type"
        ]

        counts[content_type] = (
            counts.get(
                content_type,
                0,
            )
            + 1
        )

    print()
    print("CHUNKS POR TIPO")
    print("-" * 80)

    for content_type, count in sorted(
        counts.items()
    ):
        print(
            f"{content_type}: {count}"
        )

    print()
    print("=" * 80)
    print("DETALLE")
    print("=" * 80)

    for index, chunk in enumerate(
        chunks,
        start=1,
    ):

        print()
        print("-" * 80)
        print(f"Chunk {index}")
        print(
            "ID:",
            chunk["chunk_id"],
        )
        print(
            "Tipo:",
            chunk["content_type"],
        )
        print(
            "Metadata:",
            chunk["content_metadata"],
        )

        text = chunk["text"]

        print(
            "Texto:",
            text[:500],
        )

        if len(text) > 500:
            print("...")

    assert chunks

    assert any(
        chunk["content_type"]
        == "page_text"
        for chunk in chunks
    )

    assert any(
        chunk["content_type"]
        == "attachment_text"
        for chunk in chunks
    )

    assert any(
        chunk["content_type"]
        == "visual_description"
        for chunk in chunks
    )

    print()
    print("=" * 80)
    print("RESULTADO: OK")
    print("=" * 80)


if __name__ == "__main__":
    main()