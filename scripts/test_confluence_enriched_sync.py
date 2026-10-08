from backend.app.connectors.confluence import (
    get_space,
    get_pages,
)

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)

from backend.app.repositories.vector_repository import (
    get_connection,
)


PAGE_ID = "6717441"


def main():

    print("=" * 80)
    print("TEST - SYNC ENRIQUECIDO DE UNA PÁGINA")
    print("=" * 80)

    # ============================================================
    # 1. Obtener página
    # ============================================================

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

    print()
    print("Página:", page["title"])
    print("Page ID:", PAGE_ID)

    # ============================================================
    # 2. Ejecutar sync real
    # ============================================================

    service = ConfluenceSyncService()

    result = service.sync_page(
        space=space,
        page=page,
        pages_by_id=pages_by_id,
    )

    print()
    print("RESULTADO DEL SYNC")
    print("-" * 80)
    print(result)

    assert result["status"] == "synced"

    # ============================================================
    # 3. Verificar persistencia
    # ============================================================

    connection = get_connection()

    try:

        result_db = connection.execute(
            """
            SELECT
                chunk_id,
                content_type,
                content_metadata,
                text
            FROM knowledge_chunks
            WHERE source = 'confluence'
              AND page_id = %(page_id)s
            ORDER BY chunk_id;
            """,
            {
                "page_id": PAGE_ID,
            },
        )

        rows = result_db.fetchall()

    finally:
        connection.close()

    print()
    print("CHUNKS PERSISTIDOS:", len(rows))

    counts = {}

    for (
        chunk_id,
        content_type,
        content_metadata,
        text,
    ) in rows:

        counts[content_type] = (
            counts.get(
                content_type,
                0,
            )
            + 1
        )

        print()
        print("-" * 80)
        print("ID:", chunk_id)
        print("Tipo:", content_type)
        print("Metadata:", content_metadata)
        print("Texto:", text[:250])

        if len(text) > 250:
            print("...")

    print()
    print("CHUNKS POR TIPO")
    print("-" * 80)

    for content_type, count in sorted(
        counts.items()
    ):
        print(
            f"{content_type}: {count}"
        )

    # ============================================================
    # 4. Validaciones
    # ============================================================

    assert len(rows) > 0

    assert counts.get(
        "page_text",
        0,
    ) > 0

    assert counts.get(
        "attachment_text",
        0,
    ) > 0

    assert counts.get(
        "visual_description",
        0,
    ) > 0

    assert len(rows) == result["chunk_count"]

    print()
    print("=" * 80)
    print("RESULTADO: OK")
    print(
        "El contenido enriquecido fue generado, embebido "
        "y persistido correctamente."
    )
    print("=" * 80)


if __name__ == "__main__":
    main()