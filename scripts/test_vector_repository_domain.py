from backend.app.repositories.vector_repository import (
    get_connection,
    upsert_chunk,
)


TEST_CHUNK_ID = "test_domain_persistence"


def main():

    print("=" * 80)
    print("TEST - PERSISTENCIA DE DOMAIN EN KNOWLEDGE_CHUNKS")
    print("=" * 80)

    # El vector debe tener la misma dimensión que BGE-M3.
    fake_embedding = [0.0] * 1024

    chunk = {
        "chunk_id": TEST_CHUNK_ID,
        "source": "confluence",
        "domain": "atlas",

        "space_id": "test-space",
        "space_key": "TEST",

        "page_id": "test-page-domain",
        "page_title": "Página de prueba domain",

        "parent_id": None,
        "parent_title": None,

        "path": "Página de prueba domain",

        "section": None,
        "heading_level": None,
        "chunk_index": 0,

        "version": 1,
        "updated_at": None,

        "web_url": None,

        "content_type": "page_text",
        "content_metadata": {},

        "text": (
            "Chunk temporal utilizado para validar "
            "la persistencia del dominio."
        ),
    }

    connection = get_connection()

    try:

        # ========================================================
        # 1. Insertar
        # ========================================================

        upsert_chunk(
            connection=connection,
            chunk=chunk,
            embedding=fake_embedding,
        )

        connection.commit()

        # ========================================================
        # 2. Consultar
        # ========================================================

        result = connection.execute(
            """
            SELECT
                chunk_id,
                source,
                domain,
                page_id,
                content_type,
                text
            FROM public.knowledge_chunks
            WHERE chunk_id = %(chunk_id)s;
            """,
            {
                "chunk_id": TEST_CHUNK_ID,
            },
        )

        row = result.fetchone()

        assert row is not None

        columns = [
            description.name
            for description in result.description
        ]

        data = dict(
            zip(
                columns,
                row,
            )
        )

        print()
        print("REGISTRO INSERTADO:")
        print()

        for key, value in data.items():
            print(
                f"{key}: {value}"
            )

        print()
        print("=" * 80)
        print("VALIDACIÓN")
        print("=" * 80)

        print(
            "Domain:",
            data["domain"],
        )

        print(
            "Domain correcto:",
            data["domain"] == "atlas",
        )

        assert (
            data["domain"]
            == "atlas"
        )

        # ========================================================
        # 3. Eliminar registro de prueba
        # ========================================================

        connection.execute(
            """
            DELETE FROM public.knowledge_chunks
            WHERE chunk_id = %(chunk_id)s;
            """,
            {
                "chunk_id": TEST_CHUNK_ID,
            },
        )

        connection.commit()

        # ========================================================
        # 4. Confirmar eliminación
        # ========================================================

        result = connection.execute(
            """
            SELECT COUNT(*)
            FROM public.knowledge_chunks
            WHERE chunk_id = %(chunk_id)s;
            """,
            {
                "chunk_id": TEST_CHUNK_ID,
            },
        )

        remaining = result.fetchone()[0]

        print(
            "Registro temporal eliminado:",
            remaining == 0,
        )

        assert remaining == 0

        print()
        print("RESULTADO: OK")

    except Exception:

        connection.rollback()

        # Intentamos limpiar el registro incluso si
        # alguna validación falla.
        try:

            connection.execute(
                """
                DELETE FROM public.knowledge_chunks
                WHERE chunk_id = %(chunk_id)s;
                """,
                {
                    "chunk_id": TEST_CHUNK_ID,
                },
            )

            connection.commit()

        except Exception:

            connection.rollback()

        raise

    finally:

        connection.close()


if __name__ == "__main__":
    main()