from backend.app.services.rag import (
    RAGService,
)


def main():
    question = (
        "¿Cuál es el tiempo máximo de atención "
        "para una solicitud crítica de Cobalto?"
    )

    print(
        f"Pregunta: {question}"
    )

    rag_service = RAGService()

    results = rag_service.search(
        question
    )

    print("\n-----------------------------")
    print("RESULTADOS DEL RAG")
    print("-----------------------------")

    for index, result in enumerate(
        results,
        start=1,
    ):
        print(
            f"\n[{index}] "
            f"{result['page_title']}"
        )

        print(
            f"Sección: "
            f"{result['section']}"
        )

        print(
            f"Similitud: "
            f"{result['similarity']:.4f}"
        )

        print(
            f"Chunk: "
            f"{result['chunk_id']}"
        )

        print(
            f"URL: "
            f"{result['web_url']}"
        )

        print(
            f"Texto:\n"
            f"{result['text']}"
        )


if __name__ == "__main__":
    main()