from bs4 import BeautifulSoup
import re

def normalize_table(table):
    """
    Convierte una tabla de Confluence en texto estructurado,
    conservando la relación entre las columnas.
    """

    rows = table.find_all("tr")

    if not rows:
        return ""

    # Primera fila: encabezados
    headers = [
        cell.get_text(" ", strip=True)
        for cell in rows[0].find_all(["th", "td"])
    ]

    normalized_rows = []

    # Filas de datos
    for row in rows[1:]:
        cells = [
            cell.get_text(" ", strip=True)
            for cell in row.find_all(["td", "th"])
        ]

        if not cells:
            continue

        values = []

        for index, cell in enumerate(cells):
            if index < len(headers):
                values.append(
                    f"{headers[index]}: {cell}"
                )
            else:
                values.append(cell)

        normalized_rows.append("\n".join(values))

    return "\n\n".join(normalized_rows)


def normalize_confluence_storage(storage):
    """
    Convierte el formato storage de Confluence en una
    representación textual apropiada para indexación.
    """

    soup = BeautifulSoup(storage, "html.parser")

    # Eliminamos elementos visuales que no aportan contenido
    # semántico textual al RAG.
    for emoticon in soup.find_all("ac:emoticon"):
        emoticon.decompose()

    # Convertimos las tablas antes de extraer el resto del texto.
    for table in soup.find_all("table"):
        normalized_table = normalize_table(table)

        replacement = soup.new_tag("p")
        replacement.string = f"\n{normalized_table}\n"

        table.replace_with(replacement)

    # Introducimos separadores en elementos estructurales.
    for heading in soup.find_all(
        ["h1", "h2", "h3", "h4", "h5", "h6"]
    ):
        level = int(heading.name[1])

        heading_text = heading.get_text(
            " ",
            strip=True,
        )

        replacement = soup.new_tag("p")

        replacement.string = (
            f"\n{'#' * level} "
            f"{heading_text}\n"
        )

        heading.replace_with(replacement)

    for paragraph in soup.find_all("p"):
        paragraph.insert_after("\n")

    text = soup.get_text(" ", strip=False)

    # Limpieza básica de espacios.
    lines = [
        " ".join(line.split())
        for line in text.splitlines()
        if line.strip()
    ]

    text = "\n\n".join(lines)

    # Corrige espacios introducidos antes de signos de puntuación
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)

    return text