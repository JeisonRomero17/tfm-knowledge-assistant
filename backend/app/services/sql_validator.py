import re

from backend.app.core.schema_registry import (
    SCHEMA_REGISTRY,
)


FORBIDDEN_KEYWORDS = {
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "CREATE",
    "TRUNCATE",
    "MERGE",
    "GRANT",
    "REVOKE",
    "COPY",
    "CALL",
    "DO",
}


TABLE_PATTERN = re.compile(
    r"""
    \b(?:FROM|JOIN)\s+
    (?P<table>
        [a-zA-Z_][a-zA-Z0-9_]*
        \.
        [a-zA-Z_][a-zA-Z0-9_]*
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)


class SQLValidationError(ValueError):
    pass


def get_authorized_tables(
    domain: str,
) -> set[str]:

    normalized_domain = (
        domain
        .strip()
        .lower()
    )

    if normalized_domain not in SCHEMA_REGISTRY:

        raise SQLValidationError(
            f"Dominio no autorizado: {domain}"
        )

    return set(
        SCHEMA_REGISTRY[
            normalized_domain
        ]["tables"].keys()
    )


def extract_tables(
    sql: str,
) -> set[str]:

    return {
        match.group("table").lower()
        for match in TABLE_PATTERN.finditer(sql)
    }


def validate_sql(
    sql: str,
    domain: str,
) -> dict:

    if not sql:
        raise SQLValidationError(
            "La consulta SQL está vacía."
        )

    normalized_sql = sql.strip()

    # --------------------------------------------------
    # 1. Una sola sentencia
    # --------------------------------------------------

    without_final_semicolon = (
        normalized_sql[:-1]
        if normalized_sql.endswith(";")
        else normalized_sql
    )

    if ";" in without_final_semicolon:

        raise SQLValidationError(
            "Solo se permite una sentencia SQL."
        )

    # --------------------------------------------------
    # 2. Solo SELECT o WITH
    # --------------------------------------------------

    first_word_match = re.match(
        r"^\s*([a-zA-Z]+)",
        normalized_sql,
    )

    if not first_word_match:

        raise SQLValidationError(
            "No se pudo identificar "
            "el tipo de sentencia SQL."
        )

    first_word = (
        first_word_match
        .group(1)
        .upper()
    )

    if first_word not in {
        "SELECT",
        "WITH",
    }:

        raise SQLValidationError(
            "Solo se permiten consultas "
            "SELECT o WITH ... SELECT."
        )

    # --------------------------------------------------
    # 3. Operaciones prohibidas
    # --------------------------------------------------

    upper_sql = normalized_sql.upper()

    for keyword in FORBIDDEN_KEYWORDS:

        if re.search(
            rf"\b{keyword}\b",
            upper_sql,
        ):

            raise SQLValidationError(
                "Operación SQL no permitida: "
                f"{keyword}"
            )

    # --------------------------------------------------
    # 4. Tablas utilizadas
    # --------------------------------------------------

    tables_used = extract_tables(
        normalized_sql
    )

    if not tables_used:

        raise SQLValidationError(
            "No se identificaron tablas "
            "en la consulta."
        )

    authorized_tables = {
        table.lower()
        for table in get_authorized_tables(
            domain
        )
    }

    unauthorized_tables = (
        tables_used
        - authorized_tables
    )

    if unauthorized_tables:

        raise SQLValidationError(
            "La consulta utiliza tablas "
            "no autorizadas para el dominio "
            f"'{domain}': "
            + ", ".join(
                sorted(
                    unauthorized_tables
                )
            )
        )

    return {
        "valid": True,
        "domain": domain,
        "tables_used": sorted(
            tables_used
        ),
    }