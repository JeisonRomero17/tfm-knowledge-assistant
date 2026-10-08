from backend.app.services.rag import (
    RAGService,
)


TEST_CASES = [
    {
        "id": "RAG-01",
        "type": "answerable",
        "question": (
            "¿Cuál es el tiempo máximo de atención "
            "para una solicitud crítica de Cobalto?"
        ),
    },
    {
        "id": "RAG-02",
        "type": "answerable",
        "question": (
            "¿Qué ocurre con una factura rechazada "
            "en el proyecto Atlas?"
        ),
    },
    {
        "id": "RAG-03",
        "type": "answerable",
        "question": (
            "¿Cómo se manejan los errores de "
            "sincronización en Boreal?"
        ),
    },
    {
        "id": "RAG-04",
        "type": "not_answerable",
        "question": (
            "¿Cuál es el presupuesto anual aprobado "
            "del proyecto Atlas?"
        ),
    },
    {
        "id": "RAG-05",
        "type": "not_answerable",
        "question": (
            "¿Quién es el gerente responsable "
            "del proyecto Cobalto?"
        ),
    },
    {
        "id": "RAG-06",
        "type": "unrelated",
        "question": (
            "¿Cuál es la política de vacaciones "
            "de los empleados de NovaCorp?"
        ),
    },
]


def main():

    print(
        "\n"
        + "=" * 80
    )

    print(
        "ANÁLISIS DE SIMILITUD RAG"
    )

    print(
        "=" * 80
    )

    rag_service = RAGService()

    summary = []

    for case in TEST_CASES:

        print(
            "\n"
            + "-" * 80
        )

        print(
            f"{case['id']} "
            f"[{case['type']}]"
        )

        print(
            case["question"]
        )

        results = rag_service.search(
            query=case["question"],
            top_k=5,
        )

        similarities = []

        for index, result in enumerate(
            results,
            start=1,
        ):

            similarity = float(
                result["similarity"]
            )

            similarities.append(
                similarity
            )

            print(
                f"\n[{index}] "
                f"similarity={similarity:.4f}"
            )

            print(
                f"Página: "
                f"{result['page_title']}"
            )

            print(
                f"Sección: "
                f"{result['section']}"
            )

            text = (
                result.get("text")
                or ""
            )

            preview = (
                text[:300]
                .replace(
                    "\n",
                    " ",
                )
            )

            print(
                f"Texto: {preview}"
            )

        if similarities:

            summary.append(
                {
                    "id": case["id"],
                    "type": case["type"],
                    "max":
                        max(similarities),
                    "min":
                        min(similarities),
                    "avg":
                        sum(similarities)
                        / len(similarities),
                }
            )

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

    for item in summary:

        print(
            f"{item['id']} "
            f"[{item['type']}] "
            f"max={item['max']:.4f} "
            f"avg={item['avg']:.4f} "
            f"min={item['min']:.4f}"
        )

    print(
        "\nRESULTADO: OK"
    )

    print(
        "Se obtuvieron las similitudes reales "
        "del corpus para analizar el umbral."
    )


if __name__ == "__main__":
    main()