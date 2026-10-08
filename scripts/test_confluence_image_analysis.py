from backend.app.connectors.confluence import (
    download_attachment,
    get_page_attachments,
    get_page_by_title,
    get_space,
)

from backend.app.services.image_analysis_service import (
    ImageAnalysisService,
)


PAGE_TITLE = (
    "TFM - Prueba de contenido enriquecido"
)


def main():

    print(
        "\n"
        + "=" * 80
    )
    print(
        "TEST CONFLUENCE - "
        "ANÁLISIS DE IMAGEN"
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

    images = [
        attachment
        for attachment in attachments
        if (
            attachment.get(
                "mediaType",
                "",
            ).startswith("image/")
        )
    ]

    print(
        "\nImágenes encontradas:",
        len(images),
    )

    assert images, (
        "No se encontraron imágenes."
    )

    analyzer = ImageAnalysisService()

    for image in images:

        filename = image["title"]
        media_type = image["mediaType"]

        print(
            "\n"
            + "-" * 70
        )

        print(
            "Imagen:",
            filename,
        )

        print(
            "Media type:",
            media_type,
        )

        content = download_attachment(
            image["id"]
        )

        print(
            "Bytes:",
            len(content),
        )

        result = analyzer.analyze(
            content=content,
            media_type=media_type,
            filename=filename,
        )

        print(
            "\nDESCRIPCIÓN GENERADA:"
        )

        print(
            result["text"]
        )

        print(
            "\nMETADATA:"
        )

        print(
            result["metadata"]
        )

        assert result["text"].strip(), (
            "El modelo devolvió una "
            "descripción vacía."
        )

        assert (
            result["metadata"][
                "analysis_type"
            ]
            == "visual_description"
        )

        print(
            "\nANÁLISIS: OK"
        )

    print(
        "\n"
        + "=" * 80
    )

    print("RESULTADO: OK")

    print(
        "Las imágenes pueden convertirse "
        "en representación textual para RAG."
    )


if __name__ == "__main__":
    main()