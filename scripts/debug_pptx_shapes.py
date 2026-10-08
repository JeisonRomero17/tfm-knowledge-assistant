from io import BytesIO

from pptx import Presentation

from backend.app.connectors.confluence import (
    download_attachment,
    get_page_attachments,
    get_page_by_title,
    get_space,
)


PAGE_TITLE = "TFM - Prueba de contenido enriquecido"


def main():

    space = get_space()

    page = get_page_by_title(
        space["id"],
        PAGE_TITLE,
    )

    attachments = get_page_attachments(
        page["id"]
    )

    pptx_attachment = next(
        attachment
        for attachment in attachments
        if attachment["title"]
        .lower()
        .endswith(".pptx")
    )

    content = download_attachment(
        pptx_attachment["id"]
    )

    presentation = Presentation(
        BytesIO(content)
    )

    print("=" * 80)
    print("DEBUG PPTX - SHAPES")
    print("=" * 80)

    for slide_number, slide in enumerate(
        presentation.slides,
        start=1,
    ):

        print(
            f"\nSLIDE {slide_number}"
        )
        print("-" * 70)

        for shape_index, shape in enumerate(
            slide.shapes,
            start=1,
        ):

            print(
                f"\nShape {shape_index}"
            )

            print(
                "  shape_type:",
                shape.shape_type,
            )

            print(
                "  class:",
                type(shape).__name__,
            )

            print(
                "  name:",
                shape.name,
            )

            print(
                "  has_text_frame:",
                getattr(
                    shape,
                    "has_text_frame",
                    False,
                ),
            )

            if hasattr(shape, "text"):
                text = shape.text.strip()

                if text:
                    print(
                        "  text:",
                        repr(text[:200]),
                    )

            if shape.shape_type == 13:

                try:
                    image = shape.image

                    print(
                        "  image: EMBEDDED"
                    )

                    print(
                        "  content_type:",
                        image.content_type,
                    )

                    print(
                        "  extension:",
                        image.ext,
                    )

                    print(
                        "  bytes:",
                        len(image.blob),
                    )

                except Exception as exc:

                    print(
                        "  image: NO ACCESIBLE"
                    )

                    print(
                        "  error:",
                        repr(exc),
                    )

                    print(
                        "  XML:"
                    )

                    print(
                        shape._element.xml
                    )

    print(
        "\n"
        + "=" * 80
    )
    print("FIN DEBUG")
    print("=" * 80)


if __name__ == "__main__":
    main()