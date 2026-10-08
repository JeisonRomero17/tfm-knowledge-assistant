from backend.app.services.synthesis_service import (
    SynthesisService,
)


def main():

    print("=" * 80)
    print("TEST - TRAZABILIDAD DE FUENTES ENRIQUECIDAS")
    print("=" * 80)

    service = SynthesisService()

    items = [
        {
            "chunk_id": "test_excel_chunk",
            "page_title": (
                "TFM - Prueba de contenido enriquecido"
            ),
            "web_url": (
                "https://example.test/confluence/page"
            ),
            "section": None,
            "content_type": "attachment_text",
            "retrieval_method": "metadata",
            "content_metadata": {
                "attachment_id": "att6946817",
                "attachment_filename": (
                    "prueba_excel.xlsx"
                ),
                "attachment_media_type": (
                    "application/vnd.openxmlformats-"
                    "officedocument.spreadsheetml.sheet"
                ),
                "sheet_name": "Hoja2",
            },
            "text": (
                "Monto | 77\n"
                "Monto 1 | 877"
            ),
        },
        {
            "chunk_id": "test_ppt_chunk",
            "page_title": (
                "TFM - Prueba de contenido enriquecido"
            ),
            "web_url": (
                "https://example.test/confluence/page"
            ),
            "section": None,
            "content_type": "visual_description",
            "retrieval_method": "semantic",
            "content_metadata": {
                "attachment_id": "att6979585",
                "attachment_filename": (
                    "prueba_presentacion.pptx"
                ),
                "attachment_media_type": (
                    "application/vnd.openxmlformats-"
                    "officedocument.presentationml.presentation"
                ),
                "slide_number": 2,
                "shape_index": 3,
                "analysis_model": "gpt-5.4-mini",
            },
            "text": (
                "Arquitectura AWS con S3, "
                "CloudFront y CodeBuild."
            ),
        },
    ]

    sources = service._extract_rag_sources(
        items
    )

    print()
    print("FUENTES GENERADAS:", len(sources))

    for index, source in enumerate(
        sources,
        start=1,
    ):
        print()
        print("-" * 80)
        print(f"Fuente {index}")
        print(
            source.model_dump()
        )

    assert len(sources) == 2

    excel = sources[0]
    ppt = sources[1]

    assert (
        excel.metadata[
            "attachment_filename"
        ]
        == "prueba_excel.xlsx"
    )

    assert (
        excel.metadata[
            "sheet_name"
        ]
        == "Hoja2"
    )

    assert (
        excel.metadata[
            "content_type"
        ]
        == "attachment_text"
    )

    assert (
        excel.metadata[
            "retrieval_method"
        ]
        == "metadata"
    )

    assert (
        ppt.metadata[
            "attachment_filename"
        ]
        == "prueba_presentacion.pptx"
    )

    assert (
        ppt.metadata[
            "slide_number"
        ]
        == 2
    )

    assert (
        ppt.metadata[
            "shape_index"
        ]
        == 3
    )

    assert (
        ppt.metadata[
            "content_type"
        ]
        == "visual_description"
    )

    print()
    print("=" * 80)
    print("RESULTADO: OK")
    print(
        "La trazabilidad enriquecida se conserva "
        "en SynthesisSource."
    )
    print("=" * 80)


if __name__ == "__main__":
    main()