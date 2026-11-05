"""Consulta de solo lectura de la metadata Monday para elegir los casos reales.

No escribe en Monday ni en la base. Solo imprime estructura (columnas, tipos,
etiquetas), nombres de conceptos registrados y recuentos agregados por etiqueta.
No imprime items, credenciales ni variables de entorno.
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from backend.app.connectors.monday import get_board  # noqa: E402
from backend.app.services.monday_concept_resolver import normalize_label  # noqa: E402
from backend.app.services.monday_semantic_context_service import (  # noqa: E402
    MondaySemanticContextService,
)

service = MondaySemanticContextService()
report = {}

for project in ("atlas", "boreal", "cobalto"):
    try:
        ctx = service.get_project_context(project)
    except Exception as exc:  # tablero inexistente para el proyecto
        report[project] = {"error": type(exc).__name__, "message": str(exc)[:200]}
        continue

    meta = ctx["technical_metadata"]
    names = Counter(normalize_label(c.get("name") or "") for c in meta["columns"])
    board = get_board(str(ctx["board_id"]))
    items = board.get("items_page", {}).get("items", []) or board.get("items", [])

    label_counts = {}
    for column in meta["columns"]:
        if column["type"] not in ("status", "dropdown"):
            continue
        counts = Counter()
        for item in items:
            for value in item.get("column_values", []):
                if str(value.get("id")) != str(column["id"]):
                    continue
                try:
                    parsed = json.loads(value.get("value") or "{}")
                except (TypeError, ValueError):
                    parsed = {}
                if not isinstance(parsed, dict):
                    continue
                if column["type"] == "status":
                    ids = [] if parsed.get("index") is None else [parsed["index"]]
                else:
                    ids = parsed.get("ids", []) or []
                for label_id in ids:
                    counts[str(label_id)] += 1
        label_counts[column["id"]] = dict(counts)

    rules = ctx.get("business_rules") or {}
    concepts = rules.get("concepts") if isinstance(rules, dict) else None
    report[project] = {
        "board_id": ctx["board_id"],
        "board_name": meta.get("board_name"),
        "item_count": len(items),
        "semantic_status": ctx["semantic_status"],
        "validation_errors": ctx["validation_errors"],
        "columns": [
            {
                "id": c["id"],
                "name": c["name"],
                "type": c["type"],
                "labels": [
                    {"id": l["id"], "name": l["name"],
                     "items": label_counts.get(c["id"], {}).get(l["id"], 0)}
                    for l in c["labels"]
                ],
            }
            for c in meta["columns"]
        ],
        "normalized_name_collisions": sorted(n for n, k in names.items() if k > 1),
        "business_rules": rules,
        "concept_keys": list(concepts) if isinstance(concepts, (dict, list)) else None,
    }

out = Path(sys.argv[1])
out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print("ok", out)
