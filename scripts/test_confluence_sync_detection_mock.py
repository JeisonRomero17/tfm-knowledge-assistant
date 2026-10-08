from unittest.mock import patch

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


# ============================================================
# Estado remoto simulado de Confluence
# ============================================================

REMOTE_PAGES = [
    # UNCHANGED
    {
        "id": "100",
        "title": "Proyecto Atlas - Arquitectura",
        "version": {
            "number": 3,
            "createdAt": "2026-09-20T10:00:00Z",
        },
    },

    # UPDATED
    {
        "id": "200",
        "title": "Proyecto Atlas - Reglas",
        "version": {
            "number": 5,
            "createdAt": "2026-09-27T10:00:00Z",
        },
    },

    # NEW
    {
        "id": "300",
        "title": "Proyecto Atlas - Disaster Recovery",
        "version": {
            "number": 1,
            "createdAt": "2026-09-27T11:00:00Z",
        },
    },
]


# ============================================================
# Estado simulado de confluence_sync_pages
# ============================================================

SYNCED_PAGES = {
    # UNCHANGED
    "100": {
        "page_id": "100",
        "space_id": "98332",
        "page_title": "Proyecto Atlas - Arquitectura",
        "version": 3,
        "updated_at": None,
        "sync_status": "synced",
        "last_synced_at": None,
        "chunk_count": 4,
        "error_message": None,
    },

    # UPDATED
    "200": {
        "page_id": "200",
        "space_id": "98332",
        "page_title": "Proyecto Atlas - Reglas",
        "version": 4,
        "updated_at": None,
        "sync_status": "synced",
        "last_synced_at": None,
        "chunk_count": 2,
        "error_message": None,
    },

    # DELETED
    "400": {
        "page_id": "400",
        "space_id": "98332",
        "page_title": "Proyecto Atlas - Página eliminada",
        "version": 2,
        "updated_at": None,
        "sync_status": "synced",
        "last_synced_at": None,
        "chunk_count": 3,
        "error_message": None,
    },
}


FAKE_SPACE = {
    "id": "98332",
    "key": "NOVACORP",
    "name": "NovaCorp Test",
}


class FakeConnection:

    def close(self):
        pass


def main():

    service = ConfluenceSyncService()

    with (
        patch(
            "backend.app.services."
            "confluence_sync_service.get_space",
            return_value=FAKE_SPACE,
        ),
        patch(
            "backend.app.services."
            "confluence_sync_service.get_pages",
            return_value=REMOTE_PAGES,
        ),
        patch(
            "backend.app.services."
            "confluence_sync_service.get_connection",
            return_value=FakeConnection(),
        ),
        patch(
            "backend.app.services."
            "confluence_sync_service.get_synced_pages",
            return_value=SYNCED_PAGES,
        ),
    ):

        result = service.detect_changes()

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST DETECCIÓN DE CAMBIOS CONFLUENCE - MOCK"
    )

    print(
        "=" * 80
    )

    print(
        "\nRESUMEN:"
    )

    print(
        result["summary"]
    )

    # ========================================================
    # Validación del resumen
    # ========================================================

    assert (
        result["summary"]["remote_pages"]
        == 3
    )

    assert (
        result["summary"]["synced_pages"]
        == 3
    )

    assert (
        result["summary"]["new"]
        == 1
    )

    assert (
        result["summary"]["updated"]
        == 1
    )

    assert (
        result["summary"]["unchanged"]
        == 1
    )

    assert (
        result["summary"]["deleted"]
        == 1
    )

    # ========================================================
    # Validación de clasificación
    # ========================================================

    assert (
        result["new"][0]["page_id"]
        == "300"
    )

    assert (
        result["updated"][0]["page_id"]
        == "200"
    )

    assert (
        result["unchanged"][0]["page_id"]
        == "100"
    )

    assert (
        result["deleted"][0]["page_id"]
        == "400"
    )

    # ========================================================
    # Validación específica de UPDATED
    # ========================================================

    assert (
        result["updated"][0]["synced_version"]
        == 4
    )

    assert (
        result["updated"][0]["version"]
        == 5
    )

    assert (
        result["updated"][0]["sync_status"]
        == "synced"
    )

    # ========================================================
    # Validación específica de UNCHANGED
    # ========================================================

    assert (
        result["unchanged"][0]["sync_status"]
        == "synced"
    )

    # ========================================================
    # Mostrar resultados
    # ========================================================

    print(
        "\nNEW:"
    )

    for page in result["new"]:

        print(
            page["page_id"],
            "-",
            page["page_title"],
        )

    print(
        "\nUPDATED:"
    )

    for page in result["updated"]:

        print(
            page["page_id"],
            "-",
            page["page_title"],
            "- versión sincronizada:",
            page["synced_version"],
            "- versión actual:",
            page["version"],
            "- estado:",
            page["sync_status"],
        )

    print(
        "\nUNCHANGED:"
    )

    for page in result["unchanged"]:

        print(
            page["page_id"],
            "-",
            page["page_title"],
            "- estado:",
            page["sync_status"],
        )

    print(
        "\nDELETED:"
    )

    for page in result["deleted"]:

        print(
            page["page_id"],
            "-",
            page["page_title"],
        )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "La detección clasificó correctamente "
        "NEW + UPDATED + UNCHANGED + DELETED "
        "utilizando confluence_sync_pages."
    )


if __name__ == "__main__":
    main()