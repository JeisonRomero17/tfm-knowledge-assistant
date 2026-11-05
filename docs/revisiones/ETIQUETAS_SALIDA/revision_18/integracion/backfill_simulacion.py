"""Ejecuta scripts.backfill_page_structure SIN --aplicar con la conexión forzada a solo lectura (sin mostrar claves)."""
import sys
from pathlib import Path
from dotenv import load_dotenv
sys.path.insert(0, '.')
load_dotenv(Path('../prototype/.env'), override=False)
import backend.app.repositories.vector_repository as vr
_original = vr.get_connection
def read_only_connection(*args, **kwargs):
    connection = _original(*args, **kwargs)
    connection.read_only = True
    return connection
vr.get_connection = read_only_connection
import scripts.backfill_page_structure as backfill
assert '--aplicar' not in sys.argv
sys.exit(backfill.main([]))
