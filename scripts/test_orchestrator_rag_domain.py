from types import SimpleNamespace

from backend.app.services.orchestrator_service import (
    OrchestratorService,
)


def validate_case(
    orchestrator,
    domain,
    query,
):

    print()
    print("=" * 80)
    print(f"DOMAIN: {domain}")
    print("=" * 80)

    step = SimpleNamespace(
        tool="rag_search",
        domain=domain,
        query=query,
    )

    results = orchestrator._execute_rag(
        step
    )

    assert results, (
        f"No se recuperó evidencia para {domain}."
    )

    allowed_domains = {
        domain,
        None,
    }

    actual_domains = {
        result.get("domain")
        for result in results
    }

    invalid_domains = (
        actual_domains
        - allowed_domains
    )

    for index, result in enumerate(
        results,
        start=1,
    ):
        print()
        print(
            f"[{index}]",
            result.get("page_title"),
        )
        print(
            "domain:",
            result.get("domain"),
        )
        print(
            "similarity:",
            result.get("similarity"),
        )
        print(
            "retrieval_method:",
            result.get(
                "retrieval_method"
            ),
        )

    print()
    print(
        "Dominios encontrados:",
        actual_domains,
    )

    assert not invalid_domains, (
        f"{domain}: se recuperaron chunks "
        f"de dominios no permitidos: "
        f"{invalid_domains}"
    )

    assert domain in actual_domains, (
        f"{domain}: no apareció evidencia "
        f"del propio dominio."
    )

    print("VALIDACIÓN: OK")


def main():

    print("=" * 80)
    print(
        "TEST - ORCHESTRATOR -> RAG DOMAIN"
    )
    print("=" * 80)

    orchestrator = OrchestratorService()

    # ------------------------------------------------------------
    # Atlas
    # ------------------------------------------------------------

    validate_case(
        orchestrator=orchestrator,
        domain="atlas",
        query=(
            "¿Cuál es la política de "
            "reintentos para errores funcionales?"
        ),
    )

    # ------------------------------------------------------------
    # Boreal
    # ------------------------------------------------------------

    validate_case(
        orchestrator=orchestrator,
        domain="boreal",
        query=(
            "¿Cuál es la política de "
            "reintentos para errores técnicos?"
        ),
    )

    # ------------------------------------------------------------
    # Cobalto
    # ------------------------------------------------------------

    validate_case(
        orchestrator=orchestrator,
        domain="cobalto",
        query=(
            "¿Cuál es el tiempo máximo de "
            "atención para una solicitud CRITICAL?"
        ),
    )

    # ------------------------------------------------------------
    # Documento global desde Atlas
    # ------------------------------------------------------------

    print()
    print("=" * 80)
    print(
        "GLOBAL DOCUMENT FROM ATLAS"
    )
    print("=" * 80)

    step = SimpleNamespace(
        tool="rag_search",
        domain="atlas",
        query=(
            "En Hoja2 del archivo "
            "prueba_excel.xlsx, "
            "¿qué información aparece?"
        ),
    )

    results = orchestrator._execute_rag(
        step
    )

    excel_results = [
        result
        for result in results
        if (
            result.get(
                "content_metadata",
                {},
            ).get(
                "attachment_filename"
            )
            == "prueba_excel.xlsx"
        )
    ]

    assert excel_results, (
        "El documento global "
        "prueba_excel.xlsx no fue recuperado."
    )

    for result in excel_results:

        print()
        print(
            result.get("page_title"),
        )
        print(
            "domain:",
            result.get("domain"),
        )
        print(
            "sheet:",
            result.get(
                "content_metadata",
                {},
            ).get(
                "sheet_name"
            ),
        )
        print(
            "retrieval_method:",
            result.get(
                "retrieval_method"
            ),
        )

    assert all(
        result.get("domain") is None
        for result in excel_results
    )

    print()
    print(
        "DOCUMENTO GLOBAL DESDE ATLAS: OK"
    )

    print()
    print("=" * 80)
    print(
        "RESULTADO FINAL: OK"
    )
    print("=" * 80)


if __name__ == "__main__":
    main()