from backend.app.services.monday_service import (
    MondayService,
)


def main():

    service = MondayService()

    print("=" * 80)
    print("MONDAY DOMAIN SEARCH")
    print("=" * 80)

    for domain in [
        "atlas",
        "boreal",
        "cobalto",
        "orion",
    ]:

        result = service.search(
            project=domain,
            query=None,
        )

        items = result["items"]

        print()
        print("DOMAIN:", domain)
        print("ITEMS:", len(items))

        for item in items:
            print(
                "-",
                item["task"],
                "| board:",
                item["board_name"],
                "| domain:",
                item["domain"],
            )


if __name__ == "__main__":
    main()