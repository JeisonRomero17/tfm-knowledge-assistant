from backend.app.repositories.vector_repository import (
    get_connection,
    search_by_metadata,
)


TEST_CASES = [
    {
        "id": "META-01",
        "filters": {
            "sheet_name": "Hoja2",
        },
        "expected_filename": "prueba_excel.xlsx",
        "expected_content": "877",
    },
    {
        "id": "META-02",
        "filters": {
            "attachment_filename": "prueba documento.pdf",
            "page_number": 1,
        },
        "expected_filename": "prueba documento.pdf",
        "expected_content": "API gateway",
    },
    {
        "id": "META-03",
        "filters": {
            "attachment_filename": "prueba_presentacion.pptx",
            "slide_number": 2,
        },
        "expected_filename": "prueba_presentacion.pptx",
        "expected_content": "CloudFront",
    },
]


def main():

    print("=" * 80)
    print("TEST - RECUPERACIÓN POR METADATA")
    print("=" * 80)

    connection = get_connection()

    passed = 0

    try:

        for case in TEST_CASES:

            print()
            print("=" * 80)
            print(case["id"])
            print("=" * 80)

            results = search_by_metadata(
                connection,
                **case["filters"],
            )

            print(
                "Resultados:",
                len(results),
            )

            for index, result in enumerate(
                results,
                start=1,
            ):

                metadata = (
                    result.get(
                        "content_metadata"
                    )
                    or {}
                )

                print()
                print("-" * 80)
                print(
                    f"Resultado {index}"
                )
                print(
                    "Tipo:",
                    result.get(
                        "content_type"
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
                    "Slide:",
                    metadata.get(
                        "slide_number"
                    ),
                )
                print(
                    "Similarity:",
                    result.get(
                        "similarity"
                    ),
                )

                text = (
                    result.get("text")
                    or ""
                )

                print(
                    "Texto:",
                    text[:400],
                )

            expected_found = any(
                (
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
                and case[
                    "expected_content"
                ].lower()
                in (
                    result.get("text")
                    or ""
                ).lower()
                for result in results
            )

            print()
            print(
                "Evidencia esperada:",
                expected_found,
            )

            if expected_found:
                passed += 1

    finally:

        connection.close()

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