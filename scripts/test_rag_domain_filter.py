from backend.app.services.rag import RAGService


def assert_allowed_domains(
    results,
    allowed_domains,
    case_name,
):
    print()
    print("=" * 80)
    print(case_name)
    print("=" * 80)

    print(
        "Resultados:",
        len(results),
    )

    for index, result in enumerate(
        results,
        start=1,
    ):
        print()
        print(
            f"[{index}] "
            f"{result.get('page_title')}"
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

    actual_domains = {
        result.get("domain")
        for result in results
    }

    invalid_domains = (
        actual_domains
        - allowed_domains
    )

    print()
    print(
        "Dominios encontrados:",
        actual_domains,
    )
    print(
        "Dominios permitidos:",
        allowed_domains,
    )

    assert not invalid_domains, (
        f"{case_name}: aparecieron dominios "
        f"no permitidos: {invalid_domains}"
    )

    print("VALIDACIÓN: OK")


def main():

    print("=" * 80)
    print("TEST - RAG DOMAIN FILTER")
    print("=" * 80)

    rag = RAGService()

    # ============================================================
    # 1. Atlas
    # ============================================================

    atlas_results = rag.search(
        query=(
            "¿Cuál es la política de reintentos "
            "para errores funcionales?"
        ),
        domain="atlas",
    )

    assert atlas_results

    assert_allowed_domains(
        results=atlas_results,
        allowed_domains={
            "atlas",
            None,
        },
        case_name=(
            "CASO 1 - ATLAS + GLOBAL"
        ),
    )

    # ============================================================
    # 2. Boreal
    # ============================================================

    boreal_results = rag.search(
        query=(
            "¿Cuál es la política de reintentos "
            "para errores técnicos?"
        ),
        domain="boreal",
    )

    assert boreal_results

    assert_allowed_domains(
        results=boreal_results,
        allowed_domains={
            "boreal",
            None,
        },
        case_name=(
            "CASO 2 - BOREAL + GLOBAL"
        ),
    )

    # ============================================================
    # 3. Cobalto
    # ============================================================

    cobalto_results = rag.search(
        query=(
            "¿Cuál es el tiempo máximo de atención "
            "para una solicitud CRITICAL?"
        ),
        domain="cobalto",
    )

    assert cobalto_results

    assert_allowed_domains(
        results=cobalto_results,
        allowed_domains={
            "cobalto",
            None,
        },
        case_name=(
            "CASO 3 - COBALTO + GLOBAL"
        ),
    )

    # ============================================================
    # 4. Sin dominio
    # ============================================================

    unrestricted_results = rag.search(
        query="arquitectura integración errores",
        domain=None,
        min_similarity=0.0,
    )

    assert unrestricted_results

    print()
    print("=" * 80)
    print("CASO 4 - SIN RESTRICCIÓN DE DOMAIN")
    print("=" * 80)

    unrestricted_domains = {
        result.get("domain")
        for result in unrestricted_results
    }

    for result in unrestricted_results:

        print(
            result.get("page_title"),
            "->",
            result.get("domain"),
        )

    print()
    print(
        "Dominios recuperados:",
        unrestricted_domains,
    )

    # No exigimos que aparezcan los 4 dominios.
    # Top-K sigue siendo un ranking semántico.
    # Solo verificamos que la consulta funciona
    # sin aplicar una restricción de proyecto.

    print("VALIDACIÓN: OK")

    # ============================================================
    # 5. Documento global desde contexto Atlas
    # ============================================================

    global_results = rag.search(
        query=(
            "En Hoja2 del archivo "
            "prueba_excel.xlsx, "
            "¿qué información aparece?"
        ),
        domain="atlas",
    )

    assert global_results

    assert_allowed_domains(
        results=global_results,
        allowed_domains={
            "atlas",
            None,
        },
        case_name=(
            "CASO 5 - ATTACHMENT GLOBAL "
            "DESDE ATLAS"
        ),
    )

    excel_results = [
        result
        for result in global_results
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
        "No se recuperó prueba_excel.xlsx "
        "mediante metadata."
    )

    assert all(
        result.get("domain") is None
        for result in excel_results
    )

    print()
    print(
        "Chunks de prueba_excel.xlsx:",
        len(excel_results),
    )

    for result in excel_results:

        print(
            "-",
            result.get("content_type"),
            "| domain:",
            result.get("domain"),
            "| sheet:",
            result.get(
                "content_metadata",
                {},
            ).get(
                "sheet_name"
            ),
            "| method:",
            result.get(
                "retrieval_method"
            ),
        )

    print()
    print(
        "DOCUMENTO GLOBAL ACCESIBLE "
        "DESDE ATLAS: OK"
    )

    print()
    print("=" * 80)
    print("RESULTADO FINAL: OK")
    print("=" * 80)


if __name__ == "__main__":
    main()