from backend.app.repositories.vector_repository import (
    get_connection,
    search_by_metadata,
)


def main():

    connection = get_connection()

    try:

        results = search_by_metadata(
            connection=connection,
            attachment_filename="prueba_presentacion.pptx",
        )

        print("=" * 80)
        print("PPT ENRICHED CHUNKS")
        print("=" * 80)

        print()
        print("TOTAL:", len(results))

        for result in results:

            print()
            print("-" * 80)

            print(
                "CHUNK ID:",
                result.get("chunk_id"),
            )

            print(
                "CONTENT TYPE:",
                result.get("content_type"),
            )

            print(
                "DOMAIN:",
                result.get("domain"),
            )

            print(
                "METADATA:",
                result.get("content_metadata"),
            )

            print()
            print("TEXT:")
            print(
                result.get("text")
            )

    finally:

        connection.close()


if __name__ == "__main__":
    main()