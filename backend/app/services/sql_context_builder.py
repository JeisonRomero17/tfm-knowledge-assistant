from backend.app.services.schema_registry_service import (
    get_domain_schema,
)


def build_sql_context(domain: str) -> str:

    schema = get_domain_schema(domain)

    lines = []

    lines.append(
        f"DOMINIO: {schema['name']}"
    )

    lines.append(
        f"DESCRIPCIÓN: {schema['description']}"
    )

    lines.append("")

    lines.append(
        "Solo puedes utilizar las tablas y columnas "
        "descritas a continuación."
    )

    lines.append("")

    for table in schema["tables"]:

        lines.append(
            f"TABLE {table['qualified_name']}"
        )

        lines.append(
            f"Description: {table['description']}"
        )

        column_descriptions = (
            table["column_descriptions"]
        )

        categorical_values = (
            table["categorical_values"]
        )

        for column in table["columns"]:

            column_name = column["name"]
            column_type = column["type"]

            nullable = (
                "NULL"
                if column["nullable"]
                else "NOT NULL"
            )

            description = (
                column_descriptions.get(
                    column_name,
                    ""
                )
            )

            line = (
                f"  - {column_name}: "
                f"{column_type}, {nullable}"
            )

            if description:
                line += f" — {description}"

            values = categorical_values.get(
                column_name
            )

            if values:

                formatted_values = ", ".join(
                    str(value)
                    for value in values
                )

                line += (
                    f" [Valores permitidos: "
                    f"{formatted_values}]"
                )

            lines.append(line)

        if table["foreign_keys"]:

            lines.append(
                "Foreign keys:"
            )

            for fk in table["foreign_keys"]:

                lines.append(
                    f"  - {fk['column']} "
                    f"-> {fk['references']}"
                )

        lines.append("")

    return "\n".join(lines)