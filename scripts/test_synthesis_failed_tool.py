import json

from backend.app.services.synthesis_service import SynthesisService


def main():
    service = SynthesisService()

    step_results = {
        "step_1": {
            "step_id": "step_1",
            "tool": "monday_search",
            "domain": "atlas",
            "query": "Tareas del proyecto Atlas",
            "status": "failed",
            "result": None,
            "error": {
                "type": "external_service_error",
                "message": "Error simulado de Monday",
            },
        }
    }

    evidence, evidence_index = service._build_evidence(
        step_results
    )

    print("=== EVIDENCIA GENERADA ===")
    print(evidence)

    print("\n=== ÍNDICE DE EVIDENCIAS ===")
    print(json.dumps(evidence_index, indent=2))

    parsed = json.loads(evidence)

    assert len(parsed) == 1
    assert parsed[0]["execution_status"] == "failed"
    assert parsed[0]["tool"] == "monday_search"
    assert "empty_result" not in parsed[0]
    assert evidence_index == {}

    print("\nPASS: fallo distinguido de resultado vacío.")

    print("\n=== RESPUESTA DEL MODELO ===")

    response = service.synthesize(
        question="¿Qué tareas tiene pendientes el proyecto Atlas?",
        step_results=step_results,
    )

    print("Respuesta:", response.answer)
    print("Fuentes:", len(response.sources))
    print("Evidencia suficiente:", response.evidence_sufficient)

    assert response.evidence_sufficient is False
    assert len(response.sources) == 0

    print("\nPASS: el modelo no confundió el fallo con ausencia de tareas.")

    print("\n=== PRUEBA DE FALLO PARCIAL ===")

    partial_results = {
        "step_1": {
            "tool": "monday_search",
            "status": "failed",
            "result": None,
            "error": {
                "type": "external_service_error",
            },
        },
        "step_2": {
            "tool": "sql_query",
            "status": "success",
            "result": {
                "validated_tables": ["invoices"],
                "rows": [
                    {
                        "invoice_id": 101,
                        "project": "Atlas",
                        "amount": 1500,
                    }
                ],
            },
            "error": None,
        },
    }

    response = service.synthesize(
        question=(
            "¿Qué tareas pendientes tiene Atlas "
            "y qué facturas están registradas?"
        ),
        step_results=partial_results,
    )

    print("Respuesta:", response.answer)
    print("Fuentes:", [s.title for s in response.sources])
    print("Evidencia suficiente:", response.evidence_sufficient)

    assert response.evidence_sufficient is False
    assert any(
        s.source == "postgresql"
        for s in response.sources
    )

    print("\nPASS: fallo parcial gestionado correctamente.")

    print("\n=== PRUEBA DE SELECCIÓN DE EVIDENCIAS ===")

    selection_results = {
        "step_1": {
            "tool": "monday_search",
            "status": "success",
            "result": {
                "items": [
                    {
                        "board_name": "Proyecto Atlas",
                        "task": "Implementar autenticación",
                        "status": "En curso",
                        "item_id": "101",
                    },
                    {
                        "board_name": "Proyecto Atlas",
                        "task": "Configurar respaldos",
                        "status": "Listo",
                        "item_id": "102",
                    },
                    {
                        "board_name": "Proyecto Boreal",
                        "task": "Diseñar interfaz",
                        "status": "Pendiente",
                        "item_id": "103",
                    },
                ]
            },
            "error": None,
        }
    }

    response = service.synthesize(
        question=(
            "¿Cuál es el estado de la tarea "
            "'Implementar autenticación' del proyecto Atlas?"
        ),
        step_results=selection_results,
    )

    print("Respuesta:", response.answer)
    print("Fuentes:", [s.title for s in response.sources])
    print("Evidencia suficiente:", response.evidence_sufficient)

    assert response.evidence_sufficient is True

    assert len(response.sources) == 1

    assert response.sources[0].title == (
        "Proyecto Atlas - Implementar autenticación"
    )

    print("\nPASS: el modelo seleccionó únicamente la evidencia relevante.")

if __name__ == "__main__":
    main()