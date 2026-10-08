from unittest.mock import (
    patch,
)

from backend.app.services.confluence_sync_service import (
    ConfluenceSyncService,
)


SPACE = {
    "id": "98332",
    "key": "NOVACORP",
    "name": "NovaCorp Test",
}


PAGE = {
    "id": "100",
    "title": "Atlas - Reglas de negocio",
}


PAGES_BY_ID = {
    "100": PAGE,
}


def test_success_first_attempt():

    service = ConfluenceSyncService()

    with patch.object(
        service,
        "sync_page",
        return_value={
            "page_id": "100",
            "page_title": "Atlas - Reglas de negocio",
            "status": "synced",
        },
    ) as sync_page_mock:

        result = service._sync_page_with_retry(
            space=SPACE,
            page=PAGE,
            pages_by_id=PAGES_BY_ID,
            max_attempts=3,
            retry_delay_seconds=0,
        )

    assert sync_page_mock.call_count == 1

    assert result["status"] == "synced"

    assert result["attempts"] == 1

    return result


def test_success_after_retries():

    service = ConfluenceSyncService()

    with patch.object(
        service,
        "sync_page",
        side_effect=[
            RuntimeError("Error temporal 1"),
            RuntimeError("Error temporal 2"),
            {
                "page_id": "100",
                "page_title": "Atlas - Reglas de negocio",
                "status": "synced",
            },
        ],
    ) as sync_page_mock:

        result = service._sync_page_with_retry(
            space=SPACE,
            page=PAGE,
            pages_by_id=PAGES_BY_ID,
            max_attempts=3,
            retry_delay_seconds=0,
        )

    assert sync_page_mock.call_count == 3

    assert result["status"] == "synced"

    assert result["attempts"] == 3

    return result


def test_failure_after_max_attempts():

    service = ConfluenceSyncService()

    with patch.object(
        service,
        "sync_page",
        side_effect=[
            RuntimeError("Error temporal 1"),
            RuntimeError("Error temporal 2"),
            RuntimeError("Error temporal 3"),
        ],
    ) as sync_page_mock:

        result = service._sync_page_with_retry(
            space=SPACE,
            page=PAGE,
            pages_by_id=PAGES_BY_ID,
            max_attempts=3,
            retry_delay_seconds=0,
        )

    assert sync_page_mock.call_count == 3

    assert result["status"] == "failed"

    assert result["attempts"] == 3

    assert (
        result["error"]
        == "Error temporal 3"
    )

    return result


def main():

    result_1 = (
        test_success_first_attempt()
    )

    result_2 = (
        test_success_after_retries()
    )

    result_3 = (
        test_failure_after_max_attempts()
    )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST REINTENTOS CONFLUENCE - MOCK"
    )

    print(
        "=" * 80
    )

    print(
        "\nCASO 1 - Éxito inmediato"
    )

    print(
        result_1
    )

    print(
        "\nCASO 2 - Éxito después de reintentos"
    )

    print(
        result_2
    )

    print(
        "\nCASO 3 - Fallo definitivo"
    )

    print(
        result_3
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "Los reintentos respetan el máximo configurado "
        "y devuelven un fallo controlado cuando se agotan."
    )


if __name__ == "__main__":
    main()