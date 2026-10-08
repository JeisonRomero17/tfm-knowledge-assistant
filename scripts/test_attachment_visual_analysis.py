from backend.app.connectors.confluence import (
    download_attachment,
    get_page_attachments,
)
from backend.app.services.attachment_visual_service import (
    AttachmentVisualService,
)
from backend.app.services.image_analysis_service import (
    ImageAnalysisService,
)
from backend.app.services.image_normalization_service import (
    ImageNormalizationService,
)


PAGE_ID = "6717441"

SUPPORTED_ATTACHMENTS = {
    ".pdf",
    ".docx",
    ".xlsx",
    ".pptx",
}


def is_supported_attachment(
    filename: str,
) -> bool:

    lower_filename = filename.lower()

    return any(
        lower_filename.endswith(extension)
        for extension in SUPPORTED_ATTACHMENTS
    )


def main():

    print("=" * 80)
    print(
        "TEST - ANALISIS VISUAL DE ATTACHMENTS"
    )
    print("=" * 80)

    visual_service = (
        AttachmentVisualService()
    )

    normalizer = (
        ImageNormalizationService()
    )

    analyzer = (
        ImageAnalysisService()
    )

    attachments = get_page_attachments(
        PAGE_ID
    )

    attachments = [
        attachment
        for attachment in attachments
        if is_supported_attachment(
            attachment["title"]
        )
    ]

    total_visuals = 0
    total_analyzed = 0

    for attachment in attachments:

        filename = attachment["title"]

        print()
        print("-" * 80)
        print(
            "Archivo:",
            filename,
        )

        content = download_attachment(
            attachment["id"]
        )

        visuals = visual_service.discover(
            content=content,
            filename=filename,
        )

        print(
            "Visuales encontrados:",
            len(visuals),
        )

        total_visuals += len(visuals)

        for visual_index, visual in enumerate(
            visuals,
            start=1,
        ):

            print()
            print(
                f"  Visual {visual_index}"
            )

            print(
                "    Ubicación:",
                visual["location"],
            )

            print(
                "    Media type original:",
                visual["media_type"],
            )

            print(
                "    Bytes originales:",
                len(visual["bytes"]),
            )

            (
                normalized_content,
                normalized_media_type,
            ) = normalizer.normalize(
                content=visual["bytes"],
                media_type=visual["media_type"],
            )

            print(
                "    Media type normalizado:",
                normalized_media_type,
            )

            print(
                "    Bytes normalizados:",
                len(normalized_content),
            )

            result = analyzer.analyze(
                content=normalized_content,
                media_type=normalized_media_type,
                filename=filename,
            )

            assert result["text"].strip()

            assert (
                result["metadata"][
                    "analysis_type"
                ]
                == "visual_description"
            )

            total_analyzed += 1

            print()
            print("    DESCRIPCIÓN:")
            print()
            print(result["text"])

    print()
    print("=" * 80)
    print("RESUMEN")
    print("=" * 80)

    print(
        "Total de visuales encontrados:",
        total_visuals,
    )

    print(
        "Total de visuales analizados:",
        total_analyzed,
    )

    assert total_visuals > 0

    assert (
        total_analyzed
        == total_visuals
    )

    print()
    print("RESULTADO: OK")


if __name__ == "__main__":
    main()