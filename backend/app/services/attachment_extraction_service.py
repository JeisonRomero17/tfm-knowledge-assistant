from io import BytesIO
from typing import Any

from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader
from pptx import Presentation


TEXT_PLAIN = "text/plain"
PDF = "application/pdf"

DOCX = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)

XLSX = (
    "application/vnd.openxmlformats-officedocument."
    "spreadsheetml.sheet"
)

PPTX = (
    "application/vnd.openxmlformats-officedocument."
    "presentationml.presentation"
)


class UnsupportedAttachmentTypeError(ValueError):
    pass


class AttachmentExtractionService:

    def extract(
        self,
        content: bytes,
        media_type: str,
        filename: str,
    ) -> list[dict[str, Any]]:

        if media_type == TEXT_PLAIN:
            return self._extract_txt(
                content
            )

        if media_type == PDF:
            return self._extract_pdf(
                content
            )

        if media_type == DOCX:
            return self._extract_docx(
                content
            )

        if media_type == XLSX:
            return self._extract_xlsx(
                content
            )

        if media_type == PPTX:
            return self._extract_pptx(
                content
            )

        raise UnsupportedAttachmentTypeError(
            f"Tipo de archivo no soportado para "
            f"extracción textual: {media_type} "
            f"({filename})"
        )

    # ========================================================
    # TXT
    # ========================================================

    def _extract_txt(
        self,
        content: bytes,
    ) -> list[dict[str, Any]]:

        text = content.decode(
            "utf-8-sig",
            errors="replace",
        ).strip()

        if not text:
            return []

        return [
            {
                "text": text,
                "metadata": {},
            }
        ]

    # ========================================================
    # PDF
    # ========================================================

    def _extract_pdf(
        self,
        content: bytes,
    ) -> list[dict[str, Any]]:

        reader = PdfReader(
            BytesIO(content)
        )

        results = []

        for page_number, page in enumerate(
            reader.pages,
            start=1,
        ):
            text = (
                page.extract_text()
                or ""
            ).strip()

            if not text:
                continue

            results.append(
                {
                    "text": text,
                    "metadata": {
                        "page_number": (
                            page_number
                        ),
                    },
                }
            )

        return results

    # ========================================================
    # DOCX
    # ========================================================

    def _extract_docx(
        self,
        content: bytes,
    ) -> list[dict[str, Any]]:

        document = Document(
            BytesIO(content)
        )

        blocks = []

        for paragraph in (
            document.paragraphs
        ):
            text = paragraph.text.strip()

            if text:
                blocks.append(text)

        # También extraemos tablas.
        for table_index, table in enumerate(
            document.tables,
            start=1,
        ):
            rows = []

            for row in table.rows:
                values = [
                    cell.text.strip()
                    for cell in row.cells
                ]

                if any(values):
                    rows.append(
                        " | ".join(values)
                    )

            if rows:
                blocks.append(
                    f"[Tabla {table_index}]\n"
                    + "\n".join(rows)
                )

        text = "\n\n".join(
            blocks
        ).strip()

        if not text:
            return []

        return [
            {
                "text": text,
                "metadata": {},
            }
        ]

    # ========================================================
    # XLSX
    # ========================================================

    def _extract_xlsx(
        self,
        content: bytes,
    ) -> list[dict[str, Any]]:

        workbook = load_workbook(
            BytesIO(content),
            read_only=True,
            data_only=True,
        )

        results = []

        try:
            for worksheet in (
                workbook.worksheets
            ):
                rows = []

                for row in (
                    worksheet.iter_rows(
                        values_only=True
                    )
                ):
                    values = [
                        ""
                        if value is None
                        else str(value)
                        for value in row
                    ]

                    if any(
                        value.strip()
                        for value in values
                    ):
                        rows.append(
                            " | ".join(values)
                        )

                if not rows:
                    continue

                results.append(
                    {
                        "text": "\n".join(
                            rows
                        ),
                        "metadata": {
                            "sheet_name": (
                                worksheet.title
                            ),
                        },
                    }
                )

        finally:
            workbook.close()

        return results

    # ========================================================
    # PPTX
    # ========================================================

    def _extract_pptx(
        self,
        content: bytes,
    ) -> list[dict[str, Any]]:

        presentation = Presentation(
            BytesIO(content)
        )

        results = []

        for slide_number, slide in enumerate(
            presentation.slides,
            start=1,
        ):
            texts = []

            for shape in slide.shapes:

                if not hasattr(
                    shape,
                    "text",
                ):
                    continue

                text = shape.text.strip()

                if text:
                    texts.append(text)

            if not texts:
                continue

            results.append(
                {
                    "text": "\n".join(
                        texts
                    ),
                    "metadata": {
                        "slide_number": (
                            slide_number
                        ),
                    },
                }
            )

        return results