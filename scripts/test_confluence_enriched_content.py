from bs4 import BeautifulSoup

from backend.app.connectors.confluence import (
    extract_storage,
    get_page_attachments,
    get_page_by_title,
    get_space,
)


PAGE_TITLE = "TFM - Prueba de contenido enriquecido"


def print_embedded_images(storage: str):
    """
    Inspecciona el Storage Format de Confluence
    buscando imágenes incrustadas.
    """

    soup = BeautifulSoup(
        storage,
        "html.parser",
    )

    images = soup.find_all(
        "ac:image"
    )

    print(
        f"\nIMÁGENES INCRUSTADAS "
        f"DETECTADAS: {len(images)}"
    )

    if not images:
        print("Ninguna")
        return

    for index, image in enumerate(
        images,
        start=1,
    ):
        print(
            "\n"
            + "-" * 60
        )

        print(
            f"IMAGEN {index}"
        )

        print(
            "-" * 60
        )

        attachment = image.find(
            "ri:attachment"
        )

        url_resource = image.find(
            "ri:url"
        )

        if attachment:
            print(
                "Tipo: attachment"
            )

            print(
                "Filename:",
                attachment.get(
                    "ri:filename"
                ),
            )

        elif url_resource:
            print(
                "Tipo: URL externa"
            )

            print(
                "URL:",
                url_resource.get(
                    "ri:value"
                ),
            )

        else:
            print(
                "Tipo: no identificado"
            )

        print(
            "HTML storage:"
        )

        print(
            str(image)[:1000]
        )


def print_attachments(
    attachments,
):
    print(
        f"\nARCHIVOS ADJUNTOS "
        f"DETECTADOS: {len(attachments)}"
    )

    if not attachments:
        print("Ninguno")
        return

    for index, attachment in enumerate(
        attachments,
        start=1,
    ):
        print(
            "\n"
            + "-" * 60
        )

        print(
            f"ADJUNTO {index}"
        )

        print(
            "-" * 60
        )

        print(
            "ID:",
            attachment.get("id"),
        )

        print(
            "Título:",
            attachment.get("title"),
        )

        print(
            "Media type:",
            attachment.get(
                "mediaType"
            ),
        )

        print(
            "File size:",
            attachment.get(
                "fileSize"
            ),
        )

        print(
            "Status:",
            attachment.get(
                "status"
            ),
        )

        print(
            "Version:",
            (
                attachment.get(
                    "version"
                )
                or {}
            ).get(
                "number"
            ),
        )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST CONFLUENCE - "
        "CONTENIDO ENRIQUECIDO"
    )

    print(
        "=" * 80
    )

    # ========================================================
    # 1. Espacio
    # ========================================================

    space = get_space()

    print(
        "\nESPACIO:"
    )

    print(
        f"{space['name']} "
        f"({space['key']})"
    )

    # ========================================================
    # 2. Página
    # ========================================================

    page = get_page_by_title(
        space["id"],
        PAGE_TITLE,
    )

    print(
        "\nPÁGINA:"
    )

    print(
        "ID:",
        page["id"],
    )

    print(
        "Título:",
        page["title"],
    )

    # ========================================================
    # 3. Storage Format
    # ========================================================

    storage = extract_storage(
        page
    )

    print_embedded_images(
        storage
    )

    # ========================================================
    # 4. Attachments
    # ========================================================

    attachments = (
        get_page_attachments(
            page["id"]
        )
    )

    print_attachments(
        attachments
    )

    # ========================================================
    # 5. Resumen
    # ========================================================

    print(
        "\n"
        + "=" * 80
    )

    print(
        "RESUMEN"
    )

    print(
        "=" * 80
    )

    print(
        "Imágenes incrustadas:",
        len(
            BeautifulSoup(
                storage,
                "html.parser",
            ).find_all(
                "ac:image"
            )
        ),
    )

    print(
        "Adjuntos:",
        len(attachments),
    )

    print(
        "\nRESULTADO: OK"
    )


if __name__ == "__main__":
    main()