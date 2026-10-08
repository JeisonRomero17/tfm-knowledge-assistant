def get_synced_pages(
    connection,
) -> dict[str, dict]:

    result = connection.execute(
        """
        SELECT
            page_id,
            space_id,
            page_title,
            version,
            updated_at,
            sync_status,
            last_synced_at,
            chunk_count,
            error_message,
            remote_version,
            remote_updated_at,
            last_attempt_at
        FROM confluence_sync_pages;
        """
    )

    columns = [
        description.name
        for description in result.description
    ]

    pages = {}

    for row in result.fetchall():

        data = dict(
            zip(
                columns,
                row,
            )
        )

        page_id = str(
            data["page_id"]
        )

        pages[page_id] = data

    return pages


def upsert_sync_page(
    connection,
    page_id: str,
    space_id: str,
    page_title: str | None,
    version: int | None,
    updated_at,
    sync_status: str,
    chunk_count: int = 0,
    error_message: str | None = None,
):
    """
    Registra o actualiza el estado de sincronización
    de una página de Confluence.

    No realiza commit.
    """

    connection.execute(
        """
        INSERT INTO confluence_sync_pages (
            page_id,
            space_id,
            page_title,
            version,
            updated_at,
            sync_status,
            last_synced_at,
            chunk_count,
            error_message,
            modified_at
        )
        VALUES (
            %(page_id)s,
            %(space_id)s,
            %(page_title)s,
            %(version)s,
            %(updated_at)s,
            %(sync_status)s,
            NOW(),
            %(chunk_count)s,
            %(error_message)s,
            NOW()
        )

        ON CONFLICT (page_id)

        DO UPDATE SET
            space_id = EXCLUDED.space_id,
            page_title = EXCLUDED.page_title,
            version = EXCLUDED.version,
            updated_at = EXCLUDED.updated_at,
            sync_status = EXCLUDED.sync_status,
            last_synced_at = NOW(),
            chunk_count = EXCLUDED.chunk_count,
            error_message = EXCLUDED.error_message,
            modified_at = NOW();
        """,
        {
            "page_id": str(page_id),
            "space_id": str(space_id),
            "page_title": page_title,
            "version": version,
            "updated_at": updated_at,
            "sync_status": sync_status,
            "chunk_count": chunk_count,
            "error_message": error_message,
        },
    )


def delete_sync_page(
    connection,
    page_id: str,
):
    """
    Elimina el registro de sincronización asociado
    a una página eliminada de Confluence.

    No realiza commit.
    """

    connection.execute(
        """
        DELETE FROM confluence_sync_pages
        WHERE page_id = %(page_id)s;
        """,
        {
            "page_id": str(page_id),
        },
    )

def mark_sync_attempt(
    connection,
    page_id: str,
    space_id: str,
    page_title: str | None,
    remote_version: int | None,
    remote_updated_at,
):
    """
    Registra el inicio de un intento de sincronización.

    IMPORTANTE:
    No modifica version, updated_at, chunk_count ni
    last_synced_at, porque esos campos representan la
    última versión correctamente sincronizada.

    No realiza commit.
    """

    connection.execute(
        """
        INSERT INTO confluence_sync_pages (
            page_id,
            space_id,
            page_title,
            version,
            updated_at,
            sync_status,
            last_synced_at,
            chunk_count,
            error_message,
            remote_version,
            remote_updated_at,
            last_attempt_at,
            created_at,
            modified_at
        )
        VALUES (
            %(page_id)s,
            %(space_id)s,
            %(page_title)s,
            NULL,
            NULL,
            'syncing',
            NULL,
            0,
            NULL,
            %(remote_version)s,
            %(remote_updated_at)s,
            NOW(),
            NOW(),
            NOW()
        )

        ON CONFLICT (page_id)

        DO UPDATE SET
            space_id = EXCLUDED.space_id,
            page_title = EXCLUDED.page_title,
            sync_status = 'syncing',
            error_message = NULL,
            remote_version = EXCLUDED.remote_version,
            remote_updated_at = EXCLUDED.remote_updated_at,
            last_attempt_at = NOW(),
            modified_at = NOW();
        """,
        {
            "page_id": str(page_id),
            "space_id": str(space_id),
            "page_title": page_title,
            "remote_version": remote_version,
            "remote_updated_at": remote_updated_at,
        },
    )


