from backend.app.connectors.confluence import (
    download_attachment,
    get_page_attachments,
    get_page_by_title,
    get_space,
)

from backend.app.services.attachment_extraction_service import (
    AttachmentExtractionService,
    UnsupportedAttachmentTypeError,
)


PAGE_TITLE = "TFM - Prueba de contenido enriquecido"


def main():

    print(
        "\n"
        + "=" * 80
    )
    print(
        "TEST CONFLUENCE - "
        "EXTRACCIÓN DE ATTACHMENTS"
    )
    print("=" * 80)

    space = get_space()

    page = get_page_by_title(
        space["id"],
        PAGE_TITLE,
    )

    attachments = get_page_attachments(
        page["id"]
    )

    extractor = (
        AttachmentExtractionService()
    )

    extracted_files = 0
    unsupported_files = 0

    for attachment in attachments:

        attachment_id = attachment["id"]
        filename = attachment["title"]
        media_type = attachment.get(
            "mediaType"
        )

        print(
            "\n"
            + "-" * 70
        )
        print("Archivo:", filename)
        print("Media type:", media_type)

        content = download_attachment(
            attachment_id
        )

        try:
            units = extractor.extract(
                content=content,
                media_type=media_type,
                filename=filename,
            )

        except UnsupportedAttachmentTypeError:
            print(
                "EXTRACCIÓN: NO APLICA "
                "(tipo no textual)"
            )

            unsupported_files += 1
            continue

        print(
            "Unidades extraídas:",
            len(units),
        )

        for index, unit in enumerate(
            units,
            start=1,
        ):
            print(
                f"\n  Unidad {index}"
            )

            print(
                "  Metadata:",
                unit["metadata"],
            )

            preview = (
                unit["text"][:500]
                .replace(
                    "\n",
                    " ",
                )
            )

            print(
                "  Texto:",
                preview,
            )

        extracted_files += 1

        print(
            "\nEXTRACCIÓN: OK"
        )

    print(
        "\n"
        + "=" * 80
    )
    print("RESUMEN")
    print("=" * 80)

    print(
        "Attachments:",
        len(attachments),
    )

    print(
        "Archivos con extracción textual:",
        extracted_files,
    )

    print(
        "Tipos no procesados todavía:",
        unsupported_files,
    )

    assert extracted_files == 5
    assert unsupported_files == 1

    print(
        "\nRESULTADO: OK"
    )


if __name__ == "__main__":
    main()