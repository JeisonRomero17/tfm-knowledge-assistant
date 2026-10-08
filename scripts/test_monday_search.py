from pprint import pprint

from backend.app.services.monday_service import (
    MondayService,
)


def main():

    service = MondayService()

    tests = [
        {
            "name": "Boreal - todas las tareas en curso",
            "query": None,
            "project": "boreal",
            "status": "En curso",
            "top_k": 5,
        },
        {
            "name": "Boreal - integración WMS en curso",
            "query": "integración WMS",
            "project": "boreal",
            "status": "En curso",
            "top_k": 5,
        },
        {
            "name": "Boreal - prioridad Alta",
            "query": None,
            "project": "boreal",
            "priority": "Alta",
            "top_k": 5,
        },
        {
            "name": "Orion - tareas en curso",
            "query": None,
            "project": "orion",
            "status": "En curso",
            "top_k": 5,
        },

        # ====================================================
        # Prueba de consulta enumerativa
        # ====================================================
        {
            "name": (
                "Boreal - consulta estructurada "
                "no debe truncarse por top_k"
            ),
            "query": None,
            "project": "boreal",
            "status": "En curso",

            # Aunque top_k sea 1, esperamos las 3 tareas
            # porque no existe una búsqueda textual que
            # requiera ranking.
            "top_k": 1,
        },
    ]

    for index, test in enumerate(
        tests,
        start=1,
    ):

        print(
            "\n"
            + "=" * 80
        )

        print(
            f"CASO {index}: "
            f"{test['name']}"
        )

        result = service.search(
            query=test.get("query"),
            project=test.get("project"),
            status=test.get("status"),
            priority=test.get("priority"),
            group=test.get("group"),
            top_k=test.get(
                "top_k",
                5,
            ),
        )

        print("\nFILTROS:")
        pprint(
            result["filters"]
        )

        print("\nQUERY:")
        pprint(
            result["query"]
        )

        print("\nTOP_K:")
        pprint(
            test.get(
                "top_k",
                5,
            )
        )

        print("\nTOTAL RESULTADOS:")
        print(
            len(
                result["items"]
            )
        )

        print("\nRESULTADOS:")

        if not result["items"]:
            print(
                "Ninguno"
            )

        for item in result["items"]:

            pprint({
                "task": item["task"],
                "status": item["status"],
                "priority": item["priority"],
                "group": item["group"],
                "score": item["score"],
            })


if __name__ == "__main__":
    main()