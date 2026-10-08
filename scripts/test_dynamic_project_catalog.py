from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
)


def main():

    service = ProjectCatalogService()

    catalog = service.get_catalog()

    print("=" * 80)
    print("DYNAMIC PROJECT CATALOG")
    print("=" * 80)

    for domain, project in catalog.items():

        print()
        print("DOMAIN:", domain)
        print("NAME:", project["name"])

        print(
            "CONFLUENCE:",
            project["confluence"]["detected"],
        )

        print(
            "MONDAY:",
            project["monday"]["detected"],
        )

        print(
            "POSTGRESQL:",
            project["sql"]["configured"],
        )

        print(
            "MONDAY BOARD ID:",
            project["monday"]["board_id"],
        )


if __name__ == "__main__":
    main()