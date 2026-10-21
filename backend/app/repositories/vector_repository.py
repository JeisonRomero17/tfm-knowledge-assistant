import os

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector

from psycopg.types.json import Jsonb

load_dotenv()


POSTGRES_HOST = os.getenv(
    "POSTGRES_HOST",
    "localhost",
)

POSTGRES_PORT = os.getenv(
    "POSTGRES_PORT",
    "5433",
)

POSTGRES_DB = os.getenv(
    "POSTGRES_DB",
    "tfm_prototype",
)

POSTGRES_USER = os.getenv(
    "POSTGRES_USER",
    "tfm_user",
)

POSTGRES_PASSWORD = os.getenv(
    "POSTGRES_PASSWORD",
)


def get_connection():
    connection = psycopg.connect(
        host=POSTGRES_HOST,
        port=POSTGRES_PORT,
        dbname=POSTGRES_DB,
        user=POSTGRES_USER,
        password=POSTGRES_PASSWORD,
    )

    register_vector(connection)

    return connection


def upsert_chunk(
    connection,
    chunk,
    embedding,
):
    """
    Inserta un chunk o actualiza su información
    cuando ya existe.
    """

    sql = """
        INSERT INTO knowledge_chunks (
            chunk_id,
            source,
            domain,
            space_id,
            space_key,
            page_id,
            page_title,
            parent_id,
            parent_title,
            path,
            section,
            heading_level,
            chunk_index,
            version,
            updated_at,
            web_url,
            content_type,
            content_metadata,
            text,
            embedding
        )
        VALUES (
            %(chunk_id)s,
            %(source)s,
            %(domain)s,
            %(space_id)s,
            %(space_key)s,
            %(page_id)s,
            %(page_title)s,
            %(parent_id)s,
            %(parent_title)s,
            %(path)s,
            %(section)s,
            %(heading_level)s,
            %(chunk_index)s,
            %(version)s,
            %(updated_at)s,
            %(web_url)s,
            %(content_type)s,
            %(content_metadata)s,
            %(text)s,
            %(embedding)s
        )
        ON CONFLICT (chunk_id)
        DO UPDATE SET
            source = EXCLUDED.source,
            domain = EXCLUDED.domain,
            space_id = EXCLUDED.space_id,
            space_key = EXCLUDED.space_key,
            page_id = EXCLUDED.page_id,
            page_title = EXCLUDED.page_title,
            parent_id = EXCLUDED.parent_id,
            parent_title = EXCLUDED.parent_title,
            path = EXCLUDED.path,
            section = EXCLUDED.section,
            heading_level = EXCLUDED.heading_level,
            chunk_index = EXCLUDED.chunk_index,
            version = EXCLUDED.version,
            updated_at = EXCLUDED.updated_at,
            web_url = EXCLUDED.web_url,
            content_type = EXCLUDED.content_type,
            content_metadata = EXCLUDED.content_metadata,
            text = EXCLUDED.text,
            embedding = EXCLUDED.embedding;
    """

    data = {
        **chunk,
        "content_type": chunk.get(
            "content_type",
            "page_text",
        ),
        "content_metadata": Jsonb(
            chunk.get(
                "content_metadata",
                {},
            )
        ),
        "embedding": embedding,
    }

    connection.execute(
        sql,
        data,
    )

def search_similar(
    connection,
    query_embedding,
    top_k=5,
    domain: str | None = None,
):
    """
    Recupera los chunks más similares a una consulta
    utilizando distancia coseno sobre pgvector.
    """
    if domain is not None:

        domain_filter = """
            WHERE (
                domain = %(domain)s
                OR domain IS NULL
            )
        """

    else:

        domain_filter = ""

    sql = f"""
        SELECT
            chunk_id,
            source,
            domain,
            space_id,
            space_key,
            page_id,
            page_title,
            parent_id,
            parent_title,
            path,
            section,
            heading_level,
            chunk_index,
            version,
            updated_at,
            web_url,
            content_type,
            content_metadata,
            text,
            1 - (embedding <=> %(query_embedding)s)
                AS similarity
        FROM knowledge_chunks
        {domain_filter}
        ORDER BY embedding <=> %(query_embedding)s
        LIMIT %(top_k)s;
    """
    params = {
        "query_embedding": query_embedding,
        "top_k": top_k,
    }

    if domain is not None:
        params["domain"] = domain

    result = connection.execute(
        sql,
        params,
    )

    columns = [
        description.name
        for description in result.description
    ]

    return [
        dict(zip(columns, row))
        for row in result.fetchall()
    ]

