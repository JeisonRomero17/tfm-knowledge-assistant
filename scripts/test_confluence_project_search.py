import time

from backend.app.connectors.confluence import (
    search_project_pages,
)


def main():

    start = time.perf_counter()

    pages = search_project_pages()

    elapsed = time.perf_counter() - start

    print("=" * 70)
    print("CONFLUENCE PROJECT SEARCH")
    print("=" * 70)

    for page in pages:
        print(
            page["id"],
            page["title"],
            page["labels"],
        )

    print()
    print("TOTAL:", len(pages))
    print("TIEMPO:", round(elapsed, 2), "s")

    assert len(pages) >= 3

    domains = {
        label.removeprefix("project-")
        for page in pages
        for label in page["labels"]
    }

    assert {
        "atlas",
        "boreal",
        "cobalto",
    }.issubset(domains)

    print("PASS")


if __name__ == "__main__":
    main()