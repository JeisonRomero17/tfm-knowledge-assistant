from io import BytesIO

import pymupdf
from docx import Document
from openpyxl import load_workbook
from pptx import Presentation


REL_NS = (
    "http://schemas.openxmlformats.org/"
    "officeDocument/2006/relationships"
)


class AttachmentVisualService:

    def discover(
        self,
        content: bytes,
        filename: str,
    ) -> list[dict]:

        lower_filename = filename.lower()

        if lower_filename.endswith(".pdf"):
            return self._discover_pdf_images(content)

        if lower_filename.endswith(".docx"):
            return self._discover_docx_images(content)

        if lower_filename.endswith(".pptx"):
            return self._discover_pptx_images(content)

        if lower_filename.endswith(".xlsx"):
            return self._discover_xlsx_images(content)

        return []

    def _discover_pdf_images(
        self,
        content: bytes,
    ) -> list[dict]:

        results = []

        document = pymupdf.open(
            stream=content,
            filetype="pdf",
        )

        try:
            for page_number, page in enumerate(
                document,
                start=1,
            ):
                images = page.get_images(
                    full=True
                )

                for image_index, image in enumerate(
                    images,
                    start=1,
                ):
                    xref = image[0]

                    extracted = (
                        document.extract_image(xref)
                    )

                    extension = (
                        extracted["ext"].lower()
                    )

                    results.append(
                        {
                            "location": {
                                "page_number": page_number,
                                "image_index": image_index,
                            },
                            "bytes": extracted["image"],
                            "extension": extension,
                            "media_type": (
                                self._media_type_from_extension(
                                    extension
                                )
                            ),
                        }
                    )

        finally:
            document.close()

        return results

    def _discover_docx_images(
        self,
        content: bytes,
    ) -> list[dict]:

        results = []

        document = Document(
            BytesIO(content)
        )

        image_index = 0

        for relationship in (
            document.part.rels.values()
        ):
            if "image" not in relationship.reltype:
                continue

            image_index += 1

            image_part = relationship.target_part

            media_type = image_part.content_type

            results.append(
                {
                    "location": {
                        "image_index": image_index,
                    },
                    "bytes": image_part.blob,
                    "media_type": media_type,
                    "extension": (
                        self._extension_from_media_type(
                            media_type
                        )
                    ),
                }
            )

        return results

    def _discover_pptx_images(
        self,
        content: bytes,
    ) -> list[dict]:

        results = []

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
                if shape.shape_type != 13:
                    continue

                # Imagen estándar
                try:
                    image = shape.image

                    results.append(
                        {
                            "location": {
                                "slide_number": slide_number,
                                "shape_index": shape_index,
                            },
                            "bytes": image.blob,
                            "extension": image.ext,
                            "media_type": image.content_type,
                        }
                    )

                    continue

                except ValueError:
                    pass

                # SVG mediante svgBlip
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

                    results.append(
                        {
                            "location": {
                                "slide_number": slide_number,
                                "shape_index": shape_index,
                            },
                            "bytes": image_part.blob,
                            "extension": "svg",
                            "media_type": "image/svg+xml",
                        }
                    )

        return results

    def _discover_xlsx_images(
        self,
        content: bytes,
    ) -> list[dict]:

        results = []

        workbook = load_workbook(
            BytesIO(content),
            data_only=True,
        )

        try:
            for worksheet in workbook.worksheets:

                images = getattr(
                    worksheet,
                    "_images",
                    [],
                )

                for image_index, image in enumerate(
                    images,
                    start=1,
                ):
                    image_bytes = image._data()

                    extension = (
                        image.format.lower()
                        if image.format
                        else None
                    )

                    results.append(
                        {
                            "location": {
                                "sheet_name": worksheet.title,
                                "image_index": image_index,
                            },
                            "bytes": image_bytes,
                            "extension": extension,
                            "media_type": (
                                self._media_type_from_extension(
                                    extension
                                )
                            ),
                        }
                    )

        finally:
            workbook.close()

        return results

    @staticmethod
    def _media_type_from_extension(
        extension: str | None,
    ) -> str | None:

        mapping = {
            "png": "image/png",
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "webp": "image/webp",
            "gif": "image/gif",
            "svg": "image/svg+xml",
        }

        if not extension:
            return None

        return mapping.get(
            extension.lower()
        )

    @staticmethod
    def _extension_from_media_type(
        media_type: str | None,
    ) -> str | None:

        mapping = {
            "image/png": "png",
            "image/jpeg": "jpg",
            "image/webp": "webp",
            "image/gif": "gif",
            "image/svg+xml": "svg",
        }

        if not media_type:
            return None

        return mapping.get(
            media_type.lower()
        )