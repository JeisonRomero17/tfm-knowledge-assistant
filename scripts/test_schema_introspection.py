from backend.app.services.schema_introspection import (
    introspect_database,
)


def main():

    tables = introspect_database()

    print(
        f"\nTablas operacionales descubiertas: "
        f"{len(tables)}"
    )

    for table in tables:

        print(
            "\n"
            + "=" * 70
        )

        print(
            table["qualified_name"]
        )

        print("Columnas:")

        for column in table["columns"]:

            nullable = (
                "NULL"
                if column["nullable"]
                else "NOT NULL"
            )

            print(
                f"  - {column['name']} "
                f"({column['type']}, {nullable})"
            )

        print("Foreign Keys:")

        if not table["foreign_keys"]:
            print("  - Ninguna")

        else:

            for fk in table["foreign_keys"]:

                print(
                    f"  - {fk['column']} "
                    f"-> {fk['references']}"
                )


if __name__ == "__main__":
    main()