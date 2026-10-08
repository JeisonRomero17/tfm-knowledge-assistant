from backend.app.repositories.vector_repository import (
    get_connection,
)


CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS confluence_sync_pages (

    page_id VARCHAR(255) PRIMARY KEY,

    space_id VARCHAR(255) NOT NULL,

    page_title TEXT,

    -- Última versión correctamente sincronizada.
    version INTEGER,

    -- Fecha de actualización de la última versión
    -- correctamente sincronizada.
    updated_at TIMESTAMPTZ,

    -- Estado del último intento de sincronización.
    sync_status VARCHAR(50) NOT NULL,

    -- Momento de la última sincronización exitosa.
    last_synced_at TIMESTAMPTZ,

    chunk_count INTEGER NOT NULL DEFAULT 0,

    error_message TEXT,

    -- Información de la versión remota detectada
    -- durante el último intento.
    remote_version INTEGER,

    remote_updated_at TIMESTAMPTZ,

    -- Momento del último intento, haya terminado
    -- correctamente o con error.
    last_attempt_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    modified_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


ALTER_TABLE_SQL = """
ALTER TABLE confluence_sync_pages
ADD COLUMN IF NOT EXISTS remote_version INTEGER;

ALTER TABLE confluence_sync_pages
ADD COLUMN IF NOT EXISTS remote_updated_at TIMESTAMPTZ;

ALTER TABLE confluence_sync_pages
ADD COLUMN IF NOT EXISTS last_attempt_at TIMESTAMPTZ;
"""


def main():

    connection = get_connection()

    try:

        connection.execute(
            CREATE_TABLE_SQL
        )

        connection.execute(
            ALTER_TABLE_SQL
        )

        connection.commit()

    except Exception:

        connection.rollback()

        raise

    finally:

        connection.close()

    print(
        "\n"
        + "=" * 80
    )

    print(
        "SYNC SCHEMA INICIALIZADO"
    )

    print(
        "=" * 80
    )

    print(
        "\nTabla creada/verificada:"
    )

    print(
        "confluence_sync_pages"
    )

    print(
        "\nColumnas de control verificadas:"
    )

    print(
        "- remote_version"
    )

    print(
        "- remote_updated_at"
    )

    print(
        "- last_attempt_at"
    )


if __name__ == "__main__":
    main()