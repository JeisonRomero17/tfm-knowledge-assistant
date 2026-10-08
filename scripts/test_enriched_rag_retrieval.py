from backend.app.services.rag import (
    RAGService,
)


TEST_CASES = [
    {
        "id": "ENRICHED-01",
        "query": (
            "¿Cuáles son los montos que aparecen "
            "en la Hoja2 del archivo Excel?"
        ),
        "expected_content_type": "attachment_text",
        "expected_filename": "prueba_excel.xlsx",
    },
    {
        "id": "ENRICHED-02",
        "query": (
            "¿Qué componentes aparecen en la arquitectura "
            "de microservicios del documento PDF?"
        ),
        "expected_content_type": "visual_description",
        "expected_filename": "prueba documento.pdf",
    },
    {
        "id": "ENRICHED-03",
        "query": (
            "¿Qué servicios y componentes AWS aparecen "
            "en el diagrama de la presentación?"
        ),
        "expected_content_type": "visual_description",
        "expected_filename": "prueba_presentacion.pptx",
    },
]


def main():

    print("=" * 80)
    print("TEST - RAG SOBRE CONTENIDO ENRIQUECIDO")
    print("=" * 80)

    rag = RAGService()

    passed = 0

    for case in TEST_CASES:

        print()
        print("=" * 80)
        print(case["id"])
        print("=" * 80)

        print("Pregunta:")
        print(case["query"])

        results = rag.search(
            case["query"]
        )

        print()
        print(
            "Resultados recuperados:",
            len(results),
        )

        for index, result in enumerate(
            results,
            start=1,
        ):

            print()
            print("-" * 80)
            print(
                f"Resultado {index}"
            )

            similarity = result.get(
                "similarity"
            )

            print(
                "Similarity:",
                (
                    round(
                        float(similarity),
                        4,
                    )
                    if similarity is not None
                    else None
                ),
            )

            print(
                "Método:",
                result.get(
                    "retrieval_method"
                ),
            )

            print(
                "Página:",
                result.get(
                    "page_title"
                ),
            )

            print(
                "Tipo:",
                result.get(
                    "content_type"
                ),
            )

            metadata = (
                result.get(
                    "content_metadata"
                )
                or {}
            )

            print(
                "Archivo:",
                metadata.get(
                    "attachment_filename"
                ),
            )

            print(
                "Metadata:",
                metadata,
            )

            text = (
                result.get(
                    "text"
                )
                or ""
            )

            print(
                "Texto:",
                text[:500],
            )

            print(
                "Método:",
                result.get(
                    "retrieval_method"
                ),
            )

            if len(text) > 500:
                print("...")

        expected_found = any(
            result.get("content_type")
            == case[
                "expected_content_type"
            ]
            and (
                result.get(
                    "content_metadata"
                )
                or {}
            ).get(
                "attachment_filename"
            )
            == case[
                "expected_filename"
            ]
            for result in results
        )

        print()
        print(
            "Evidencia esperada encontrada:",
            expected_found,
        )

        if expected_found:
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