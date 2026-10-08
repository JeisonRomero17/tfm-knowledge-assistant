from pprint import pprint

from backend.app.services.synthesis_service import (
    SynthesisService,
)


def print_result(result):
    print("\nRESPUESTA:")
    print(result.answer)

    print("\nFUENTES:")

    for source in result.sources:
        pprint(
            source.model_dump()
        )


def main():

    service = SynthesisService()

    # ========================================================
    # CASO 1 - Solo RAG
    # ========================================================

    print("\n" + "=" * 80)
    print("CASO 1 - SOLO RAG")
    print("=" * 80)

    question = (
        "¿Cuántos intentos automáticos puede realizar "
        "Atlas para una factura rechazada?"
    )

    step_results = [
        {
            "step_id": "step_1",
            "tool": "rag_search",
            "domain": "atlas",
            "result": [
                {
                    "page_title": (
                        "Atlas - Gestión de facturas rechazadas"
                    ),
                    "section": "Corrección y reintentos",
                    "similarity": 0.7522,
                    "chunk_id": "confluence_98494_0001",
                    "web_url": (
                        "https://example.atlassian.net/"
                        "atlas-facturas-rechazadas"
                    ),
                    "text": (
                        "El sistema permite un máximo de "
                        "3 intentos automáticos para el "
                        "procesamiento asociado a rechazos "
                        "funcionales. Cuando se supera este "
                        "límite, la factura debe pasar a "
                        "revisión manual."
                    ),
                }
            ],
        }
    ]

    result = service.synthesize(
        question=question,
        step_results=step_results,
    )

    print_result(result)

    # ========================================================
    # CASO 2 - Solo SQL
    # ========================================================

    print("\n" + "=" * 80)
    print("CASO 2 - SOLO SQL")
    print("=" * 80)

    question = (
        "¿Cuántas facturas rechazadas existen en Atlas?"
    )

    step_results = [
        {
            "step_id": "step_1",
            "tool": "sql_query",
            "domain": "atlas",
            "result": {
                "sql": (
                    "SELECT COUNT(*) AS rejected_invoices "
                    "FROM public.invoices "
                    "WHERE status = 'REJECTED';"
                ),
                "validated_tables": [
                    "public.invoices"
                ],
                "columns": [
                    "rejected_invoices"
                ],
                "rows": [
                    {
                        "rejected_invoices": 12
                    }
                ],
                "truncated": False,
            },
        }
    ]

    result = service.synthesize(
        question=question,
        step_results=step_results,
    )

    print_result(result)

    # ========================================================
    # CASO 3 - RAG + SQL + Monday
    # ========================================================

    print("\n" + "=" * 80)
    print("CASO 3 - RAG + SQL + MONDAY")
    print("=" * 80)

    question = (
        "En Atlas, ¿cuál es el máximo de intentos "
        "funcionales permitido, qué facturas superan ese "
        "máximo y qué tarea relacionada con facturas "
        "rechazadas está en curso?"
    )

    step_results = [
        {
            "step_id": "step_1",
            "tool": "rag_search",
            "domain": "atlas",
            "result": [
                {
                    "page_title": (
                        "Atlas - Gestión de facturas rechazadas"
                    ),
                    "section": "Corrección y reintentos",
                    "similarity": 0.7522,
                    "chunk_id": "confluence_98494_0001",
                    "web_url": (
                        "https://example.atlassian.net/"
                        "atlas-facturas-rechazadas"
                    ),
                    "text": (
                        "El sistema permite un máximo de "
                        "3 intentos automáticos para el "
                        "procesamiento asociado a rechazos "
                        "funcionales."
                    ),
                }
            ],
        },
        {
            "step_id": "step_2",
            "tool": "sql_query",
            "domain": "atlas",
            "result": {
                "sql": (
                    "SELECT i.invoice_id, i.invoice_number, "
                    "COUNT(pa.attempt_id) AS functional_attempts "
                    "FROM public.invoices i "
                    "JOIN public.processing_attempts pa "
                    "ON pa.invoice_id = i.invoice_id "
                    "WHERE pa.attempt_type = 'FUNCTIONAL' "
                    "GROUP BY i.invoice_id, i.invoice_number "
                    "HAVING COUNT(pa.attempt_id) > 3;"
                ),
                "validated_tables": [
                    "public.invoices",
                    "public.processing_attempts",
                ],
                "rows": [
                    {
                        "invoice_id": 3,
                        "invoice_number": "INV-1003",
                        "functional_attempts": 4,
                    },
                    {
                        "invoice_id": 7,
                        "invoice_number": "INV-1007",
                        "functional_attempts": 4,
                    },
                    {
                        "invoice_id": 11,
                        "invoice_number": "INV-1011",
                        "functional_attempts": 4,
                    },
                ],
                "truncated": False,
            },
        },
        {
            "step_id": "step_3",
            "tool": "monday_search",
            "domain": "atlas",
            "result": {
                "source": "monday",
                "query": (
                    "facturas rechazadas en curso"
                ),
                "items": [
                    {
                        "source": "monday",
                        "board_id": "18431942053",
                        "board_name": "Proyecto Atlas",
                        "item_id": "13089173688",
                        "task": (
                            "Gestión de facturas rechazadas"
                        ),
                        "group": "Pendientes",
                        "status": "En curso",
                        "due_date": "2026-09-24",
                        "priority": "Media",
                        "description": (
                            "Implementar y validar el tratamiento "
                            "de facturas rechazadas."
                        ),
                    }
                ],
            },
        },
    ]

    result = service.synthesize(
        question=question,
        step_results=step_results,
    )

    print_result(result)


if __name__ == "__main__":
    main()