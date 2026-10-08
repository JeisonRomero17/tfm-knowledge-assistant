import hashlib

from backend.app.connectors.confluence import (
    download_attachment,
    get_page_attachments,
    get_page_by_title,
    get_space,
)


PAGE_TITLE = "TFM - Prueba de contenido enriquecido"


def calculate_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def main():
    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST CONFLUENCE - "
        "DESCARGA DE ATTACHMENTS"
    )

    print(
        "=" * 80
    )

    # ========================================================
    # 1. Buscar página
    # ========================================================

    space = get_space()

    page = get_page_by_title(
        space["id"],
        PAGE_TITLE,
    )

    print("\nPÁGINA:")
    print("ID:", page["id"])
    print("Título:", page["title"])

    # ========================================================
    # 2. Obtener attachments
    # ========================================================

    attachments = get_page_attachments(
        page["id"]
    )

    print(
        "\nATTACHMENTS ENCONTRADOS:",
        len(attachments),
    )

    assert attachments, (
        "La página no tiene attachments."
    )

    # ========================================================
    # 3. Descargar cada attachment
    # ========================================================

    successful = 0

    for attachment in attachments:

        attachment_id = attachment["id"]
        filename = attachment["title"]
        expected_size = attachment.get(
            "fileSize"
        )
        media_type = attachment.get(
            "mediaType"
        )

        print(
            "\n"
            + "-" * 70
        )

        print(
            "Archivo:",
            filename,
        )

        print(
            "ID:",
            attachment_id,
        )

        print(
            "Media type:",
            media_type,
        )

        content = download_attachment(
            attachment_id
        )

        actual_size = len(content)

        print(
            "Tamaño API:",
            expected_size,
        )

        print(
            "Tamaño descargado:",
            actual_size,
        )

        print(
            "SHA-256:",
            calculate_sha256(
                content
            ),
        )

        # ----------------------------------------------------
        # Validaciones
        # ----------------------------------------------------

        assert actual_size > 0, (
            f"{filename}: "
            "la descarga está vacía."
        )

        if expected_size is not None:
            assert (
                actual_size
                == int(expected_size)
            ), (
                f"{filename}: tamaño esperado "
                f"{expected_size}, pero se "
                f"descargaron {actual_size} bytes."
            )

        successful += 1

        print(
            "DESCARGA: OK"
        )

    # ========================================================
    # 4. Resumen
    # ========================================================

    print(
        "\n"
        + "=" * 80
    )

    print("RESUMEN")
    print("=" * 80)

    print(
        "Attachments encontrados:",
        len(attachments),
    )

    print(
        "Attachments descargados:",
        successful,
    )

    assert successful == len(
        attachments
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "Todos los attachments fueron "
        "descargados correctamente."
    )


if __name__ == "__main__":
    main()