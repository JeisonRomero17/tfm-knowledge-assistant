"""Referencia de solo lectura: tareas del tablero del proyecto cuya columna
indicada muestra el texto indicado (texto visible, sin índices ni label_ids)."""
import json, sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from backend.app.connectors.monday import get_boards, get_board
from backend.app.services.monday_service import extract_monday_project_domain, normalize_text

project, column_title, text, out = sys.argv[1:5]
summary = next(b for b in get_boards()
               if normalize_text(extract_monday_project_domain(b.get("description")) or "") == normalize_text(project))
board = get_board(str(summary["id"]))
column = [c for c in board["columns"] if c["title"] == column_title]
assert len(column) == 1, "columna no única"
column_id = str(column[0]["id"])
items = board.get("items_page", {}).get("items", []) or board.get("items", [])
matching = sorted(str(i["id"]) for i in items
                  if any(str(v["id"]) == column_id and v.get("text") == text for v in i["column_values"]))
reference = {"read_at": datetime.now(timezone.utc).isoformat(), "project": project,
             "board_id": str(board["id"]), "column": column_title, "column_id": column_id,
             "visible_text": text, "board_item_count": len(items), "matching_item_ids": matching}
Path(out).write_text(json.dumps(reference, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(reference, ensure_ascii=False))
