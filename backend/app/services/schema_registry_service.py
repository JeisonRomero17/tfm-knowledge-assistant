from backend.app.core.schema_registry import (
    SCHEMA_REGISTRY,
)

from backend.app.services.schema_introspection import (
    introspect_database,
)

from backend.app.services.performance_service import measure_stage

import copy
from contextvars import ContextVar
from functools import wraps

_schema_snapshot = ContextVar(
    "request_schema_snapshot",
    default=None,
)


def schema_snapshot_scope(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        # Cada petición comienza con una caché nueva.
        token = _schema_snapshot.set({})

        try:
            return function(*args, **kwargs)
        finally:
            # También se limpia si ocurre una excepción.
            _schema_snapshot.reset(token)

    return wrapped


def reuse_schema_snapshot(function):
    @wraps(function)
    def wrapped(domain):
        snapshot = _schema_snapshot.get()

        # Fuera de una petición instrumentada,
        # conservar el comportamiento original.
        if snapshot is None:
            return function(domain)

        if domain in snapshot:
            print(
                f"[SQL SCHEMA CACHE] hit domain={domain}"
            )
            return copy.deepcopy(snapshot[domain])

        result = function(domain)

        # Guardar únicamente lecturas que terminaron correctamente.
        snapshot[domain] = copy.deepcopy(result)

        print(
            f"[SQL SCHEMA CACHE] miss domain={domain}"
        )
        return result

    return wrapped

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

@measure_stage("sql.schema_total")
@reuse_schema_snapshot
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