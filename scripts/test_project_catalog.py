from pprint import pprint

from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
)


def main():

    service = (
        ProjectCatalogService()
    )

    catalog = (
        service.get_catalog()
    )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "PROJECT CATALOG"
    )

    print(
        "=" * 80
    )

    for (
        project_id,
        project,
    ) in catalog.items():

        print(
            "\n"
            + "-" * 80
        )

        print(
            f"{project['name']} "
            f"({project_id})"
        )

        print(
            "-" * 80
        )

        print(
            "\nConfluence:"
        )

        pprint(
            project["confluence"]
        )

        print(
            "\nMonday:"
        )

        pprint(
            project["monday"]
        )

        print(
            "\nPostgreSQL:"
        )

        pprint(
            project["sql"]
        )

    print(
        "\n"
        + "=" * 80
    )

    print(
        f"TOTAL DE PROYECTOS: "
        f"{len(catalog)}"
    )

    print(
        "=" * 80
    )


if __name__ == "__main__":
    main()