from pprint import pprint

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


def main():

    print("=" * 80)
    print("TEST - SINCRONIZACIÓN REAL DE CONFLUENCE")
    print("=" * 80)

    service = ConfluenceSyncService()

    print()
    print("Ejecutando sync incremental...")
    print()

    result = service.sync()

    print("=" * 80)
    print("RESUMEN")
    print("=" * 80)

    pprint(
        result["summary"]
    )

    print()
    print("=" * 80)
    print("PÁGINAS ACTUALIZADAS")
    print("=" * 80)

    updated = result[
        "results"
    ][
        "updated"
    ]

    if not updated:
        print("Ninguna")
    else:
        for item in updated:
            pprint(item)

    print()
    print("=" * 80)
    print("PÁGINAS NUEVAS")
    print("=" * 80)

    new_pages = result[
        "results"
    ][
        "new"
    ]

    if not new_pages:
        print("Ninguna")
    else:
        for item in new_pages:
            pprint(item)

    print()
    print("=" * 80)
    print("PÁGINAS ELIMINADAS")
    print("=" * 80)

    deleted = result[
        "results"
    ][
        "deleted"
    ]

    if not deleted:
        print("Ninguna")
    else:
        for item in deleted:
            pprint(item)


if __name__ == "__main__":
    main()