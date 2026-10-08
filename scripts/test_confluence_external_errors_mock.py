from unittest.mock import Mock, patch

import requests

from backend.app.connectors.confluence import (
    ConfluenceExternalError,
    _request,
)


def make_http_error(
    status_code: int,
):
    response = Mock()
    response.status_code = status_code

    error = requests.HTTPError(
        f"HTTP {status_code}"
    )

    error.response = response

    return error


def test_case(
    name: str,
    side_effect,
    expected_retryable: bool,
    expected_status_code=None,
):

    session = Mock()

    session.request.side_effect = (
        side_effect
    )

    try:

        _request(
            session=session,
            method="GET",
            url="https://example.test",
        )

    except ConfluenceExternalError as error:

        assert (
            error.retryable
            == expected_retryable
        )

        assert (
            error.status_code
            == expected_status_code
        )

        print(
            f"{name}: OK "
            f"| retryable={error.retryable} "
            f"| status={error.status_code}"
        )

        return

    raise AssertionError(
        f"{name}: se esperaba "
        "ConfluenceExternalError."
    )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST ERRORES EXTERNOS CONFLUENCE - MOCK"
    )

    print(
        "=" * 80
    )

    test_case(
        "Timeout",
        requests.Timeout(),
        True,
    )

    test_case(
        "ConnectionError",
        requests.ConnectionError(),
        True,
    )

    test_case(
        "HTTP 429",
        make_http_error(429),
        True,
        429,
    )

    test_case(
        "HTTP 500",
        make_http_error(500),
        True,
        500,
    )

    test_case(
        "HTTP 503",
        make_http_error(503),
        True,
        503,
    )

    test_case(
        "HTTP 400",
        make_http_error(400),
        False,
        400,
    )

    test_case(
        "HTTP 401",
        make_http_error(401),
        False,
        401,
    )

    test_case(
        "HTTP 403",
        make_http_error(403),
        False,
        403,
    )

    test_case(
        "HTTP 404",
        make_http_error(404),
        False,
        404,
    )

    # Verificar además que _request aplica
    # automáticamente el timeout configurado.

    session = Mock()

    response = Mock()
    response.raise_for_status.return_value = None

    session.request.return_value = (
        response
    )

    with patch(
        "backend.app.connectors."
        "confluence.CONFLUENCE_TIMEOUT_SECONDS",
        30,
    ):

        _request(
            session=session,
            method="GET",
            url="https://example.test",
        )

    assert (
        session.request.call_args.kwargs[
            "timeout"
        ]
        == 30
    )

    print(
        "Timeout configurado: OK | 30 s"
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "Confluence clasifica correctamente "
        "los errores externos y aplica timeout."
    )


if __name__ == "__main__":
    main()