from backend.app.connectors.confluence import (
    get_page_ancestors,
    extract_storage,
    build_page_path,
    build_page_url,
    get_page_labels,
)

from backend.app.services.confluence_normalizer import (
    normalize_confluence_storage,
)

from backend.app.services.confluence_structure_service import (
    structure_from_storage,
)

from backend.app.services.project_catalog_service import (
    resolve_confluence_domain,
)

def build_document(
    space: dict,
    page: dict,
    pages_by_id: dict[str, dict],
    confluence_projects: dict[str, dict] | None = None,
) -> dict:
    """
    Convierte una página de Confluence en un documento
    estructurado listo para las siguientes etapas del RAG.
    """

    page_id = str(
        page["id"]
    )

    page_title = page[
        "title"
    ]

    # ========================================================
    # Labels
    # ========================================================

    labels = get_page_labels(
        page_id
    )

    # ========================================================
    # Ancestros
    # ========================================================

    ancestors = get_page_ancestors(
        page_id
    )

    ancestor_metadata = []

    for ancestor in ancestors:

        ancestor_id = str(
            ancestor.get("id")
        )

        ancestor_page = (
            pages_by_id.get(
                ancestor_id
            )
        )

        ancestor_metadata.append({
            "id": ancestor_id,
            "title": (
                ancestor_page.get(
                    "title"
                )
                if ancestor_page
                else None
            ),
        })

    # ========================================================
    # Padre
    # ========================================================

    parent_id = page.get(
        "parentId"
    )

    parent_page = (
        pages_by_id.get(
            str(parent_id)
        )
        if parent_id
        else None
    )

    parent_title = (
        parent_page.get(
            "title"
        )
        if parent_page
        else None
    )

    # ========================================================
    # Versión
    # ========================================================

    version = (
        page.get(
            "version"
        )
        or {}
    )

    # ========================================================
    # Contenido
    # ========================================================

    storage = extract_storage(
        page
    )

    normalized_content = (
        normalize_confluence_storage(
            storage
        )
    )

    # Revisión 18: estructura de la página (bloques, unidades y contexto) desde el
    # mismo HTML; el texto normalizado de la RAG no cambia.
    page_structure = structure_from_storage(
        storage, page_id, version.get("number"), page_title
    )

    # ========================================================
    # Documento normalizado
    # ========================================================

    document = {
        "source": "confluence",

        "space_id": str(
            space["id"]
        ),

        "space_key": space[
            "key"
        ],

        "page_id": page_id,

        "page_title": page_title,

        "status": page.get(
            "status"
        ),

        "labels": labels,

        "parent_id": (
            str(parent_id)
            if parent_id
            else None
        ),

        "parent_title": (
            parent_title
        ),

        "ancestors": (
            ancestor_metadata
        ),

        "path": build_page_path(
            ancestor_metadata,
            page_title,
        ),

        "version": version.get(
            "number"
        ),

        "page_structure": page_structure,

        "created_at": page.get(
            "createdAt"
        ),

        "updated_at": version.get(
            "createdAt"
        ),

        "web_url": build_page_url(
            page
        ),

        "content": (
            normalized_content
        ),
    }

    # ========================================================
    # Dominio lógico
    # ========================================================

    if confluence_projects is not None:

        document["domain"] = (
            resolve_confluence_domain(
                document,
                confluence_projects,
            )
        )

    else:

        document["domain"] = None

    return document