from backend.app.services.rag import (
    RAGService,
)

from backend.app.services.synthesis_service import (
    SynthesisService,
)


TEST_CASES = [
    {
        "id": "E2E-RAG-01",
        "type": "answerable",
        "question": (
            "¿Cuál es el tiempo máximo de atención "
            "para una solicitud crítica de Cobalto?"
        ),
        "expected_sufficient": True,
    },
    {
        "id": "E2E-RAG-02",
        "type": "related_but_not_answerable",
        "question": (
            "¿Quién es el gerente responsable "
            "del proyecto Cobalto?"
        ),
        "expected_sufficient": False,
    },
    {
        "id": "E2E-RAG-03",
        "type": "unrelated",
        "question": (
            "¿Cuál es la política de vacaciones "
            "de los empleados de NovaCorp?"
        ),
        "expected_sufficient": False,
    },
]


def print_chunks(
    chunks,
):
    if not chunks:
        print(
            "No se recuperaron chunks "
            "por encima del umbral."
        )
        return

    for index, chunk in enumerate(
        chunks,
        start=1,
    ):
        similarity = float(
            chunk["similarity"]
        )

        print(
            f"\n[{index}] "
            f"similarity={similarity:.4f}"
        )

        print(
            "Página:",
            chunk.get(
                "page_title"
            ),
        )

        print(
            "Sección:",
            chunk.get(
                "section"
            ),
        )

        text = (
            chunk.get("text")
            or ""
        )

        preview = (
            text[:400]
            .replace(
                "\n",
                " ",
            )
        )

        print(
            "Texto:",
            preview,
        )


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "TEST RAG END-TO-END"
    )

    print(
        "=" * 80
    )

    rag_service = RAGService()

    synthesis_service = (
        SynthesisService()
    )

    passed = 0

    for case in TEST_CASES:

        print(
            "\n"
            + "#" * 80
        )

        print(
            f"{case['id']} "
            f"[{case['type']}]"
        )

        print(
            "#" * 80
        )

        print(
            "\nPREGUNTA:"
        )

        print(
            case["question"]
        )

        # ====================================================
        # 1. Recuperación RAG real
        # ====================================================

        chunks = rag_service.search(
            query=case["question"],
            top_k=5,
        )

        print(
            "\nCHUNKS RECUPERADOS:"
        )

        print_chunks(
            chunks
        )

        # Todos los chunks devueltos por
        # RAGService deben respetar el umbral.
        for chunk in chunks:

            assert (
                float(
                    chunk["similarity"]
                )
                >= 0.55
            )

        # ====================================================
        # 2. Síntesis real
        # ====================================================

        step_results = {
            "step_1": {
                "step_id": "step_1",
                "tool": "rag_search",
                "domain": None,
                "query": case[
                    "question"
                ],
                "depends_on": [],
                "status": "success",
                "result": chunks,
                "error": None,
            }
        }

        result = (
            synthesis_service.synthesize(
                question=case[
                    "question"
                ],
                step_results=(
                    step_results
                ),
            )
        )

        # ====================================================
        # 3. Resultado
        # ====================================================

        print(
            "\nRESPUESTA:"
        )

        print(
            result.answer
        )

        print(
            "\nEVIDENCIA SUFICIENTE:"
        )

        print(
            result.evidence_sufficient
        )

        print(
            "\nFUENTES:"
        )

        if not result.sources:

            print(
                "Ninguna"
            )

        else:

            for source in (
                result.sources
            ):

                print(
                    f"- {source.source}: "
                    f"{source.title}"
                )

                section = (
                    source.metadata.get(
                        "section"
                    )
                )

                if section:
                    print(
                        f"  Sección: "
                        f"{section}"
                    )

        # ====================================================
        # 4. Validación
        # ====================================================

        expected = case[
            "expected_sufficient"
        ]

        actual = (
            result.evidence_sufficient
        )

        assert (
            actual == expected
        ), (
            f"{case['id']}: se esperaba "
            f"evidence_sufficient="
            f"{expected}, pero se obtuvo "
            f"{actual}."
        )

        if not expected:

            assert (
                result.sources == []
            ), (
                f"{case['id']}: una respuesta "
                "con evidencia insuficiente no "
                "debe exponer fuentes como si "
                "respaldaran la respuesta."
            )

        if expected:

            assert (
                len(result.sources)
                >= 1
            ), (
                f"{case['id']}: se esperaba "
                "al menos una fuente utilizada."
            )

        print(
            "\nVALIDACIÓN: OK"
        )

        passed += 1

    print(
        "\n"
        + "=" * 80
    )

    print(
        "RESUMEN"
    )

    print(
        "=" * 80
    )

    print(
        f"Casos ejecutados: "
        f"{len(TEST_CASES)}"
    )

    print(
        f"Casos correctos: "
        f"{passed}"
    )

    print(
        "\nCONFIGURACIÓN:"
    )

    print(
        "top_k = 5"
    )

    print(
        "min_similarity = 0.55"
    )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "El pipeline RAG real recupera, "
        "filtra y sintetiza evidencia "
        "respetando su suficiencia."
    )


if __name__ == "__main__":
    main()