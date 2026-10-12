
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from psycopg.types.json import Jsonb

from backend.app.repositories.vector_repository import get_connection


def create_pending_query(
    conversation_id: str,
    project_domain: str,
    board_id: str,
    original_question: str,
    proposed_selection: dict,
    ttl_minutes: int = 30,
) -> str:
    """
    Guarda una consulta que necesita confirmación.

    proposed_selection conserva el plan completo,
    incluidos los filtros que no deben perderse.
    """

    if not isinstance(proposed_selection, dict):
        raise ValueError("proposed_selection debe ser un diccionario.")

    if not 1 <= ttl_minutes <= 1440:
        raise ValueError("ttl_minutes debe estar entre 1 y 1440.")

    request_id = uuid4()
    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=ttl_minutes
    )

    connection = get_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO assistant_config.monday_pending_queries (
                    request_id,
                    conversation_id,
                    project_domain,
                    board_id,
                    original_question,
                    proposed_selection,
                    expires_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    request_id,
                    conversation_id,
                    project_domain,
                    board_id,
                    original_question,
                    Jsonb(proposed_selection),
                    expires_at,
                ),
            )

        connection.commit()
        return str(request_id)

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def get_pending_query(
    request_id: str,
    conversation_id: str,
) -> dict | None:
    """
    Recupera una consulta pendiente y no expirada.

    Exige coincidencia de request_id y conversation_id.
    """

    connection = get_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    request_id,
                    conversation_id,
                    project_domain,
                    board_id,
                    original_question,
                    proposed_selection,
                    status,
                    expires_at
                FROM assistant_config.monday_pending_queries
                WHERE request_id = %s::uuid
                  AND conversation_id = %s
                  AND status = 'pending'
                  AND expires_at > NOW()
                """,
                (request_id, conversation_id),
            )

            row = cursor.fetchone()

            if row is None:
                return None

            return {
                "request_id": str(row[0]),
                "conversation_id": row[1],
                "project_domain": row[2],
                "board_id": row[3],
                "original_question": row[4],
                "proposed_selection": row[5],
                "status": row[6],
                "expires_at": row[7].isoformat(),
            }

    finally:
        connection.close()


def confirm_pending_query(
    request_id: str,
    conversation_id: str,
    confirmed_selection: dict,
) -> dict | None:
    """
    Confirma una consulta pendiente de forma transaccional.

    Solo permite la transición:
        pending -> confirmed

    Conserva el plan original y almacena la selección
    confirmada dentro de proposed_selection.
    """

    if not isinstance(confirmed_selection, dict):
        raise ValueError("confirmed_selection debe ser un diccionario.")

    connection = get_connection()

    try:
        with connection.cursor() as cursor:

            # Bloqueamos la fila para impedir que
            # dos confirmaciones simultáneas avancen.
            cursor.execute(
                """
                SELECT proposed_selection
                FROM assistant_config.monday_pending_queries
                WHERE request_id = %s::uuid
                  AND conversation_id = %s
                  AND status = 'pending'
                  AND expires_at > NOW()
                FOR UPDATE
                """,
                (request_id, conversation_id),
            )

            row = cursor.fetchone()

            if row is None:
                connection.rollback()
                return None

            original_data = row[0]

            # No reemplazamos query_plan:
            # conservamos todos los filtros originales.
            updated_data = {
                **original_data,
                "confirmed_selection": confirmed_selection,
            }

            cursor.execute(
                """
                UPDATE assistant_config.monday_pending_queries
                SET proposed_selection = %s,
                    status = 'confirmed',
                    resolved_at = NOW()
                WHERE request_id = %s::uuid
                  AND conversation_id = %s
                  AND status = 'pending'
                """,
                (
                    Jsonb(updated_data),
                    request_id,
                    conversation_id,
                ),
            )

        connection.commit()

        return {
            "request_id": request_id,
            "status": "confirmed",
            "proposed_selection": updated_data,
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()



def get_confirmed_query(
    request_id: str,
    conversation_id: str,
) -> dict | None:
    """
    Recupera una consulta confirmada desde PostgreSQL.

    No modifica su estado.
    Permite reintentar la ejecución si Monday falla.
    """

    connection = get_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    request_id,
                    conversation_id,
                    project_domain,
                    board_id,
                    original_question,
                    proposed_selection,
                    status
                FROM assistant_config.monday_pending_queries
                WHERE request_id = %s::uuid
                  AND conversation_id = %s
                  AND status = 'confirmed'
                """,
                (request_id, conversation_id),
            )

            row = cursor.fetchone()

            if row is None:
                return None

            return {
                "request_id": str(row[0]),
                "conversation_id": row[1],
                "project_domain": row[2],
                "board_id": str(row[3]),
                "original_question": row[4],
                "proposed_selection": row[5],
                "status": row[6],
            }

    finally:
        connection.close()
