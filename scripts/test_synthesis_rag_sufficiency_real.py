from backend.app.services.synthesis_service import (
    SynthesisService,
)


def print_result(
    title,
    result,
):
    print(
        "\n"
        + "-" * 80
    )

    print(title)

    print("-" * 80)

    print(
        "\nRESPUESTA:"
    )

    print(
        result.answer
    )

    print(
        "\nFUENTES:"
    )

    for source in result.sources:
        print(
            f"- {source.source}: "
            f"{source.title}"
        )

    print(
        "\nEVIDENCIA SUFICIENTE:"
    )

    print(
        result.evidence_sufficient
    )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST SUFICIENCIA DE EVIDENCIA RAG - LLM REAL"
    )

    print(
        "=" * 80
    )

    service = SynthesisService()

    # ========================================================
    # CASO 1
    # RAG ejecutado correctamente, pero sin chunks.
    # ========================================================

    result_1 = service.synthesize(
        question=(
            "¿Cuál es la política de vacaciones "
            "de NovaCorp?"
        ),
        step_results={
            "step_1": {
                "tool": "rag_search",
                "status": "success",
                "result": [],
                "error": None,
            }
        },
    )

    print_result(
        "CASO 1 - RAG VACÍO",
        result_1,
    )

    assert result_1.sources == []

    # No verificamos texto literal.
    # Solo que no invente una fuente.
    assert result_1.answer

    assert (
        result_1.evidence_sufficient
        is False
    )
    # ========================================================
    # CASO 2
    # Documentación relacionada, pero no contiene
    # la información solicitada.
    # ========================================================

    result_2 = service.synthesize(
        question=(
            "¿Quién es el gerente responsable "
            "del proyecto Cobalto?"
        ),
        step_results={
            "step_1": {
                "tool": "rag_search",
                "status": "success",
                "result": [
                    {
                        "page_title":
                            "Cobalto - Seguridad y roles",
                        "section":
                            "Roles",
                        "text": (
                            "Los agentes gestionan los casos "
                            "asignados. Los supervisores pueden "
                            "reasignar casos y revisar métricas "
                            "del equipo."
                        ),
                        "similarity": 0.57,
                        "web_url":
                            "https://example.test/cobalto",
                    }
                ],
                "error": None,
            }
        },
    )

    print_result(
        "CASO 2 - EVIDENCIA RELACIONADA PERO INSUFICIENTE",
        result_2,
    )

    # Si la evidencia es insuficiente,
    # synthesize() no debe exponer fuentes.
    assert result_2.sources == []

    assert result_2.answer

    assert (
        result_2.evidence_sufficient
        is False
    )
        
    # ========================================================
    # CASO 3
    # La respuesta necesita combinar dos chunks.
    # ========================================================

    result_3 = service.synthesize(
        question=(
            "¿Qué debe ocurrir con una factura "
            "rechazada antes de poder reprocesarla?"
        ),
        step_results={
            "step_1": {
                "tool": "rag_search",
                "status": "success",
                "result": [
                    {
                        "page_title":
                            "Atlas - Facturación",
                        "section":
                            "Revisión de rechazos",
                        "text": (
                            "Las facturas rechazadas deben "
                            "ser revisadas manualmente para "
                            "identificar la causa del rechazo."
                        ),
                        "similarity": 0.74,
                        "web_url":
                            "https://example.test/atlas/rechazos",
                    },
                    {
                        "page_title":
                            "Atlas - Facturación",
                        "section":
                            "Reprocesamiento",
                        "text": (
                            "Una factura puede reprocesarse "
                            "únicamente después de corregir "
                            "el error que provocó el rechazo."
                        ),
                        "similarity": 0.71,
                        "web_url":
                            "https://example.test/atlas/reproceso",
                    },
                ],
                "error": None,
            }
        },
    )

    print_result(
        "CASO 3 - EVIDENCIA DISTRIBUIDA EN DOS CHUNKS",
        result_3,
    )

    assert result_3.answer

    assert len(
        result_3.sources
    ) == 2

    assert (
        result_3.evidence_sufficient
        is True
    )
    
    source_sections = {
        source.metadata.get(
            "section"
        )
        for source in result_3.sources
    }

    assert (
        "Revisión de rechazos"
        in source_sections
    )

    assert (
        "Reprocesamiento"
        in source_sections
    )

    print(
        "\n"
        + "=" * 80
    )

    print(
        "RESULTADO: OK"
    )

    print(
        "=" * 80
    )

    print(
        "\nEl modelo distingue ausencia de evidencia, "
        "evidencia relacionada pero insuficiente y "
        "evidencia suficiente distribuida en varios chunks."
    )


if __name__ == "__main__":
    main()