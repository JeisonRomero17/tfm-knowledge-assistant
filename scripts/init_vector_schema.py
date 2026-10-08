import logging
import os

import psycopg
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main():
    with psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5433"),
        dbname=os.getenv("POSTGRES_DB", "tfm_prototype"),
        user=os.getenv("POSTGRES_USER", "tfm_user"),
        password=os.getenv("POSTGRES_PASSWORD"),
    ) as connection:

        connection.execute("""
            CREATE EXTENSION IF NOT EXISTS vector;
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS public.knowledge_chunks (
                chunk_id VARCHAR(255) PRIMARY KEY,
                source VARCHAR(50) NOT NULL,
                space_id VARCHAR(255),
                space_key VARCHAR(255),
                page_id VARCHAR(255),
                page_title TEXT,
                parent_id VARCHAR(255),
                parent_title TEXT,
                path TEXT,
                section TEXT,
                heading_level INTEGER,
                chunk_index INTEGER,
                version INTEGER,
                updated_at TIMESTAMPTZ,
                web_url TEXT,
                text TEXT NOT NULL,
                embedding VECTOR(1024) NOT NULL,
                content_type VARCHAR(50) NOT NULL
                    DEFAULT 'page_text',
                content_metadata JSONB NOT NULL
                    DEFAULT '{}'::jsonb,
                domain VARCHAR(100)
            );
        """)

        connection.execute("""
            ALTER TABLE public.knowledge_chunks
                ADD COLUMN IF NOT EXISTS content_type
                    VARCHAR(50) NOT NULL DEFAULT 'page_text',
                ADD COLUMN IF NOT EXISTS content_metadata
                    JSONB NOT NULL DEFAULT '{}'::jsonb,
                ADD COLUMN IF NOT EXISTS domain
                    VARCHAR(100);
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
                idx_knowledge_chunks_domain
            ON public.knowledge_chunks(domain);
        """)

    logger.info(
        "Esquema vectorial inicializado correctamente."
    )


if __name__ == "__main__":
    main()