def search_by_metadata(
    connection,
    *,
    attachment_filename: str | None = None,
    sheet_name: str | None = None,
    page_number: int | None = None,
    slide_number: int | None = None,
    domain: str | None = None,
    limit: int = 20,
):
    """
    Recupera chunks de attachments mediante coincidencias
    explícitas sobre metadata estructurada.

    Esta búsqueda complementa la recuperación semántica.
    No utiliza similitud vectorial ni aplica el umbral
    semántico del RAG.
    """

    filters = [
        "source = 'confluence'",
        "content_type IN "
        "('attachment_text', 'visual_description')",
    ]

    if domain is not None:
        filters.append(
            "(domain = %(domain)s OR domain IS NULL)"
        )

    params = {
        "limit": limit,
    }

    if domain is not None:
        params["domain"] = domain
    
    if attachment_filename:
        filters.append(
            "LOWER(content_metadata->>'attachment_filename') "
            "= LOWER(%(attachment_filename)s)"
        )

        params["attachment_filename"] = (
            attachment_filename
        )

    if sheet_name:
        filters.append(
            "LOWER(content_metadata->>'sheet_name') "
            "= LOWER(%(sheet_name)s)"
        )

        params["sheet_name"] = sheet_name

    if page_number is not None:
        filters.append(
            "content_metadata->>'page_number' "
            "= %(page_number)s"
        )

        params["page_number"] = str(
            page_number
        )

    if slide_number is not None:
        filters.append(
            "content_metadata->>'slide_number' "
            "= %(slide_number)s"
        )

        params["slide_number"] = str(
            slide_number
        )

    has_metadata_filter = any([
        attachment_filename,
        sheet_name,
        page_number is not None,
        slide_number is not None,
    ])

    if not has_metadata_filter:
        return []
    
    where_clause = " AND ".join(
        filters
    )

    sql = f"""
        SELECT
            chunk_id,
            source,
            domain,
            space_id,
            space_key,
            page_id,
            page_title,
            parent_id,
            parent_title,
            path,
            section,
            heading_level,
            chunk_index,
            version,
            updated_at,
            web_url,
            content_type,
            content_metadata,
            text,
            NULL::double precision AS similarity
        FROM knowledge_chunks
        WHERE {where_clause}
        ORDER BY chunk_index
        LIMIT %(limit)s;
    """

    result = connection.execute(
        sql,
        params,
    )

    columns = [
        description.name
        for description in result.description
    ]

    return [
        dict(zip(columns, row))
        for row in result.fetchall()
    ]

def delete_chunks_by_source(
    connection,
    source,
):
    """
    Elimina los chunks previamente indexados de una fuente.

    Se utiliza durante una reconstrucción completa del índice
    para evitar conservar chunks obsoletos.
    """

    connection.execute(
        """
        DELETE FROM knowledge_chunks
        WHERE source = %(source)s;
        """,
        {
            "source": source,
        },
    )

def get_indexed_pages(
    connection,
    source: str = "confluence",
) -> dict[str, dict]:
    """
    Obtiene las páginas actualmente representadas en el
    índice vectorial.

    Se devuelve una sola entrada por page_id aunque una
    página tenga múltiples chunks.
    """

    result = connection.execute(
        """
        SELECT
            page_id,
            MAX(page_title) AS page_title,
            MAX(space_id) AS space_id,
            MAX(version) AS version,
            MAX(updated_at) AS updated_at,
            COUNT(*) AS chunk_count
        FROM knowledge_chunks
        WHERE source = %(source)s
        GROUP BY page_id;
        """,
        {
            "source": source,
        },
    )

    columns = [
        description.name
        for description in result.description
    ]

    pages = {}

    for row in result.fetchall():

        data = dict(
            zip(
                columns,
                row,
            )
        )

        page_id = str(
            data["page_id"]
        )

        pages[page_id] = {
            "page_id": page_id,
            "page_title": data[
                "page_title"
            ],
            "space_id": (
                str(data["space_id"])
                if data["space_id"]
                is not None
                else None
            ),
            "version": data[
                "version"
            ],
            "updated_at": data[
                "updated_at"
            ],
            "chunk_count": data[
                "chunk_count"
            ],
        }

    return pages

