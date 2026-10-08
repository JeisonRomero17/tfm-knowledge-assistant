from unittest.mock import patch

from backend.app.connectors.confluence import (
    ConfluenceExternalError,
)

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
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
    # 503 temporal -> reintenta -> éxito
    # ========================================================

    temporary_error = ConfluenceExternalError(
        message="Error HTTP de Confluence (503).",
        retryable=True,
        status_code=503,
    )

    with (
        patch.object(
            service,
            "sync_page",
            side_effect=[
                temporary_error,
                {
                    "page_id": "100",
                    "page_title":
                        "Atlas - Reglas de negocio",
                    "status": "synced",
                },
            ],
        ) as sync_mock,
        patch(
            "backend.app.services."
            "confluence_sync_service.time.sleep"
        ) as sleep_mock,
    ):

        retry_result = (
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

    assert retry_result["status"] == "synced"
    assert retry_result["attempts"] == 2
    assert sync_mock.call_count == 2

    sleep_mock.assert_called_once_with(
        1.0
    )

    # ========================================================
    # CASO 2
    # 401 definitivo -> NO reintenta
    # ========================================================

    permanent_error = ConfluenceExternalError(
        message="Error HTTP de Confluence (401).",
        retryable=False,
        status_code=401,
    )

    with (
        patch.object(
            service,
            "sync_page",
            side_effect=permanent_error,
        ) as sync_mock,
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

    assert permanent_result["status"] == "failed"
    assert permanent_result["attempts"] == 1
    assert permanent_result["retryable"] is False
    assert sync_mock.call_count == 1
    assert sleep_mock.call_count == 0

    # ========================================================
    # RESULTADO
    # ========================================================

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST INTEGRACIÓN RETRY CONFLUENCE - MOCK"
    )

    print(
        "=" * 80
    )

    print(
        "\nCASO 1 - HTTP 503"
    )

    print(
        retry_result
    )

    print(
        "Intentos: 2"
    )

    print(
        "Backoff: 1.0 s"
    )

    print(
        "\nCASO 2 - HTTP 401"
    )

    print(
        permanent_result
    )

    print(
        "Intentos: 1"
    )

    print(
        "Backoff: ninguno"
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "La clasificación HTTP de Confluence "
        "controla correctamente la política de reintentos."
    )


if __name__ == "__main__":
    main()