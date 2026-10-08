from pprint import pprint

from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
)


def main():

    print("=" * 80)
    print("TEST - PROJECT CATALOG / CONFLUENCE")
    print("=" * 80)

    service = ProjectCatalogService()

    projects = (
        service._discover_confluence_projects()
    )

    print()
    print("PROYECTOS DESCUBIERTOS:")
    print()

    pprint(projects)

    print()
    print("=" * 80)
    print("VALIDACIÓN")
    print("=" * 80)

    expected = {
        "atlas",
        "boreal",
        "cobalto",
    }

    discovered = set(
        projects.keys()
    )

    print(
        "Esperados:",
        expected,
    )

    print(
        "Descubiertos:",
        discovered,
    )

    print(
        "Coincidencia:",
        discovered == expected,
    )

    for project_id in expected:

        project = projects[
            project_id
        ]

        expected_label = (
            f"project-{project_id}"
        )

        print(
            f"{project_id}: "
            f"{project['label']} "
            f"-> "
            f"{project['name']}"
        )

        assert (
            project["label"].lower()
            == expected_label
        )

    assert discovered == expected

    print()
    print("RESULTADO: OK")


if __name__ == "__main__":
    main()