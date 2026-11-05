"""Solo lectura: busca columnas que coincidan tras normalizar en todos los tableros."""
import json, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from backend.app.connectors.monday import get_boards, get_board_metadata_only
from backend.app.services.monday_concept_resolver import normalize_label
from backend.app.services.monday_service import extract_monday_project_domain
out = []
for b in get_boards():
    meta = get_board_metadata_only(str(b["id"]))
    names = Counter(normalize_label(c.get("title") or "") for c in meta.get("columns", []))
    out.append({"board_id": str(b["id"]), "board_name": b.get("name"),
                "project_domain": extract_monday_project_domain(b.get("description")),
                "columns": len(meta.get("columns", [])),
                "collisions": sorted(n for n, k in names.items() if k > 1)})
Path(sys.argv[1]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=1))
