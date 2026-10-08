from backend.app.services.sql_service import (
    SQLService,
)


def main():

    service = SQLService()

    question = (
        "¿Qué facturas tienen más intentos funcionales "
        "que el máximo permitido?"
    )

    dependency_context = """
La documentación de Atlas establece que el máximo permitido
es de 3 intentos funcionales.
"""

    result = service.ask(
        question=question,
        domain="atlas",
        dependency_context=dependency_context,
    )

    print("\n" + "=" * 80)

    print("PREGUNTA:")
    print(question)

    print("\nCONTEXTO RECIBIDO DEL PASO ANTERIOR:")
    print(dependency_context)

    print("\nSQL GENERADO:")
    print(result["generated_sql"])

    print("\nTABLAS DECLARADAS:")
    print(result["declared_tables"])

    print("\nTABLAS VALIDADAS:")
    print(result["validated_tables"])

    print("\nRESULTADOS:")

    for row in result["rows"]:
        print(row)


if __name__ == "__main__":
    main()