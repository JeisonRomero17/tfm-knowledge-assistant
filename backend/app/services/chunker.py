import re


MAX_WORDS = 450
OVERLAP_WORDS = 75


def is_heading(line):
    """
    Determina si una línea representa un heading
    preservado durante la normalización.
    """
    return bool(
        re.match(r"^#{1,6}\s+.+", line.strip())
    )


def parse_heading(line):
    """
    Obtiene el nivel y texto de un heading.

    Ejemplo:
        ### Componentes principales

    Retorna:
        (3, "Componentes principales")
    """
    line = line.strip()

    match = re.match(
        r"^(#{1,6})\s+(.+)",
        line,
    )

    if not match:
        return None, None

    level = len(match.group(1))
    title = match.group(2).strip()

    return level, title


def split_into_sections(content):
    """
    Divide el contenido normalizado en secciones
    utilizando los headings preservados.

    Cada sección conserva el heading más cercano
    asociado al contenido.
    """

    lines = content.splitlines()

    sections = []

    current_heading = None
    current_level = None
    current_lines = []

    def flush_section():
        if not current_lines:
            return

        text = "\n".join(
            current_lines
        ).strip()

        if not text:
            return

        sections.append({
            "section": current_heading,
            "heading_level": current_level,
            "text": text,
        })

    for line in lines:
        stripped = line.strip()

        if not stripped:
            continue

        if is_heading(stripped):
            flush_section()

            current_level, current_heading = (
                parse_heading(stripped)
            )

            current_lines = []

        else:
            current_lines.append(stripped)

    flush_section()

    return sections


def split_large_text(
    text,
    max_words=MAX_WORDS,
    overlap_words=OVERLAP_WORDS,
):
    """
    Divide textos que exceden el tamaño máximo,
    aplicando overlap entre fragmentos.
    """

    words = text.split()

    if len(words) <= max_words:
        return [text]

    chunks = []

    start = 0

    while start < len(words):
        end = min(
            start + max_words,
            len(words),
        )

        chunk = " ".join(
            words[start:end]
        )

        chunks.append(chunk)

        if end >= len(words):
            break

        start = end - overlap_words

    return chunks


def chunk_document(document):
    """
    Genera chunks trazables a partir de un
    documento normalizado de Confluence.
    """

    content = document.get(
        "content",
        "",
    ).strip()

    if not content:
        return []

    sections = split_into_sections(
        content
    )

    chunks = []

    chunk_index = 0

    for section in sections:
        section_parts = split_large_text(
            section["text"]
        )

        for part in section_parts:
            chunk_id = (
                f"confluence_"
                f"{document['page_id']}_"
                f"{chunk_index:04d}"
            )

            chunks.append({
                "chunk_id": chunk_id,

                "source": document["source"],
                "domain": document.get("domain"),

                "space_id": document["space_id"],
                "space_key": document["space_key"],

                "page_id": document["page_id"],
                "page_title": document["page_title"],

                "parent_id": document["parent_id"],
                "parent_title": document["parent_title"],

                "path": document["path"],

                "section": section["section"],
                "heading_level": section[
                    "heading_level"
                ],

                "chunk_index": chunk_index,

                "version": document["version"],
                "updated_at": document["updated_at"],

                "web_url": document["web_url"],

                "content_type": "page_text",
                "content_metadata": {},

                "text": part,
            })

            chunk_index += 1

    return chunks

def chunk_attachment_unit(
    document,
    attachment,
    unit,
    unit_index,
):
    """
    Genera chunks para una unidad extraída de un
    attachment de Confluence.

    La unidad puede representar:
    - texto de una página PDF;
    - texto de una hoja XLSX;
    - texto de una diapositiva PPTX;
    - texto de un DOCX;
    - descripción de contenido visual.
    """

    text = unit.get(
        "text",
        "",
    ).strip()

    if not text:
        return []

    parts = split_large_text(
        text
    )

    chunks = []

    unit_metadata = unit.get(
        "metadata",
        {},
    )

    content_type = unit_metadata.get(
        "content_type",
        "attachment_text",
    )

    for part_index, part in enumerate(
        parts
    ):
        chunk_id = (
            f"confluence_"
            f"{document['page_id']}_"
            f"att_{attachment['id']}_"
            f"u{unit_index:04d}_"
            f"p{part_index:04d}"
        )

        chunks.append({
            "chunk_id": chunk_id,

            "source": document["source"],
            "domain": document.get("domain"),
            
            "space_id": document["space_id"],
            "space_key": document["space_key"],

            "page_id": document["page_id"],
            "page_title": document["page_title"],

            "parent_id": document["parent_id"],
            "parent_title": document["parent_title"],

            "path": document["path"],

            "section": None,
            "heading_level": None,

            "chunk_index": part_index,

            "version": document["version"],
            "updated_at": document["updated_at"],

            "web_url": document["web_url"],

            "content_type": content_type,

            "content_metadata": {
                "attachment_id": str(
                    attachment["id"]
                ),
                "attachment_filename": attachment[
                    "title"
                ],
                "attachment_media_type": attachment.get(
                    "media_type"
                ),

                **unit_metadata,
            },

            "text": part,

        })

    return chunks