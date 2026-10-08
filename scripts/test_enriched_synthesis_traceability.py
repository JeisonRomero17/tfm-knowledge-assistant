from backend.app.services.rag import (
    RAGService,
)

from backend.app.services.synthesis_service import (
    SynthesisService,
)


TEST_CASES = [
    {
        "id": "TRACE-01",
        "question": (
            "¿Cuáles son los montos que aparecen "
            "en la Hoja2 del archivo Excel?"
        ),
        "expected_filename": "prueba_excel.xlsx",
        "expected_metadata": {
            "sheet_name": "Hoja2",
        },
        "expected_answer_terms": [
            "77",
            "877",
        ],
    },
    {
        "id": "TRACE-02",
        "question": (
            "¿Qué servicios y componentes AWS aparecen "
            "en el diagrama de la presentación?"
        ),
        "expected_filename": "prueba_presentacion.pptx",
        "expected_metadata": {
            "slide_number": 2,
        },
        "expected_answer_terms": [
            "S3",
            "CloudFront",
            "CodeBuild",
        ],
    },
]


def main():

    print("=" * 80)
    print("TEST - RAG -> SÍNTESIS -> TRAZABILIDAD")
    print("=" * 80)

    rag_service = RAGService()
    synthesis_service = SynthesisService()

    passed = 0

    for case in TEST_CASES:

        print()
        print("=" * 80)
        print(case["id"])
        print("=" * 80)

        question = case["question"]

        print("Pregunta:")
        print(question)

        # ========================================================
        # 1. Recuperación real
        # ========================================================

        rag_results = rag_service.search(
            query=question
        )

        print()
        print(
            "Chunks recuperados:",
            len(rag_results),
        )

        for index, item in enumerate(
            rag_results,
            start=1,
        ):

            metadata = (
                item.get(
                    "content_metadata"
                )
                or {}
            )

            print()
            print(
                f"Chunk {index}:",
                item.get("chunk_id"),
            )
            print(
                "Tipo:",
                item.get(
                    "content_type"
                ),
            )
            print(
                "Método:",
                item.get(
                    "retrieval_method"
                ),
            )
            print(
                "Archivo:",
                metadata.get(
                    "attachment_filename"
                ),
            )
            print(
                "Hoja:",
                metadata.get(
                    "sheet_name"
                ),
            )
            print(
                "Página:",
                metadata.get(
                    "page_number"
                ),
            )
            print(
                "Diapositiva:",
                metadata.get(
                    "slide_number"
                ),
            )

        # ========================================================
        # 2. Construimos un resultado equivalente al que entrega
        #    la herramienta RAG al servicio de síntesis
        # ========================================================

        step_results = {
            "step_1": {
                "tool": "rag_search",
                "result": rag_results,
            }
        }

        # ========================================================
        # 3. Síntesis real con GPT-5.4-mini
        # ========================================================

        synthesis = (
            synthesis_service.synthesize(
                question=question,
                step_results=step_results,
            )
        )

        print()
        print("-" * 80)
        print("RESPUESTA")
        print("-" * 80)
        print(synthesis.answer)

        print()
        print(
            "Evidence sufficient:",
            synthesis.evidence_sufficient,
        )

        print()
        print("-" * 80)
        print("FUENTES UTILIZADAS")
        print("-" * 80)

        for index, source in enumerate(
            synthesis.sources,
            start=1,
        ):

            print()
            print(
                f"Fuente {index}:"
            )
            print(
                source.model_dump()
            )

        # ========================================================
        # 4. Validaciones
        # ========================================================

        answer_lower = (
            synthesis.answer.lower()
        )

        answer_ok = all(
            term.lower() in answer_lower
            for term in case[
                "expected_answer_terms"
            ]
        )

        matching_sources = []

        for source in synthesis.sources:

            metadata = (
                source.metadata
                or {}
            )

            if (
                metadata.get(
                    "attachment_filename"
                )
                == case[
                    "expected_filename"
                ]
            ):
                matching_sources.append(
                    source
                )

        source_ok = (
            len(matching_sources) > 0
        )

        metadata_ok = False

        for source in matching_sources:

            metadata = (
                source.metadata
                or {}
            )

            if all(
                metadata.get(key)
                == expected_value
                for key, expected_value
                in case[
                    "expected_metadata"
                ].items()
            ):
                metadata_ok = True
                break

        sufficient_ok = (
            synthesis.evidence_sufficient
            is True
        )

        case_ok = (
            answer_ok
            and source_ok
            and metadata_ok
            and sufficient_ok
        )

        print()
        print("-" * 80)
        print("VALIDACIÓN")
        print("-" * 80)
        print(
            "Respuesta contiene datos esperados:",
            answer_ok,
        )
        print(
            "Attachment correcto en sources:",
            source_ok,
        )
        print(
            "Metadata específica conservada:",
            metadata_ok,
        )
        print(
            "Evidencia suficiente:",
            sufficient_ok,
        )
        print(
            "CASO:",
            "OK" if case_ok else "ERROR",
        )

        if case_ok:
            passed += 1

    print()
    print("=" * 80)
    print("RESUMEN")
    print("=" * 80)
    print(
        f"Casos correctos: "
        f"{passed}/{len(TEST_CASES)}"
    )

    assert passed == len(TEST_CASES)

    print("RESULTADO: OK")


if __name__ == "__main__":
    main()