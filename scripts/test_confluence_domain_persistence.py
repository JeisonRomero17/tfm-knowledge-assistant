from backend.app.repositories.vector_repository import (
    get_connection,
)


PROJECT_ROOTS = {
    "atlas": "491521",
    "boreal": "491531",
    "cobalto": "393218",
}


def main():

    print("=" * 80)
    print("TEST - DOMAIN PERSISTIDO EN CORPUS CONFLUENCE")
    print("=" * 80)

    connection = get_connection()

    try:

        # ========================================================
        # 1. Distribución general
        # ========================================================

        result = connection.execute(
            """
            SELECT
                domain,
                COUNT(*) AS chunk_count,
                COUNT(DISTINCT page_id) AS page_count
            FROM public.knowledge_chunks
            WHERE source = 'confluence'
            GROUP BY domain
            ORDER BY domain NULLS LAST;
            """
        )

        rows = result.fetchall()

        print()
        print("DISTRIBUCIÓN:")
        print()

        for (
            domain,
            chunk_count,
            page_count,
        ) in rows:

            print(
                f"domain={domain!r} | "
                f"chunks={chunk_count} | "
                f"pages={page_count}"
            )

        domains = {
            row[0]
            for row in rows
        }

        assert "atlas" in domains
        assert "boreal" in domains
        assert "cobalto" in domains
        assert None in domains

        # ========================================================
        # 2. Validar páginas conocidas
        # ========================================================

        print()
        print("=" * 80)
        print("PÁGINAS REPRESENTATIVAS")
        print("=" * 80)

        expected_pages = {
            "Atlas - Arquitectura": "atlas",
            "Boreal - Arquitectura": "boreal",
            "Cobalto - Arquitectura": "cobalto",
            "Estándares de desarrollo": None,
            "TFM - Prueba de contenido enriquecido": None,
        }

        for (
            page_title,
            expected_domain,
        ) in expected_pages.items():

            result = connection.execute(
                """
                SELECT DISTINCT domain
                FROM public.knowledge_chunks
                WHERE source = 'confluence'
                  AND page_title = %(page_title)s;
                """,
                {
                    "page_title": page_title,
                },
            )

            page_domains = {
                row[0]
                for row in result.fetchall()
            }

            print()
            print(
                page_title,
                "->",
                page_domains,
            )

            assert page_domains == {
                expected_domain
            }

        # ========================================================
        # 3. Una página no puede mezclar dominios
        # ========================================================

        print()
        print("=" * 80)
        print("CONSISTENCIA POR PÁGINA")
        print("=" * 80)

        result = connection.execute(
            """
            SELECT
                page_id,
                MAX(page_title) AS page_title,
                COUNT(DISTINCT domain) AS domain_count
            FROM public.knowledge_chunks
            WHERE source = 'confluence'
            GROUP BY page_id
            HAVING COUNT(DISTINCT domain) > 1;
            """
        )

        mixed_pages = result.fetchall()

        print(
            "Páginas con múltiples dominios:",
            len(mixed_pages),
        )

        assert len(mixed_pages) == 0

        # ========================================================
        # 4. Ningún dominio desconocido
        # ========================================================

        print()
        print("=" * 80)
        print("DOMINIOS DESCONOCIDOS")
        print("=" * 80)

        result = connection.execute(
            """
            SELECT DISTINCT domain
            FROM public.knowledge_chunks
            WHERE source = 'confluence'
              AND domain IS NOT NULL
              AND domain NOT IN (
                  'atlas',
                  'boreal',
                  'cobalto'
              );
            """
        )

        unknown_domains = result.fetchall()

        print(
            "Dominios desconocidos:",
            unknown_domains,
        )

        assert len(unknown_domains) == 0

        # ========================================================
        # 5. Contenido enriquecido global
        # ========================================================

        print()
        print("=" * 80)
        print("CONTENIDO ENRIQUECIDO GLOBAL")
        print("=" * 80)

        result = connection.execute(
            """
            SELECT
                content_type,
                domain,
                COUNT(*) AS chunk_count
            FROM public.knowledge_chunks
            WHERE source = 'confluence'
              AND page_title =
                  'TFM - Prueba de contenido enriquecido'
            GROUP BY
                content_type,
                domain
            ORDER BY content_type;
            """
        )

        enriched_rows = result.fetchall()

        for row in enriched_rows:
            print(row)

        assert enriched_rows

        assert all(
            domain is None
            for (
                content_type,
                domain,
                chunk_count,
            ) in enriched_rows
        )

        print()
        print("=" * 80)
        print("RESULTADO: OK")
        print("=" * 80)

    finally:

        connection.close()


if __name__ == "__main__":
    main()