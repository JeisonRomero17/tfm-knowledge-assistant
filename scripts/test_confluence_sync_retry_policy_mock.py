from unittest.mock import patch

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
    NonRetryableSyncError,
)


FAKE_SPACE = {
    "id": "98332",
    "key": "NOVACORP",
    "name": "NovaCorp Test",
}


FAKE_PAGE = {
    "id": "100",
    "title": "Atlas - Reglas de negocio",
}


def main():

    service = ConfluenceSyncService()

    # ========================================================
    # CASO 1
    # Error temporal:
    # falla dos veces y funciona al tercer intento.
    # ========================================================

    temporary_results = [
        RuntimeError(
            "Error temporal 1"
        ),
        RuntimeError(
            "Error temporal 2"
        ),
        {
            "page_id": "100",
            "page_title":
                "Atlas - Reglas de negocio",
            "status": "synced",
        },
    ]

    with (
        patch.object(
            service,
            "sync_page",
            side_effect=temporary_results,
        ) as sync_page_mock,
        patch(
            "backend.app.services."
            "confluence_sync_service.time.sleep"
        ) as sleep_mock,
    ):

        temporary_result = (
            service._sync_page_with_retry(
                space=FAKE_SPACE,
                page=FAKE_PAGE,
                pages_by_id={
                    "100": FAKE_PAGE
                },
                max_attempts=3,
                retry_delay_seconds=1.0,
            )
        )

    assert (
        temporary_result["status"]
        == "synced"
    )

    assert (
        temporary_result["attempts"]
        == 3
    )

    assert (
        sync_page_mock.call_count
        == 3
    )

    assert (
        sleep_mock.call_count
        == 2
    )

    sleep_mock.assert_any_call(
        1.0
    )

    sleep_mock.assert_any_call(
        2.0
    )

    # ========================================================
    # CASO 2
    # Error no reintentable:
    # debe detenerse en el primer intento.
    # ========================================================

    with (
        patch.object(
            service,
            "sync_page",
            side_effect=NonRetryableSyncError(
                "Error definitivo simulado."
            ),
        ) as sync_page_mock,
        patch(
            "backend.app.services."
            "confluence_sync_service.time.sleep"
        ) as sleep_mock,
    ):

        permanent_result = (
            service._sync_page_with_retry(
                space=FAKE_SPACE,
                page=FAKE_PAGE,
                pages_by_id={
                    "100": FAKE_PAGE
                },
                max_attempts=3,
                retry_delay_seconds=1.0,
            )
        )

    assert (
        permanent_result["status"]
        == "failed"
    )

    assert (
        permanent_result["attempts"]
        == 1
    )

    assert (
        permanent_result["retryable"]
        is False
    )

    assert (
        sync_page_mock.call_count
        == 1
    )

    assert (
        sleep_mock.call_count
        == 0
    )

    # ========================================================
    # Resultado
    # ========================================================

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST POLÍTICA DE REINTENTOS CONFLUENCE - MOCK"
    )

    print(
        "=" * 80
    )

    print(
        "\nCASO 1 - ERROR TEMPORAL"
    )

    print(
        temporary_result
    )

    print(
        "Intentos:"
    )

    print(
        3
    )

    print(
        "Backoff:"
    )

    print(
        "1.0 s -> 2.0 s"
    )

    print(
        "\nCASO 2 - ERROR NO REINTENTABLE"
    )

    print(
        permanent_result
    )

    print(
        "Intentos:"
    )

    print(
        1
    )

    print(
        "Backoff:"
    )

    print(
        "Ninguno"
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "Los errores temporales utilizan backoff "
        "y los errores definitivos no se reintentan."
    )


if __name__ == "__main__":
    main()