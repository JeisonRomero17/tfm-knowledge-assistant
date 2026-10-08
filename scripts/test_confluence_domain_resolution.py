from pprint import pprint

from backend.app.connectors.confluence import (
    get_space,
    get_pages,
)

from backend.app.services.confluence_document_service import (
    build_document,
)

from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
    resolve_confluence_domain,
)


EXPECTED_DOMAINS = {
    "Atlas - Arquitectura": "atlas",
    "Boreal - Arquitectura": "boreal",
    "Cobalto - Arquitectura": "cobalto",
    "Estándares de desarrollo": None,
    "Procedimiento general de soporte": None,
    "TFM - Prueba de contenido enriquecido": None,
}


def main():

    print("=" * 80)
    print("TEST - RESOLUCIÓN DE DOMINIO CONFLUENCE")
    print("=" * 80)

    space = get_space()

    pages = get_pages(
        space["id"]
    )

    pages_by_id = {
        str(page["id"]): page
        for page in pages
    }

    catalog_service = (
        ProjectCatalogService()
    )

    confluence_projects = (
        catalog_service
        ._discover_confluence_projects()
    )

    print()
    print("PROYECTOS:")
    pprint(confluence_projects)

    print()
    print("=" * 80)
    print("RESOLUCIÓN")
    print("=" * 80)

    results = {}

    for page in pages:

        title = page.get(
            "title"
        )

        if title not in EXPECTED_DOMAINS:
            continue

        document = build_document(
            space,
            page,
            pages_by_id,
        )

        domain = (
            resolve_confluence_domain(
                document,
                confluence_projects,
            )
        )

        results[title] = domain

        print()
        print("Página:", title)
        print(
            "Page ID:",
            document["page_id"],
        )
        print(
            "Path:",
            document["path"],
        )
        print(
            "Ancestros:",
            document["ancestors"],
        )
        print(
            "Dominio:",
            domain,
        )
        print(
            "Esperado:",
            EXPECTED_DOMAINS[
                title
            ],
        )

    print()
    print("=" * 80)
    print("VALIDACIÓN")
    print("=" * 80)

    for (
        title,
        expected_domain,
    ) in EXPECTED_DOMAINS.items():

        actual_domain = results.get(
            title
        )

        valid = (
            actual_domain
            == expected_domain
        )

        print(
            f"{title}: "
            f"{actual_domain} "
            f"-> "
            f"{valid}"
        )

        assert valid

    assert (
        set(results.keys())
        == set(EXPECTED_DOMAINS.keys())
    )

    print()
    print("RESULTADO: OK")


if __name__ == "__main__":
    main()