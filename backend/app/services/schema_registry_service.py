from backend.app.core.schema_registry import (
    SCHEMA_REGISTRY,
)

from backend.app.services.schema_introspection import (
    introspect_database,
)


def get_domain(domain: str) -> dict:

    normalized_domain = (
        domain
        .strip()
        .lower()
    )

    if normalized_domain not in SCHEMA_REGISTRY:

        raise ValueError(
            f"Dominio no autorizado: {domain}"
        )

    return SCHEMA_REGISTRY[
        normalized_domain
    ]


def get_domain_schema(
    domain: str,
) -> dict:

    domain_config = get_domain(domain)

    database_schema = {
        table["qualified_name"]: table
        for table in introspect_database()
    }

    result = {
        "domain": domain,
        "name": domain_config["name"],
        "description": domain_config[
            "description"
        ],
        "tables": [],
    }

    for (
        qualified_name,
        semantic_config,
    ) in domain_config["tables"].items():

        technical_config = (
            database_schema.get(
                qualified_name
            )
        )

        if technical_config is None:

            raise ValueError(
                "La tabla configurada "
                f"'{qualified_name}' "
                "no existe en PostgreSQL."
            )

        result["tables"].append(
            {
                "qualified_name": (
                    qualified_name
                ),

                "description": (
                    semantic_config[
                        "description"
                    ]
                ),

                "columns": (
                    technical_config[
                        "columns"
                    ]
                ),

                "foreign_keys": (
                    technical_config[
                        "foreign_keys"
                    ]
                ),

                "column_descriptions": (
                    semantic_config.get(
                        "columns",
                        {},
                    )
                ),

                "categorical_values": (
                    semantic_config.get(
                        "categorical_values",
                        {},
                    )
                ),
            }
        )

    return result