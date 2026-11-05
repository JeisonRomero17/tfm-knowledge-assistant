import json

from psycopg.types.json import Jsonb

from backend.app.repositories.vector_repository import get_connection
from backend.app.services.performance_service import measure_stage

@measure_stage("conversation.load")
def load_conversation_context(
    conversation_id: str | None,
) -> dict:
    if not conversation_id:
        return {
            "status": "available",
            "turns": [],
        }

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT created_at, payload
                FROM assistant_config.conversation_turns
                WHERE conversation_id = %s
                ORDER BY id DESC
                LIMIT 4
                """,
                (conversation_id,),
            )

            rows = cursor.fetchall()

    return {
        "status": "available",
        "turns": [
            {
                "recorded_at": row[0].isoformat(),
                **row[1],
            }
            for row in reversed(rows)
        ],
    }


def save_conversation_turn(
    conversation_id: str | None,
    result: dict,
    confirmed_selection: dict | None = None,
) -> None:
    if not conversation_id:
        return

    executions = []

    for step in result.get("steps", {}).values():
        data = step.get("result")
        data = data if isinstance(data, dict) else {}

        executions.append({
            "step_id": step.get("step_id"),
            "tool": step.get("tool"),
            "domain": step.get("domain"),
            "status": step.get("status"),
            "query": step.get("query"),
            "data_status": data.get("status"),
            "generated_sql": data.get("generated_sql"),
            "explanation": data.get("explanation"),
            "count": data.get("count"),
            "filters": data.get("filters"),
            "applied_criteria": data.get("applied_criteria"),
            "selection_contract": data.get("selection_contract"),
            "row_count": data.get("row_count"),
            "truncated": data.get("truncated"),
        })

    payload = {
        "pending_clarification": result.get("pending_clarification"),
        "resolved_question": result.get("resolved_question"),
        "analysis_state": result.get("analysis_state"),
        "question": result.get("question"),
        "answer": result.get("answer"),
        "status": result.get("status"),
        "evidence_sufficient": result.get("evidence_sufficient"),
        # Continuidad conversacional, separada de la suficiencia de la respuesta.
        "context_reliable": result.get("context_reliable"),
        "sources": result.get("sources", []),
        "plan": result.get("plan"),
        "executions": executions,
        "confirmed_selection": confirmed_selection,
    }

    # Convertir fechas u otros valores a JSON compatible.
    payload = json.loads(
        json.dumps(
            payload,
            ensure_ascii=False,
            default=str,
        )
    )

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO assistant_config.conversation_turns (
                    conversation_id,
                    payload
                )
                VALUES (%s, %s)
                """,
                (
                    conversation_id,
                    Jsonb(payload),
                ),
            )