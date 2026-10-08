from backend.app.connectors.confluence import (
    get_pages,
    get_page_attachments,
    get_space,
)


PAGE_ID = "6717441"

TARGET_ATTACHMENT = "prueba texto.txt"


def get_page_snapshot():

    space = get_space()

    pages = get_pages(
        space["id"]
    )

    page = next(
        (
            page
            for page in pages
            if str(page["id"]) == PAGE_ID
        ),
        None,
    )

    if page is None:
        raise RuntimeError(
            f"No se encontró la página {PAGE_ID}"
        )

    version = (
        page.get("version")
        or {}
    )

    attachments = (
        get_page_attachments(
            PAGE_ID
        )
    )

    attachment = next(
        (
            item
            for item in attachments
            if item.get("title")
            == TARGET_ATTACHMENT
        ),
        None,
    )

    if attachment is None:
        raise RuntimeError(
            f"No se encontró el attachment "
            f"{TARGET_ATTACHMENT}"
        )

    attachment_version = (
        attachment.get("version")
        or {}
    )

    return {
        "page": {
            "id": str(
                page["id"]
            ),
            "title": page.get(
                "title"
            ),
            "version": version.get(
                "number"
            ),
            "updated_at": version.get(
                "createdAt"
            ),
        },
        "attachment": {
            "id": str(
                attachment["id"]
            ),
            "title": attachment.get(
                "title"
            ),
            "media_type": attachment.get(
                "media_type"
            ),
            "file_size": attachment.get(
                "file_size"
            ),
            "version": (
                attachment_version.get(
                    "number"
                )
            ),
            "updated_at": (
                attachment_version.get(
                    "createdAt"
                )
            ),
        },
    }


def print_snapshot(snapshot):

    print()
    print("PÁGINA")
    print("-" * 80)

    for key, value in (
        snapshot["page"].items()
    ):
        print(
            f"{key}: {value}"
        )

    print()
    print("ATTACHMENT")
    print("-" * 80)

    for key, value in (
        snapshot["attachment"].items()
    ):
        print(
            f"{key}: {value}"
        )


def main():

    print("=" * 80)
    print(
        "TEST - CAMBIOS DE ATTACHMENTS EN CONFLUENCE"
    )
    print("=" * 80)

    snapshot = get_page_snapshot()

    print_snapshot(
        snapshot
    )

    print()
    print("=" * 80)
    print("INSTRUCCIONES")
    print("=" * 80)

    print(
        "1. Guarda estos valores."
    )
    print(
        "2. En Confluence reemplaza o actualiza "
        f"'{TARGET_ATTACHMENT}'."
    )
    print(
        "3. NO edites manualmente el texto de la página."
    )
    print(
        "4. Después vuelve a ejecutar este mismo script."
    )


if __name__ == "__main__":
    main()