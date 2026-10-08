from backend.app.services.sql_context_builder import (
    build_sql_context,
)


def main():

    for domain in [
        "atlas",
        "boreal",
        "cobalto",
    ]:

        print(
            "\n"
            + "=" * 80
        )

        print(
            build_sql_context(domain)
        )


if __name__ == "__main__":
    main()