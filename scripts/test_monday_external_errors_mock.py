from unittest.mock import Mock, patch

import requests

from backend.app.connectors.monday import (
    MondayExternalError,
    execute_monday_query,
)


def make_response(
    status_code: int = 200,
    json_data=None,
    http_error=None,
):

    response = Mock()

    response.status_code = (
        status_code
    )

    response.json.return_value = (
        json_data
    )

    if http_error is not None:

        http_error.response = response

        response.raise_for_status.side_effect = (
            http_error
        )

    else:

        response.raise_for_status.return_value = (
            None
        )

    return response


def run_error_case(
    name: str,
    side_effect=None,
    response=None,
    expected_retryable=False,
    expected_status=None,
    expected_type=None,
):

    with patch(
        "backend.app.connectors."
        "monday.requests.post",
        side_effect=side_effect,
        return_value=response,
    ):

        try:

            execute_monday_query(
                "query { me { id } }"
            )

        except MondayExternalError as error:

            assert (
                error.retryable
                == expected_retryable
            )

            assert (
                error.status_code
                == expected_status
            )

            assert (
                error.error_type
                == expected_type
            )

            print(
                f"{name}: OK "
                f"| retryable={error.retryable} "
                f"| status={error.status_code} "
                f"| type={error.error_type}"
            )

            return

    raise AssertionError(
        f"{name}: se esperaba "
        "MondayExternalError."
    )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST ERRORES EXTERNOS MONDAY - MOCK"
    )

    print(
        "=" * 80
    )

    # Timeout

    run_error_case(
        name="Timeout",
        side_effect=requests.Timeout(),
        expected_retryable=True,
        expected_type="timeout",
    )

    # Error de conexión

    run_error_case(
        name="ConnectionError",
        side_effect=requests.ConnectionError(),
        expected_retryable=True,
        expected_type="connection_error",
    )

    # HTTP 429

    run_error_case(
        name="HTTP 429",
        response=make_response(
            status_code=429,
            http_error=requests.HTTPError(
                "HTTP 429"
            ),
        ),
        expected_retryable=True,
        expected_status=429,
        expected_type="http_error",
    )

    # HTTP 500

    run_error_case(
        name="HTTP 500",
        response=make_response(
            status_code=500,
            http_error=requests.HTTPError(
                "HTTP 500"
            ),
        ),
        expected_retryable=True,
        expected_status=500,
        expected_type="http_error",
    )

    # HTTP 503

    run_error_case(
        name="HTTP 503",
        response=make_response(
            status_code=503,
            http_error=requests.HTTPError(
                "HTTP 503"
            ),
        ),
        expected_retryable=True,
        expected_status=503,
        expected_type="http_error",
    )

    # HTTP 401

    run_error_case(
        name="HTTP 401",
        response=make_response(
            status_code=401,
            http_error=requests.HTTPError(
                "HTTP 401"
            ),
        ),
        expected_retryable=False,
        expected_status=401,
        expected_type="http_error",
    )

    # HTTP 403

    run_error_case(
        name="HTTP 403",
        response=make_response(
            status_code=403,
            http_error=requests.HTTPError(
                "HTTP 403"
            ),
        ),
        expected_retryable=False,
        expected_status=403,
        expected_type="http_error",
    )

    # GraphQL error con HTTP 200

    run_error_case(
        name="GraphQL error",
        response=make_response(
            status_code=200,
            json_data={
                "errors": [
                    {
                        "message":
                            "Error GraphQL simulado"
                    }
                ]
            },
        ),
        expected_retryable=False,
        expected_status=200,
        expected_type="graphql_error",
    )

    # ========================================================
    # Respuesta correcta + timeout configurado
    # ========================================================

    valid_response = make_response(
        status_code=200,
        json_data={
            "data": {
                "me": {
                    "id": "123"
                }
            }
        },
    )

    with patch(
        "backend.app.connectors."
        "monday.requests.post",
        return_value=valid_response,
    ) as post_mock:

        result = execute_monday_query(
            "query { me { id } }"
        )

    assert (
        result["me"]["id"]
        == "123"
    )

    assert (
        post_mock.call_args.kwargs[
            "timeout"
        ]
        == 30
    )

    print(
        "Respuesta válida: OK"
    )

    print(
        "Timeout configurado: OK | 30 s"
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "Monday clasifica correctamente "
        "los errores externos y GraphQL."
    )


if __name__ == "__main__":
    main()