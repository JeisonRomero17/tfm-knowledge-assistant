import json

from backend.app.services.synthesis_service import (
    SynthesisService,
)


def make_service():
    return SynthesisService.__new__(
        SynthesisService
    )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST EVIDENCIA RAG PARA SYNTHESIS - MOCK"
    )

    print(
        "=" * 80
    )

    service = make_service()

    # ========================================================
    # CASO 1 - RAG vacío
    # ========================================================

    step_results = {
        "step_1": {
            "tool": "rag_search",
            "status": "success",
            "result": [],
            "error": None,
        }
    }

    evidence, evidence_index = (
        service._build_evidence(
            step_results
        )
    )

    parsed = json.loads(
        evidence
    )

    print(
        "\nCASO 1 - RAG VACÍO"
    )

    print(
        json.dumps(
            parsed,
            indent=2,
            ensure_ascii=False,
        )
    )

    assert len(parsed) == 1

    assert (
        parsed[0]["evidence_id"]
        == "step_1_rag_empty"
    )

    assert (
        parsed[0]["empty_result"]
        is True
    )

    assert (
        parsed[0]["data"]
        == []
    )

    # ========================================================
    # CASO 2 - Varios chunks
    # ========================================================

    step_results = {
        "step_1": {
            "tool": "rag_search",
            "status": "success",
            "result": [
                {
                    "page_title":
                        "Atlas - Facturación",
                    "section":
                        "Rechazos",
                    "text":
                        "Las facturas rechazadas "
                        "requieren revisión manual.",
                    "similarity": 0.72,
                },
                {
                    "page_title":
                        "Atlas - Facturación",
                    "section":
                        "Reprocesamiento",
                    "text":
                        "Después de corregir el error, "
                        "la factura puede reprocesarse.",
                    "similarity": 0.68,
                },
            ],
            "error": None,
        }
    }

    evidence, evidence_index = (
        service._build_evidence(
            step_results
        )
    )

    parsed = json.loads(
        evidence
    )

    print(
        "\nCASO 2 - MÚLTIPLES CHUNKS"
    )

    print(
        json.dumps(
            parsed,
            indent=2,
            ensure_ascii=False,
        )
    )

    assert len(parsed) == 2

    assert (
        parsed[0]["evidence_id"]
        == "step_1_rag_1"
    )

    assert (
        parsed[1]["evidence_id"]
        == "step_1_rag_2"
    )

    assert len(
        evidence_index
    ) == 2

    # ========================================================
    # CASO 3 - Fuente vacía no debe generarse
    # ========================================================

    empty_evidence = {
        "step_1_rag_empty": {
            "evidence_id":
                "step_1_rag_empty",
            "step_id": "step_1",
            "tool": "rag_search",
            "data": [],
            "empty_result": True,
        }
    }

    sources = (
        service._extract_used_sources(
            used_evidence_ids=[
                "step_1_rag_empty"
            ],
            evidence_index=(
                empty_evidence
            ),
        )
    )

    print(
        "\nCASO 3 - FUENTES PARA RAG VACÍO"
    )

    print(
        sources
    )

    assert sources == []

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
        "\nSynthesis distingue un RAG vacío "
        "de evidencia documental real y conserva "
        "múltiples chunks de forma independiente."
    )


if __name__ == "__main__":
    main()