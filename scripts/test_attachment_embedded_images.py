from backend.app.services.attachment_visual_service import (
    AttachmentVisualService,
)

from backend.app.connectors.confluence import (
    download_attachment,
    get_page_attachments,
    get_page_by_title,
    get_space,
)


PAGE_TITLE = "TFM - Prueba de contenido enriquecido"




def main():

    print(
        "\n"
        + "=" * 80
    )
    print(
        "TEST - DESCUBRIMIENTO DE "
        "IMÁGENES DENTRO DE ATTACHMENTS"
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

    total_images = 0

    visual_service = AttachmentVisualService()

    for attachment in attachments:

        filename = attachment["title"]
        media_type = attachment.get(
            "mediaType",
            "",
        )

        if not filename.lower().endswith(
            (
                ".pdf",
                ".docx",
                ".pptx",
                ".xlsx",
            )
        ):
            continue

        print(
            "\n"
            + "-" * 70
        )
        print("Archivo:", filename)
        print("Media type:", media_type)

        content = download_attachment(
            attachment["id"]
        )

        images = visual_service.discover(
            content=content,
            filename=filename,
        )

        print(
            "Imágenes internas encontradas:",
            len(images),
        )

        for index, image in enumerate(
            images,
            start=1,
        ):
            print(
                f"  Imagen {index}:"
            )

            print(
                "    Ubicación:",
                image["location"],
            )

            print(
                "    Bytes:",
                len(image["bytes"]),
            )

            if image.get("media_type"):
                print(
                    "    Media type:",
                    image["media_type"],
                )

            if image.get("extension"):
                print(
                    "    Extensión:",
                    image["extension"],
                )

        total_images += len(images)

    print(
        "\n"
        + "=" * 80
    )
    print("RESUMEN")
    print("=" * 80)

    print(
        "Total de imágenes internas:",
        total_images,
    )

    assert total_images > 0, (
        "No se detectaron imágenes "
        "dentro de los attachments."
    )

    print("\nRESULTADO: OK")


if __name__ == "__main__":
    main()