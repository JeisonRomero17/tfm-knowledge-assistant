from backend.app.repositories.vector_repository import (
    get_connection,
)


PAGE_ID = "6717441"
ATTACHMENT_FILENAME = "prueba texto.txt"
EXPECTED_TEXT = "Cambio attachment TFM"


def main():

    print("=" * 80)
    print("TEST - CONTENIDO ACTUALIZADO DE ATTACHMENT")
    print("=" * 80)

    connection = get_connection()

    try:

        with connection.cursor() as cursor:

            cursor.execute(
                """
                SELECT
                    chunk_id,
                    page_id,
                    page_title,
                    content_type,
                    content_metadata,
                    text
                FROM public.knowledge_chunks
                WHERE source = 'confluence'
                  AND page_id = %s
                  AND content_metadata->>'attachment_filename' = %s
                ORDER BY chunk_index
                """,
                (
                    PAGE_ID,
                    ATTACHMENT_FILENAME,
                ),
            )

            rows = cursor.fetchall()

    finally:

        connection.close()

    print()
    print(
        "Chunks encontrados:",
        len(rows),
    )

    print()

    found_expected_text = False

    for index, row in enumerate(
        rows,
        start=1,
    ):

        (
            chunk_id,
            page_id,
            page_title,
            content_type,
            content_metadata,
            text,
        ) = row

        print("-" * 80)
        print(f"Chunk {index}")
        print("Chunk ID:", chunk_id)
        print("Page ID:", page_id)
        print("Página:", page_title)
        print("Tipo:", content_type)
        print(
            "Archivo:",
            content_metadata.get(
                "attachment_filename"
            ),
        )
        print()
        print("Texto:")
        print(text)

        if (
            EXPECTED_TEXT.lower()
            in text.lower()
        ):
            found_expected_text = True

    print()
    print("=" * 80)
    print("VALIDACIÓN")
    print("=" * 80)

    print(
        "Attachment encontrado:",
        len(rows) > 0,
    )

    print(
        "Texto actualizado encontrado:",
        found_expected_text,
    )

    assert len(rows) > 0
    assert found_expected_text

    print()
    print("RESULTADO: OK")


if __name__ == "__main__":
    main()