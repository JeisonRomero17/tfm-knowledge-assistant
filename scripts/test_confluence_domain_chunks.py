from backend.app.connectors.confluence import (
    get_space,
    get_pages,
)

from backend.app.services.confluence_document_service import (
    build_document,
)

from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
)

from backend.app.services.chunker import (
    chunk_document,
    chunk_attachment_unit,
)


TEST_PAGES = {
    "Atlas - Arquitectura": "atlas",
    "Boreal - Arquitectura": "boreal",
    "Cobalto - Arquitectura": "cobalto",
    "Estándares de desarrollo": None,
    "TFM - Prueba de contenido enriquecido": None,
}


def main():

    print("=" * 80)
    print("TEST - PROPAGACIÓN DE DOMAIN A CHUNKS")
    print("=" * 80)

    space = get_space()

    pages = get_pages(
        space["id"]
    )

    pages_by_id = {
        str(page["id"]): page
        for page in pages
    }

    confluence_projects = (
        ProjectCatalogService()
        ._discover_confluence_projects()
    )

    print()
    print("PROYECTOS DESCUBIERTOS:")
    print(
        sorted(
            confluence_projects.keys()
        )
    )

    print()
    print("=" * 80)
    print("PAGE TEXT")
    print("=" * 80)

    tested_pages = 0

    for page in pages:

        title = page.get("title")

        if title not in TEST_PAGES:
            continue

        expected_domain = TEST_PAGES[
            title
        ]

        document = build_document(
            space=space,
            page=page,
            pages_by_id=pages_by_id,
            confluence_projects=confluence_projects,
        )

        chunks = chunk_document(
            document
        )

        print()
        print("Página:", title)
        print(
            "Document domain:",
            document.get("domain"),
        )
        print(
            "Esperado:",
            expected_domain,
        )
        print(
            "Chunks:",
            len(chunks),
        )

        assert (
            document.get("domain")
            == expected_domain
        )

        for chunk in chunks:

            assert (
                chunk.get("domain")
                == expected_domain
            )

        if chunks:
            print(
                "Chunk domain:",
                chunks[0].get(
                    "domain"
                ),
            )

        print("VALIDACIÓN: OK")

        tested_pages += 1

    assert (
        tested_pages
        == len(TEST_PAGES)
    )

    # ============================================================
    # Attachment ficticio
    # ============================================================

    print()
    print("=" * 80)
    print("ATTACHMENT TEXT")
    print("=" * 80)

    atlas_page = next(
        page
        for page in pages
        if page.get("title")
        == "Atlas - Arquitectura"
    )

    atlas_document = build_document(
        space=space,
        page=atlas_page,
        pages_by_id=pages_by_id,
        confluence_projects=confluence_projects,
    )

    fake_attachment = {
        "id": "att-test-domain",
        "title": "arquitectura-prueba.txt",
        "media_type": "text/plain",
    }

    fake_unit = {
        "text": (
            "Contenido ficticio utilizado únicamente "
            "para validar la propagación del dominio."
        ),
        "metadata": {
            "content_type": "attachment_text",
        },
    }

    attachment_chunks = (
        chunk_attachment_unit(
            document=atlas_document,
            attachment=fake_attachment,
            unit=fake_unit,
            unit_index=1,
        )
    )

    assert attachment_chunks

    print(
        "Document domain:",
        atlas_document.get("domain"),
    )

    print(
        "Attachment chunk domain:",
        attachment_chunks[0].get(
            "domain"
        ),
    )

    print(
        "Content type:",
        attachment_chunks[0].get(
            "content_type"
        ),
    )

    assert (
        atlas_document.get("domain")
        == "atlas"
    )

    assert all(
        chunk.get("domain")
        == "atlas"
        for chunk in attachment_chunks
    )

    print("VALIDACIÓN ATTACHMENT: OK")

    print()
    print("=" * 80)
    print("RESULTADO: OK")
    print("=" * 80)


if __name__ == "__main__":
    main()