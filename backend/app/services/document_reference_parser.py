import re
from dataclasses import dataclass


@dataclass
class DocumentReference:
    attachment_filename: str | None = None
    sheet_name: str | None = None
    page_number: int | None = None
    slide_number: int | None = None

    def has_filters(self) -> bool:
        return any(
            value is not None
            for value in (
                self.attachment_filename,
                self.sheet_name,
                self.page_number,
                self.slide_number,
            )
        )


class DocumentReferenceParser:

    FILE_EXTENSIONS = (
        "pdf",
        "docx",
        "xlsx",
        "pptx",
        "txt",
    )

    def parse(
        self,
        query: str,
    ) -> DocumentReference:

        reference = DocumentReference()

        reference.attachment_filename = (
            self._extract_filename(query)
        )

        reference.sheet_name = (
            self._extract_sheet(query)
        )

        reference.page_number = (
            self._extract_page(query)
        )

        reference.slide_number = (
            self._extract_slide(query)
        )

        return reference

    def _extract_filename(
        self,
        query: str,
    ) -> str | None:

        extensions = "|".join(
            self.FILE_EXTENSIONS
        )

        pattern = (
            rf'(?:"|\')?'
            rf'([^"\']+?\.(?:{extensions}))'
            rf'(?:"|\')?'
        )

        match = re.search(
            pattern,
            query,
            flags=re.IGNORECASE,
        )

        if not match:
            return None

        filename = (
            match.group(1)
            .strip()
        )

        # Evita capturar frases completas anteriores
        # al nombre del archivo.
        filename = re.sub(
            r"^.*?\b(?:archivo|documento|presentación|"
            r"presentacion|excel|pdf|word|powerpoint)\s+",
            "",
            filename,
            flags=re.IGNORECASE,
        )

        return filename.strip()

    def _extract_sheet(
        self,
        query: str,
    ) -> str | None:

        # Casos:
        # Hoja2
        # Hoja 2
        # hoja "Resumen financiero"
        # hoja Resumen financiero

        numbered = re.search(
            r"\bhoja\s*(\d+)\b",
            query,
            flags=re.IGNORECASE,
        )

        if numbered:
            return f"Hoja{numbered.group(1)}"

        quoted = re.search(
            r'\bhoja\s+["\']([^"\']+)["\']',
            query,
            flags=re.IGNORECASE,
        )

        if quoted:
            return quoted.group(1).strip()

        return None

    def _extract_page(
        self,
        query: str,
    ) -> int | None:

        match = re.search(
            r"\b(?:página|pagina|pág\.?|pag\.?)\s*(\d+)\b",
            query,
            flags=re.IGNORECASE,
        )

        if not match:
            return None

        return int(
            match.group(1)
        )

    def _extract_slide(
        self,
        query: str,
    ) -> int | None:

        match = re.search(
            r"\b(?:diapositiva|slide)\s*(\d+)\b",
            query,
            flags=re.IGNORECASE,
        )

        if not match:
            return None

        return int(
            match.group(1)
        )