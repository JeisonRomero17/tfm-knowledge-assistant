from unittest.mock import patch

from backend.app.connectors.monday import (
    MondayExternalError,
    execute_monday_query,
)


QUERY = "query { me { id } }"


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST POLÍTICA DE REINTENTOS MONDAY - MOCK"
    )

    print(
        "=" * 80
    )

    # ========================================================
    # CASO 1
    # Error temporal -> 2 fallos -> éxito
    # ========================================================

    temporary_error = MondayExternalError(
        message="Error HTTP de Monday (503).",
        retryable=True,
        status_code=503,
        error_type="http_error",
    )

    with (
        patch(
            "backend.app.connectors."
            "monday._execute_monday_query_once",
            side_effect=[
                temporary_error,
                temporary_error,
                {
                    "me": {
                        "id": "123"
                    }
                },
            ],
        ) as execute_mock,
        patch(
            "backend.app.connectors."
            "monday.time.sleep"
        ) as sleep_mock,
    ):

        result = execute_monday_query(
            QUERY,
            max_attempts=3,
            retry_delay_seconds=1.0,
        )

    assert result["me"]["id"] == "123"
    assert execute_mock.call_count == 3

    assert (
        sleep_mock.call_args_list[0].args[0]
        == 1.0
    )

    assert (
        sleep_mock.call_args_list[1].args[0]
        == 2.0
    )

    print(
        "\nCASO 1 - ERROR TEMPORAL"
    )

    print(
        result
    )

    print(
        "Intentos: 3"
    )

    print(
        "Backoff: 1.0 s -> 2.0 s"
    )

    # ========================================================
    # CASO 2
    # Error definitivo -> NO reintenta
    # ========================================================

    permanent_error = MondayExternalError(
        message="Error HTTP de Monday (401).",
        retryable=False,
        status_code=401,
        error_type="http_error",
    )

    with (
        patch(
            "backend.app.connectors."
            "monday._execute_monday_query_once",
            side_effect=permanent_error,
        ) as execute_mock,
        patch(
            "backend.app.connectors."
            "monday.time.sleep"
        ) as sleep_mock,
    ):

        try:

            execute_monday_query(
                QUERY,
                max_attempts=3,
                retry_delay_seconds=1.0,
            )

        except MondayExternalError as error:

            assert error.retryable is False
            assert error.status_code == 401

        else:

            raise AssertionError(
                "Se esperaba MondayExternalError."
            )

    assert execute_mock.call_count == 1
    assert sleep_mock.call_count == 0

    print(
        "\nCASO 2 - ERROR NO REINTENTABLE"
    )

    print(
        "Intentos: 1"
    )

    print(
        "Backoff: ninguno"
    )

    # ========================================================
    # CASO 3
    # Error temporal hasta agotar intentos
    # ========================================================

    with (
        patch(
            "backend.app.connectors."
            "monday._execute_monday_query_once",
            side_effect=temporary_error,
        ) as execute_mock,
        patch(
            "backend.app.connectors."
            "monday.time.sleep"
        ) as sleep_mock,
    ):

        try:

            execute_monday_query(
                QUERY,
                max_attempts=3,
                retry_delay_seconds=1.0,
            )

        except MondayExternalError as error:

            assert error.retryable is True
            assert error.status_code == 503

        else:

            raise AssertionError(
                "Se esperaba MondayExternalError."
            )

    assert execute_mock.call_count == 3
    assert sleep_mock.call_count == 2

    print(
        "\nCASO 3 - FALLO TEMPORAL DEFINITIVO"
    )

    print(
        "Intentos: 3"
    )

    print(
        "Backoff: 1.0 s -> 2.0 s"
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "Monday reintenta únicamente errores temporales, "
        "aplica backoff exponencial y respeta "
        "el máximo de intentos."
    )


if __name__ == "__main__":
    main()