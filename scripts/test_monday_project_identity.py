from backend.app.services.project_catalog_service import (
    ProjectCatalogService,
)


def main():

    service = ProjectCatalogService()

    monday_projects = (
        service._discover_monday_projects()
    )

    print("=" * 80)
    print("MONDAY PROJECT IDENTITY")
    print("=" * 80)

    for domain, project in sorted(
        monday_projects.items()
    ):

        print()
        print("DOMAIN:", domain)
        print("NAME:", project["name"])
        print("BOARD ID:", project["board_id"])
        print("STATE:", project["state"])


if __name__ == "__main__":
    main()