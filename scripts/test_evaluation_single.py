
import time

from backend.app.services.orchestrator_service import OrchestratorService


# Primera pregunta de nuestra batería de evaluación.
QUESTION = (
    "Consulta PostgreSQL y Monday para el proyecto Cobalto. "
    "Indica cuántos casos de soporte críticos no cerrados hay registrados "
    "en PostgreSQL y cuántos elementos críticos no cerrados se encuentran "
    "en Monday. Presenta los resultados por separado, sin sumarlos."
)

def main():
    print("=" * 70)
    print("PRUEBA FUNCIONAL 01 - POSTGRESQL")
    print("=" * 70)
    print(f"Pregunta: {QUESTION}")

    # Inicializamos el orquestador existente.
    orchestrator = OrchestratorService()

    # Medimos el tiempo total de ejecución.
    start_time = time.perf_counter()

    result = orchestrator.ask(QUESTION)

    elapsed = time.perf_counter() - start_time

    # Mostramos el estado general de la consulta.
    print("\nESTADO GENERAL:")
    print(result.get("status"))

    # Revisamos qué herramientas seleccionó el planner.
    print("\nPLAN GENERADO:")
    for step in result.get("plan", {}).get("steps", []):
        print(f"  Herramienta: {step.get('tool')}")
        print(f"  Dominio: {step.get('domain')}")
        print(f"  Consulta: {step.get('query')}")
        print(f"  Dependencias: {step.get('depends_on')}")

    # Revisamos si las herramientas se ejecutaron correctamente.
    print("\nEJECUCIÓN DE HERRAMIENTAS:")
    for step_id, data in result.get("steps", {}).items():
        print(f"  Paso: {step_id}")
        print(f"  Herramienta: {data.get('tool')}")
        print(f"  Estado: {data.get('status')}")
        print(f"  Resultado: {data.get('result')}")
        print(f"  Error: {data.get('error')}")

    # Mostramos la respuesta generada.
    print("\nRESPUESTA FINAL:")
    print(result.get("answer"))

    print("\nEVIDENCIA SUFICIENTE:")
    print(result.get("evidence_sufficient"))

    print("\nFUENTES:")
    for source in result.get("sources", []):
        print(source)

    print(f"\nTIEMPO TOTAL: {elapsed:.2f} segundos")
    print("=" * 70)


if __name__ == "__main__":
    main()