def delete_chunks_by_page(
    connection,
    page_id: str,
    source: str = "confluence",
):
    """
    Elimina todos los chunks asociados a una página
    concreta de una fuente.

    Esta función NO realiza commit. La transacción debe
    ser controlada por el servicio que la invoque.
    """

    connection.execute(
        """
        DELETE FROM knowledge_chunks
        WHERE source = %(source)s
          AND page_id = %(page_id)s;
        """,
        {
            "source": source,
            "page_id": str(page_id),
        },
    )


def replace_page_chunks(
    connection,
    page_id: str,
    chunks: list[dict],
    embeddings: list,
    source: str = "confluence",
):
    """
    Reemplaza de forma transaccional los chunks de una
    página.

    IMPORTANTE:
    - Los chunks y embeddings deben estar completamente
      preparados antes de llamar esta función.
    - Esta función NO realiza commit.
    - El servicio superior controla commit/rollback.
    """

    if len(chunks) != len(embeddings):
        raise ValueError(
            "La cantidad de chunks no coincide con "
            "la cantidad de embeddings."
        )

    delete_chunks_by_page(
        connection=connection,
        page_id=page_id,
        source=source,
    )

    for chunk, embedding in zip(
        chunks,
        embeddings,
    ):
        upsert_chunk(
            connection=connection,
            chunk=chunk,
            embedding=embedding,
        )

def search_page_neighbors(
    connection,
    seed_chunk_ids: list[str],
):
    """
    Recupera los fragmentos anterior y siguiente de las
    coincidencias aceptadas, dentro de la misma página,
    dominio, espacio y versión.
    """
    if not seed_chunk_ids:
        return []

    sql = """
        WITH neighbor_ids AS (
            SELECT DISTINCT n.chunk_id
            FROM knowledge_chunks a
            JOIN knowledge_chunks n
              ON n.source = a.source
             AND n.domain IS NOT DISTINCT FROM a.domain
             AND n.space_id IS NOT DISTINCT FROM a.space_id
             AND n.page_id = a.page_id
             AND n.version IS NOT DISTINCT FROM a.version
             AND n.content_type = 'page_text'
             AND ABS(n.chunk_index - a.chunk_index) = 1
            WHERE a.chunk_id = ANY(%(seed_chunk_ids)s)
              AND a.source = 'confluence'
              AND a.content_type = 'page_text'
              AND a.page_id IS NOT NULL
              AND NOT (
                  n.chunk_id = ANY(%(seed_chunk_ids)s)
              )
        )
        SELECT
            n.chunk_id,
            n.source,
            n.domain,
            n.space_id,
            n.space_key,
            n.page_id,
            n.page_title,
            n.parent_id,
            n.parent_title,
            n.path,
            n.section,
            n.heading_level,
            n.chunk_index,
            n.version,
            n.updated_at,
            n.web_url,
            n.content_type,
            n.content_metadata,
            n.text,
            NULL::double precision AS similarity
        FROM knowledge_chunks n
        JOIN neighbor_ids ids
          ON ids.chunk_id = n.chunk_id
        ORDER BY n.page_id, n.chunk_index, n.chunk_id
        LIMIT 10;
    """

    result = connection.execute(
        sql,
        {
            "seed_chunk_ids": list(
                dict.fromkeys(seed_chunk_ids)
            ),
        },
    )

    columns = [
        description.name
        for description in result.description
    ]

    return [
        dict(zip(columns, row))
        for row in result.fetchall()
    ]