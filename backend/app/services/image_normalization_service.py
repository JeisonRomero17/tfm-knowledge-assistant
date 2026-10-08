from io import BytesIO

import pymupdf
from PIL import Image


class ImageNormalizationService:

    SUPPORTED_MEDIA_TYPES = {
        "image/png",
        "image/jpeg",
        "image/webp",
        "image/gif",
    }

    def normalize(
        self,
        content: bytes,
        media_type: str,
    ) -> tuple[bytes, str]:

        # Formatos que pueden utilizarse directamente.
        if media_type in self.SUPPORTED_MEDIA_TYPES:
            return content, media_type

        # SVG -> PNG mediante PyMuPDF.
        if media_type == "image/svg+xml":
            return self._svg_to_png(content)

        # Otros formatos raster que Pillow pueda interpretar.
        return self._raster_to_png(content)

    def _svg_to_png(
        self,
        content: bytes,
    ) -> tuple[bytes, str]:

        document = pymupdf.open(
            stream=content,
            filetype="svg",
        )

        try:
            page = document[0]

            pixmap = page.get_pixmap(
                matrix=pymupdf.Matrix(2, 2),
                alpha=False,
            )

            png_content = pixmap.tobytes(
                "png"
            )

        finally:
            document.close()

        return (
            png_content,
            "image/png",
        )

    def _raster_to_png(
        self,
        content: bytes,
    ) -> tuple[bytes, str]:

        image = Image.open(
            BytesIO(content)
        )

        try:
            if image.mode not in {
                "RGB",
                "RGBA",
            }:
                image = image.convert("RGB")

            output = BytesIO()

            image.save(
                output,
                format="PNG",
            )

            return (
                output.getvalue(),
                "image/png",
            )

        finally:
            image.close()