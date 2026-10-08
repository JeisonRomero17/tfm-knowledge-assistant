from io import BytesIO

from pptx import Presentation

from backend.app.connectors.confluence import (
    download_attachment,
    get_page_attachments,
)
from backend.app.services.image_normalization_service import (
    ImageNormalizationService,
)


PAGE_ID = "6717441"

REL_NS = (
    "http://schemas.openxmlformats.org/"
    "officeDocument/2006/relationships"
)


def extract_svg_from_pptx(content: bytes):
    presentation = Presentation(
        BytesIO(content)
    )

    for slide_number, slide in enumerate(
        presentation.slides,
        start=1,
    ):
        for shape_index, shape in enumerate(
            slide.shapes,
            start=1,
        ):
            svg_blips = shape._element.xpath(
                ".//*[local-name()='svgBlip']"
            )

            for svg_blip in svg_blips:
                rel_id = svg_blip.get(
                    f"{{{REL_NS}}}embed"
                )

                if not rel_id:
                    continue

                relationship = (
                    slide.part.rels[rel_id]
                )

                image_part = (
                    relationship.target_part
                )

                return {
                    "content": image_part.blob,
                    "media_type": "image/svg+xml",
                    "slide_number": slide_number,
                    "shape_index": shape_index,
                }

    return None


def main():
    print("=" * 80)
    print("TEST - IMAGE NORMALIZATION SERVICE")
    print("=" * 80)

    # ---------------------------------------------------------
    # 1. Obtener los attachments de la página de prueba
    # ---------------------------------------------------------

    attachments = get_page_attachments(
        PAGE_ID
    )

    # ---------------------------------------------------------
    # 2. Buscar el archivo PowerPoint
    # ---------------------------------------------------------

    pptx_attachment = next(
        attachment
        for attachment in attachments
        if attachment["title"].lower().endswith(
            ".pptx"
        )
    )

    print()
    print(
        "PPTX:",
        pptx_attachment["title"],
    )

    # ---------------------------------------------------------
    # 3. Descargar el PowerPoint desde Confluence
    # ---------------------------------------------------------

    pptx_content = download_attachment(
        pptx_attachment["id"]
    )

    # ---------------------------------------------------------
    # 4. Extraer el SVG embebido
    # ---------------------------------------------------------

    visual = extract_svg_from_pptx(
        pptx_content
    )

    assert visual is not None, (
        "No se encontró ningún SVG "
        "dentro del PPTX."
    )

    print(
        "SVG encontrado en slide:",
        visual["slide_number"],
    )

    print(
        "Shape:",
        visual["shape_index"],
    )

    print(
        "Media type original:",
        visual["media_type"],
    )

    print(
        "Bytes originales:",
        len(visual["content"]),
    )

    # ---------------------------------------------------------
    # 5. Ejecutar el servicio real de normalización
    # ---------------------------------------------------------

    normalizer = ImageNormalizationService()

    (
        normalized_content,
        normalized_media_type,
    ) = normalizer.normalize(
        visual["content"],
        visual["media_type"],
    )

    # ---------------------------------------------------------
    # 6. Mostrar resultado
    # ---------------------------------------------------------

    print()
    print(
        "Media type normalizado:",
        normalized_media_type,
    )

    print(
        "Bytes normalizados:",
        len(normalized_content),
    )

    # ---------------------------------------------------------
    # 7. Validaciones
    # ---------------------------------------------------------

    assert (
        visual["media_type"]
        == "image/svg+xml"
    )

    assert (
        normalized_media_type
        == "image/png"
    )

    assert len(normalized_content) > 0

    assert normalized_content.startswith(
        b"\x89PNG\r\n\x1a\n"
    )

    print()
    print("Validaciones:")
    print("  [OK] SVG detectado")
    print(
        "  [OK] ImageNormalizationService ejecutado"
    )
    print("  [OK] SVG convertido a PNG")
    print("  [OK] Firma PNG válida")

    print()
    print("RESULTADO: OK")


if __name__ == "__main__":
    main()