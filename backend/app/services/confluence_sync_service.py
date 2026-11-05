from backend.app.connectors.confluence import (
    ConfluenceExternalError,
    get_space,
    get_pages,
)

from backend.app.repositories.vector_repository import (
    get_connection,
    replace_page_chunks,
    delete_chunks_by_page,
)

from backend.app.repositories.documentary_rules_repository import (
    save_page_structure,
    delete_page_documentary_data,
)

from backend.app.repositories.confluence_sync_repository import (
    get_synced_pages,
    delete_sync_page,
    mark_sync_attempt,
    mark_sync_success,
    mark_sync_error,
)

from backend.app.services.confluence_document_service import (
    build_document,
)

from backend.app.services.indexing_policy import (
    is_indexable,
)

from backend.app.services.confluence_content_service import (
    ConfluenceContentService,
)

from backend.app.services.embedding_service import (
    EmbeddingService,
)

from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
)

import time

class RetryableSyncError(Exception):
    """
    Error temporal que permite reintentar la sincronización.
    """
    pass


class NonRetryableSyncError(Exception):
    """
    Error definitivo que no debe reintentarse.
    """
    pass

class ConfluenceSyncService:
    """
    Servicio responsable de detectar y posteriormente
    sincronizar cambios entre Confluence y el índice
    documental local.

    El estado de sincronización se obtiene desde
    confluence_sync_pages.

    En esta etapa detect_changes() únicamente detecta
    diferencias. No modifica todavía el índice vectorial.
    """

    def detect_changes(
        self,
        space: dict | None = None,
        pages: list[dict] | None = None,
    ) -> dict:

        # ====================================================
        # 1. Estado actual de Confluence
        # ====================================================

        if space is None:
            space = get_space()

        if pages is None:
            pages = get_pages(
                space["id"]
            )

        remote_pages = {}

        for page in pages:

            page_id = str(
                page["id"]
            )

            version_data = (
                page.get("version")
                or {}
            )

            remote_pages[
                page_id
            ] = {
                "page_id": page_id,
                "page_title": page.get(
                    "title"
                ),
                "space_id": str(
                    space["id"]
                ),
                "version": version_data.get(
                    "number"
                ),
                "updated_at": version_data.get(
                    "createdAt"
                ),
            }

        # ====================================================
        # 2. Estado registrado de sincronización
        # ====================================================

        connection = get_connection()

        try:

            synced_pages = (
                get_synced_pages(
                    connection
                )
            )

        finally:

            connection.close()

        # ====================================================
        # 3. Clasificación
        # ====================================================

        new_pages = []
        updated_pages = []
        unchanged_pages = []
        deleted_pages = []

        for (
            page_id,
            remote_page,
        ) in remote_pages.items():

            synced_page = (
                synced_pages.get(
                    page_id
                )
            )

            # -----------------------------------------------
            # Página nueva
            # -----------------------------------------------

            if synced_page is None:

                new_pages.append(
                    remote_page
                )

                continue

            # -----------------------------------------------
            # Página modificada
            # -----------------------------------------------

            remote_version = (
                remote_page.get(
                    "version"
                )
            )

            synced_version = (
                synced_page.get(
                    "version"
                )
            )

            if (
                remote_version
                != synced_version
            ):

                updated_pages.append({
                    **remote_page,
                    "synced_version": (
                        synced_version
                    ),
                    "sync_status": (
                        synced_page.get(
                            "sync_status"
                        )
                    ),
                })

                continue

            # -----------------------------------------------
            # Sin cambios
            # -----------------------------------------------

            unchanged_pages.append({
                **remote_page,
                "sync_status": (
                    synced_page.get(
                        "sync_status"
                    )
                ),
            })

        # ====================================================
        # 4. Páginas eliminadas de Confluence
        # ====================================================

        for (
            page_id,
            synced_page,
        ) in synced_pages.items():

            if page_id not in remote_pages:

                deleted_pages.append(
                    synced_page
                )

        # ====================================================
        # 5. Resultado
        # ====================================================

        return {
            "space": {
                "id": str(
                    space["id"]
                ),
                "key": space["key"],
                "name": space["name"],
            },

            "summary": {
                "remote_pages": len(
                    remote_pages
                ),
                "synced_pages": len(
                    synced_pages
                ),
                "new": len(
                    new_pages
                ),
                "updated": len(
                    updated_pages
                ),
                "unchanged": len(
                    unchanged_pages
                ),
                "deleted": len(
                    deleted_pages
                ),
            },

            "new": new_pages,
            "updated": updated_pages,
            "unchanged": unchanged_pages,
            "deleted": deleted_pages,
        }

    def sync_page(
        self,
        space: dict,
        page: dict,
        pages_by_id: dict[str, dict],
        confluence_projects: dict[str, dict] | None = None,
    ) -> dict:
        """
        Sincroniza una única página de Confluence.

        Flujo:
        1. Construye el documento normalizado.
        2. Registra el intento de sincronización.
        3. Evalúa la política de indexación.
        4. Genera chunks y embeddings.
        5. Reemplaza atómicamente los chunks.
        6. Registra el éxito.

        Si ocurre un error:
        - se preserva la última versión válida del índice;
        - se registra el estado error;
        - se relanza la excepción.
        """

        page_id = str(
            page["id"]
        )

        # ====================================================
        # 1. Construir documento
        # ====================================================

        document = build_document(
            space=space,
            page=page,
            pages_by_id=pages_by_id,
            confluence_projects=confluence_projects,
        )

        space_id = str(
            space["id"]
        )

        page_title = document[
            "page_title"
        ]

        version = document[
            "version"
        ]

        updated_at = document[
            "updated_at"
        ]

        # ====================================================
        # 2. Registrar intento
        #
        # Esta operación se confirma independientemente.
        # ====================================================

        connection = get_connection()

        try:

            mark_sync_attempt(
                connection=connection,
                page_id=page_id,
                space_id=space_id,
                page_title=page_title,
                remote_version=version,
                remote_updated_at=updated_at,
            )

            connection.commit()

        except Exception:

            connection.rollback()

            raise

        finally:

            connection.close()

        # ====================================================
        # 3. Preparar contenido
        # ====================================================

        try:

            indexable = is_indexable(
                document
            )

            if indexable:

                content_service = (
                    ConfluenceContentService()
                )

                chunks = (
                    content_service.build_chunks(
                        document
                    )
                )

            else:

                chunks = []

            # ================================================
            # 4. Generar embeddings
            #
            # Sigue ocurriendo antes de modificar el índice.
            # ================================================

            if chunks:

                embedding_service = (
                    EmbeddingService()
                )

                embeddings = (
                    embedding_service.embed_chunks(
                        chunks
                    )
                )

            else:

                embeddings = []

            if len(chunks) != len(embeddings):

                raise RuntimeError(
                    "La cantidad de embeddings generados "
                    "no coincide con la cantidad de chunks."
                )

            # ================================================
            # 5. Reemplazo + éxito
            #
            # Ambas operaciones pertenecen a la misma
            # transacción.
            # ================================================

            connection = get_connection()

            try:

                replace_page_chunks(
                    connection=connection,
                    page_id=page_id,
                    chunks=chunks,
                    embeddings=embeddings,
                    source="confluence",
                )

                # Revisión 18: la estructura de la página (y la retirada de las
                # de versiones anteriores y sus reglas) va en la misma transacción.
                save_page_structure(
                    connection,
                    document["page_structure"],
                )

                mark_sync_success(
                    connection=connection,
                    page_id=page_id,
                    space_id=space_id,
                    page_title=page_title,
                    version=version,
                    updated_at=updated_at,
                    chunk_count=len(
                        chunks
                    ),
                )

                connection.commit()

            except Exception:

                connection.rollback()

                raise

            finally:

                connection.close()

        except Exception as error:

            # ================================================
            # 6. Registrar error
            #
            # Se utiliza una conexión/transacción nueva.
            # De esta manera el rollback anterior no elimina
            # el registro del error.
            # ================================================

            error_connection = (
                get_connection()
            )

            try:

                mark_sync_error(
                    connection=error_connection,
                    page_id=page_id,
                    space_id=space_id,
                    page_title=page_title,
                    remote_version=version,
                    remote_updated_at=updated_at,
                    error_message=str(
                        error
                    ),
                )

                error_connection.commit()

            except Exception:

                error_connection.rollback()

                raise

            finally:

                error_connection.close()

            # Por ahora relanzamos el error.
            # Más adelante sync() decidirá si debe
            # reintentarlo y continuar con otras páginas.
            raise

        # ====================================================
        # 7. Resultado
        # ====================================================

        return {
            "page_id": page_id,
            "page_title": page_title,
            "version": version,
            "indexable": indexable,
            "chunk_count": len(
                chunks
            ),
            "status": "synced",
        }

    def _sync_page_with_retry(
        self,
        space: dict,
        page: dict,
        pages_by_id: dict[str, dict],
        confluence_projects: dict[str, dict] | None = None,
        max_attempts: int = 3,
        retry_delay_seconds: float = 1.0,
    ) -> dict:
        """
        Sincroniza una página aplicando reintentos controlados.

        Los errores temporales se reintentan utilizando
        backoff exponencial.

        Los errores no reintentables finalizan inmediatamente.
        """

        page_id = str(
            page["id"]
        )

        page_title = page.get(
            "title"
        )

        last_error = None
        attempts_made = 0

        for attempt in range(
            1,
            max_attempts + 1,
        ):

            attempts_made = attempt

            try:

                result = self.sync_page(
                    space=space,
                    page=page,
                    pages_by_id=pages_by_id,
                    confluence_projects=confluence_projects,
                )

                return {
                    **result,
                    "attempts": attempt,
                }

            except ConfluenceExternalError as error:

                if not error.retryable:
                    return {
                        "page_id": page_id,
                        "page_title": page_title,
                        "status": "failed",
                        "attempts": attempt,
                        "error": str(error),
                        "retryable": False,
                    }

                last_error = error

                if attempt >= max_attempts:
                    break

                delay = (
                    retry_delay_seconds
                    * (2 ** (attempt - 1))
                )

                if delay > 0:
                    time.sleep(
                        delay
                    )

            except NonRetryableSyncError as error:

                return {
                    "page_id": page_id,
                    "page_title": page_title,
                    "status": "failed",
                    "attempts": attempt,
                    "error": str(error),
                    "retryable": False,
                }

            except Exception as error:

                last_error = error

                if attempt >= max_attempts:
                    break

                delay = (
                    retry_delay_seconds
                    * (2 ** (attempt - 1))
                )

                if delay > 0:

                    time.sleep(
                        delay
                    )

        return {
            "page_id": page_id,
            "page_title": page_title,
            "status": "failed",
            "attempts": attempts_made,
            "error": str(
                last_error
            ),
            "retryable": True,
        }

    def delete_page(
        self,
        page_id: str,
    ) -> dict:
        """
        Elimina del índice vectorial y del registro de
        sincronización una página que ya no existe en
        Confluence.

        Ambas operaciones forman parte de la misma
        transacción.
        """

        page_id = str(
            page_id
        )

        connection = get_connection()

        try:

            delete_chunks_by_page(
                connection=connection,
                page_id=page_id,
                source="confluence",
            )

            delete_page_documentary_data(
                connection,
                page_id,
            )

            delete_sync_page(
                connection=connection,
                page_id=page_id,
            )

            connection.commit()

        except Exception:

            connection.rollback()

            raise

        finally:

            connection.close()

        return {
            "page_id": page_id,
            "status": "deleted",
        }

    def sync(
        self,
        allow_deletions: bool = False,
    ) -> dict:
        """
        Ejecuta una sincronización incremental de Confluence.

        - Las páginas nuevas se indexan.
        - Las páginas modificadas se reindexan.
        - Las páginas eliminadas se retiran del índice.
        - Las páginas sin cambios no se procesan.
        - Un fallo en una página no detiene la sincronización
        de las demás páginas.
        """

        # ========================================================
        # 1. Detectar cambios
        # ========================================================

        # Obtener un único snapshot de Confluence
        space = get_space()

        pages = get_pages(
            space["id"]
        )

        # Detectar cambios utilizando el mismo snapshot
        changes = self.detect_changes(
            space=space,
            pages=pages,
        )

        pages_by_id = {
            str(page["id"]): page
            for page in pages
        }

        confluence_projects = (
            ProjectCatalogService()
            ._discover_confluence_projects()
        )

        results = {
            "new": [],
            "updated": [],
            "deleted": [],
            "unchanged": [],
        }

        # ========================================================
        # 3. Páginas nuevas
        # ========================================================

        for change in changes["new"]:

            page_id = str(
                change["page_id"]
            )

            page = pages_by_id.get(
                page_id
            )

            if page is None:

                results["new"].append({
                    "page_id": page_id,
                    "page_title": change.get(
                        "page_title"
                    ),
                    "status": "failed",
                    "attempts": 0,
                    "error": (
                        f"La página {page_id} fue detectada "
                        f"como nueva, pero ya no existe en el "
                        f"snapshot actual de Confluence."
                    ),
                })

                continue

            result = self._sync_page_with_retry(
                space=space,
                page=page,
                pages_by_id=pages_by_id,
                confluence_projects=confluence_projects,
            )

            results["new"].append(
                result
            )

        # ========================================================
        # 4. Páginas modificadas
        # ========================================================

        for change in changes["updated"]:

            page_id = str(
                change["page_id"]
            )

            page = pages_by_id.get(
                page_id
            )

            if page is None:

                results["updated"].append({
                    "page_id": page_id,
                    "page_title": change.get(
                        "page_title"
                    ),
                    "status": "failed",
                    "attempts": 0,
                    "error": (
                        f"La página {page_id} fue detectada "
                        f"como modificada, pero ya no existe "
                        f"en el snapshot actual de Confluence."
                    ),
                })

                continue

            result = self._sync_page_with_retry(
                space=space,
                page=page,
                pages_by_id=pages_by_id,
                confluence_projects=confluence_projects,
            )

            results["updated"].append(
                result
            )

        # ========================================================
        # 5. Páginas eliminadas
        # ========================================================

        for change in (
            changes["deleted"]
            if allow_deletions
            else []
        ):

            page_id = str(
                change["page_id"]
            )

            try:

                result = self.delete_page(
                    page_id=page_id
                )

            except Exception as error:

                result = {
                    "page_id": page_id,
                    "page_title": change.get(
                        "page_title"
                    ),
                    "status": "failed",
                    "error": str(error),
                }

            results["deleted"].append(
                result
            )

        # ========================================================
        # 6. Páginas sin cambios
        # ========================================================

        for change in changes["unchanged"]:

            results["unchanged"].append({
                "page_id": change[
                    "page_id"
                ],
                "page_title": change.get(
                    "page_title"
                ),
                "status": "unchanged",
            })

        # ========================================================
        # 7. Calcular resumen
        # ========================================================

        processed_results = (
            results["new"]
            + results["updated"]
            + results["deleted"]
        )

        failed = sum(
            1
            for result in processed_results
            if result.get("status") == "failed"
        )

        succeeded = sum(
            1
            for result in processed_results
            if result.get("status")
            in {
                "synced",
                "deleted",
            }
        )

        # ========================================================
        # 8. Resultado
        # ========================================================

        return {
            "space": changes["space"],

            "summary": {
                "new": len(
                    results["new"]
                ),
                "updated": len(
                    results["updated"]
                ),
                "deleted": len(
                    results["deleted"]
                ),
                "unchanged": len(
                    results["unchanged"]
                ),
                "succeeded": succeeded,
                "failed": failed,
            },

            "results": results,
        }