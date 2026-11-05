"""Repetición diagnóstica única del caso 3 (D19), en proceso y sin tocar el código.

- Ejecuta la app real (lifespan incluido) con el TestClient y una sola petición
  en conversación nueva.
- Captura, solo en este proceso, cada intento de síntesis (answer, operations,
  value_claims y los valores que el backend detecta en cada claim) en
  <out>/generations.jsonl, fuera del control de versiones.
- Registra los identificadores de las tareas que devolvió el filtro y los
  compara con una lectura de referencia del tablero (texto visible de la
  columna, no índices ni label_ids).
No crea ni modifica tableros, tareas ni datos de negocio.
"""
import contextlib
import io
import json
import os
import sys
import time
from pathlib import Path

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
os.environ["SYNTHESIS_DEBUG_DIR"] = str(out)  # mecanismo existente (solo actúa con resultados no completos)
sys.path.insert(0, str(Path.cwd()))

from fastapi.testclient import TestClient  # noqa: E402
from backend.main import app  # noqa: E402
from backend.app.connectors.monday import get_board  # noqa: E402
from backend.app.services.monday_service import MondayService  # noqa: E402
from backend.app.services.synthesis_service import SynthesisService  # noqa: E402

QUESTION = "¿Qué tareas del proyecto Boreal tienen prioridad Alta?"
attempts, filter_calls = [], []

original_issues = SynthesisService._generation_issues


def capture_issues(question, generation, evidence_index, step_results, defects=None):
    result = original_issues(question, generation, evidence_index, step_results, defects)
    attempts.append({
        "attempt": len(attempts) + 1,
        "answer": generation.answer,
        "used_evidence_ids": generation.used_evidence_ids,
        "evidence_sufficient": generation.evidence_sufficient,
        "operations": [o.model_dump() for o in generation.operations],
        "value_claims": [
            {**c.model_dump(),
             "detected_values": [[k, raw] for k, _, raw in SynthesisService._value_tokens(c.text)]}
            for c in generation.value_claims],
        "answer_values": [[k, raw] for k, _, raw in SynthesisService._value_tokens(generation.answer)],
        "defects": list(defects or []),
    })
    return result


SynthesisService._generation_issues = staticmethod(capture_issues)

original_filter = MondayService.search_by_column_filters


def capture_filter(self, project, board_id, filters):
    result = original_filter(self, project=project, board_id=board_id, filters=filters)
    filter_calls.append({"project": project, "board_id": board_id, "filters": filters,
                         "item_ids": sorted(str(i.get("id")) for i in result.get("items", [])),
                         "count": result.get("count"), "truncated": result.get("truncated")})
    return result


MondayService.search_by_column_filters = capture_filter

log = io.StringIO()
with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
    with TestClient(app) as client:
        start = time.perf_counter()
        response = client.post("/api/query", json={"question": QUESTION})
        elapsed = round(time.perf_counter() - start, 2)

reference = None
if filter_calls:
    call = filter_calls[0]
    column_id = call["filters"][0]["column_id"]
    board = get_board(str(call["board_id"]))
    items = board.get("items_page", {}).get("items", []) or board.get("items", [])
    column = next(c for c in board["columns"] if str(c["id"]) == column_id)
    reference = {
        "column": column["title"],
        "item_ids_with_text_Alta": sorted(
            str(i["id"]) for i in items
            if any(str(v["id"]) == column_id and v.get("text") == "Alta" for v in i["column_values"])),
        "board_item_count": len(items),
    }

body = response.json()
(out / "response.json").write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
(out / "generations.jsonl").write_text(
    "".join(json.dumps(a, ensure_ascii=False) + "\n" for a in attempts), encoding="utf-8")
(out / "backend.log").write_text(log.getvalue(), encoding="utf-8")
summary = {
    "question": QUESTION, "http_status": response.status_code, "elapsed_s": elapsed,
    "status": body.get("status"), "error_type": (body.get("error") or {}).get("type"),
    "filter_calls": filter_calls, "reference": reference,
    "source_item_ids": sorted(str((s.get("metadata") or {}).get("item_id")) for s in body.get("sources") or []),
    "attempts": [{"attempt": a["attempt"], "defects": a["defects"],
                  "claims": [{"source": c["source"], "field": (c.get("reference") or {}).get("field"),
                              "evidence_id": (c.get("reference") or {}).get("evidence_id"),
                              "detected_kinds": [k for k, _ in c["detected_values"]]}
                             for c in a["value_claims"]],
                  "operations_evidence": [o["evidence_ids"] for o in a["operations"]],
                  "answer_value_kinds": [k for k, _ in a["answer_values"]]} for a in attempts],
}
(out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=1))
