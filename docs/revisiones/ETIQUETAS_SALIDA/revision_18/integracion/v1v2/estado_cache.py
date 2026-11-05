import sys
from pathlib import Path
from dotenv import load_dotenv
sys.path.insert(0, '.')
load_dotenv(Path('.env'), override=False)
from backend.app.repositories.vector_repository import get_connection
c = get_connection(); c.read_only = True
try:
    with c.cursor() as cur:
        print('destino:', c.info.host, c.info.port, c.info.dbname)
        cur.execute("SELECT count(*) FROM assistant_config.confluence_page_structure"); print('estructuras:', cur.fetchone()[0])
        cur.execute("SELECT page_id, version, model, created_at FROM assistant_config.documentary_rules ORDER BY page_id"); rows = cur.fetchall()
        print('reglas guardadas:', len(rows), rows)
        cur.execute("SELECT page_id, version FROM assistant_config.confluence_page_structure WHERE page_id IN ('295216','524330','98518') ORDER BY page_id"); print('estructuras de las páginas de E6:', cur.fetchall())
        cur.execute("SELECT count(*) FROM assistant_config.conversation_turns"); print('conversation_turns:', cur.fetchone()[0])
        cur.execute("SELECT count(*) FROM assistant_config.monday_pending_queries"); print('monday_pending_queries:', cur.fetchone()[0])
    c.rollback()
finally:
    c.close()
