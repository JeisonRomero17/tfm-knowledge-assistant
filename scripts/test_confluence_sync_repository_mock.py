from unittest.mock import MagicMock

from backend.app.repositories.confluence_sync_repository import (
    mark_sync_attempt,
    mark_sync_success,
    mark_sync_error,
)


def main():

    connection = MagicMock()

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST ESTADOS DE SINCRONIZACIÓN - REPOSITORY MOCK"
    )

    print(
        "=" * 80
    )

    # ========================================================
    # 1. Inicio
    # ========================================================

    mark_sync_attempt(
        connection=connection,
        page_id="100",
        space_id="98332",
        page_title="Atlas - Reglas de negocio",
        remote_version=4,
        remote_updated_at="2026-09-28T10:00:00Z",
    )

    assert connection.execute.call_count == 1

    attempt_params = (
        connection.execute.call_args_list[0][0][1]
    )

    assert attempt_params["page_id"] == "100"
    assert attempt_params["remote_version"] == 4

    # ========================================================
    # 2. Éxito
    # ========================================================

    mark_sync_success(
        connection=connection,
        page_id="100",
        space_id="98332",
        page_title="Atlas - Reglas de negocio",
        version=4,
        updated_at="2026-09-28T10:00:00Z",
        chunk_count=3,
    )

    assert connection.execute.call_count == 2

    success_params = (
        connection.execute.call_args_list[1][0][1]
    )

    assert success_params["version"] == 4
    assert success_params["chunk_count"] == 3

    # ========================================================
    # 3. Error
    # ========================================================

    mark_sync_error(
        connection=connection,
        page_id="100",
        space_id="98332",
        page_title="Atlas - Reglas de negocio",
        remote_version=5,
        remote_updated_at="2026-09-28T11:00:00Z",
        error_message="Error simulado.",
    )

    assert connection.execute.call_count == 3

    error_params = (
        connection.execute.call_args_list[2][0][1]
    )

    assert error_params["remote_version"] == 5

    assert (
        error_params["error_message"]
        == "Error simulado."
    )

    # ========================================================
    # IMPORTANTE
    # ========================================================

    # Ninguna función del repositorio debe decidir la
    # transacción.
    connection.commit.assert_not_called()
    connection.rollback.assert_not_called()

    print("\nmark_sync_attempt: OK")
    print("mark_sync_success: OK")
    print("mark_sync_error: OK")

    print("\nCommit interno:")
    print("NO")

    print("\nRollback interno:")
    print("NO")

    print("\nRESULTADO: OK")

    print(
        "El repositorio permite registrar intento, éxito "
        "y error sin controlar internamente la transacción."
    )


if __name__ == "__main__":
    main()