def mark_sync_success(
    connection,
    page_id: str,
    space_id: str,
    page_title: str | None,
    version: int | None,
    updated_at,
    chunk_count: int,
):
    """
    Registra una sincronización completada correctamente.

    La versión remota pasa a ser también la última
    versión correctamente sincronizada.

    No realiza commit.
    """

    connection.execute(
        """
        INSERT INTO confluence_sync_pages (
            page_id,
            space_id,
            page_title,
            version,
            updated_at,
            sync_status,
            last_synced_at,
            chunk_count,
            error_message,
            remote_version,
            remote_updated_at,
            last_attempt_at,
            created_at,
            modified_at
        )
        VALUES (
            %(page_id)s,
            %(space_id)s,
            %(page_title)s,
            %(version)s,
            %(updated_at)s,
            'synced',
            NOW(),
            %(chunk_count)s,
            NULL,
            %(version)s,
            %(updated_at)s,
            NOW(),
            NOW(),
            NOW()
        )

        ON CONFLICT (page_id)

        DO UPDATE SET
            space_id = EXCLUDED.space_id,
            page_title = EXCLUDED.page_title,
            version = EXCLUDED.version,
            updated_at = EXCLUDED.updated_at,
            sync_status = 'synced',
            last_synced_at = NOW(),
            chunk_count = EXCLUDED.chunk_count,
            error_message = NULL,
            remote_version = EXCLUDED.remote_version,
            remote_updated_at = EXCLUDED.remote_updated_at,
            last_attempt_at = NOW(),
            modified_at = NOW();
        """,
        {
            "page_id": str(page_id),
            "space_id": str(space_id),
            "page_title": page_title,
            "version": version,
            "updated_at": updated_at,
            "chunk_count": chunk_count,
        },
    )


def mark_sync_error(
    connection,
    page_id: str,
    space_id: str,
    page_title: str | None,
    remote_version: int | None,
    remote_updated_at,
    error_message: str,
):
    """
    Registra que el último intento de sincronización falló.

    IMPORTANTE:
    Si ya existe una versión correctamente sincronizada,
    conserva version, updated_at, last_synced_at y
    chunk_count.

    No realiza commit.
    """

    connection.execute(
        """
        INSERT INTO confluence_sync_pages (
            page_id,
            space_id,
            page_title,
            version,
            updated_at,
            sync_status,
            last_synced_at,
            chunk_count,
            error_message,
            remote_version,
            remote_updated_at,
            last_attempt_at,
            created_at,
            modified_at
        )
        VALUES (
            %(page_id)s,
            %(space_id)s,
            %(page_title)s,
            NULL,
            NULL,
            'error',
            NULL,
            0,
            %(error_message)s,
            %(remote_version)s,
            %(remote_updated_at)s,
            NOW(),
            NOW(),
            NOW()
        )

        ON CONFLICT (page_id)

        DO UPDATE SET
            space_id = EXCLUDED.space_id,
            page_title = EXCLUDED.page_title,
            sync_status = 'error',
            error_message = EXCLUDED.error_message,
            remote_version = EXCLUDED.remote_version,
            remote_updated_at = EXCLUDED.remote_updated_at,
            last_attempt_at = NOW(),
            modified_at = NOW();
        """,
        {
            "page_id": str(page_id),
            "space_id": str(space_id),
            "page_title": page_title,
            "remote_version": remote_version,
            "remote_updated_at": remote_updated_at,
            "error_message": error_message,
        },
    )