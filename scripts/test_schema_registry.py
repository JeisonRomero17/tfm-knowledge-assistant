from backend.app.services.schema_registry_service import (
    get_domain_schema,
)


def main():

    domains = [
        "atlas",
        "boreal",
        "cobalto",
    ]

    for domain in domains:

        schema = get_domain_schema(
            domain
        )

        print(
            "\n"
            + "=" * 70
        )

        print(
            f"{schema['name']} "
            f"({schema['domain']})"
        )

        print(
            schema["description"]
        )

        print(
            f"Tablas autorizadas: "
            f"{len(schema['tables'])}"
        )

        for table in schema["tables"]:

            print(
                f"\n  {table['qualified_name']}"
            )

            print(
                f"    {table['description']}"
            )

            print(
                f"    Columnas: "
                f"{len(table['columns'])}"
            )

            print(
                f"    FK: "
                f"{len(table['foreign_keys'])}"
            )

            categorical = (
                table[
                    "categorical_values"
                ]
            )

            if categorical:

                print(
                    "    Valores categóricos:"
                )

                for (
                    column,
                    values,
                ) in categorical.items():

                    print(
                        f"      {column}: "
                        f"{', '.join(values)}"
                    )


if __name__ == "__main__":
    main()