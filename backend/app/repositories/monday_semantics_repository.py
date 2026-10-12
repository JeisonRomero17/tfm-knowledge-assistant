
import json

from backend.app.repositories.vector_repository import (
    get_connection,
)


def get_board_semantics(board_id: str) -> dict | None:
    """
    Recupera las reglas semánticas de un tablero.

    Devuelve None cuando el tablero no tiene
    configuración registrada.
    """

    connection = get_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    board_id,
                    project_domain,
                    business_rules,
                    updated_at
                FROM assistant_config.monday_board_semantics
                WHERE board_id = %s
                """,
                (str(board_id),),
            )

            row = cursor.fetchone()

            if row is None:
                return None

            return {
                "board_id": row[0],
                "project_domain": row[1],
                "business_rules": row[2],
                "updated_at": row[3].isoformat(),
            }

    finally:
        connection.close()


def save_board_semantics(
    board_id: str,
    project_domain: str,
    business_rules: dict,
) -> None:
    """
    Inserta o actualiza las reglas semánticas
    de un tablero de Monday.

    Utiliza parámetros SQL para evitar
    concatenar valores en la consulta.
    """

    if not isinstance(business_rules, dict):
        raise ValueError(
            "business_rules debe ser un diccionario."
        )

    connection = get_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO
                    assistant_config.monday_board_semantics (
                        board_id,
                        project_domain,
                        business_rules
                    )
                VALUES (%s, %s, %s::jsonb)

                ON CONFLICT (board_id)
                DO UPDATE SET
                    project_domain = EXCLUDED.project_domain,
                    business_rules = EXCLUDED.business_rules,
                    updated_at = NOW()
                """,
                (
                    str(board_id),
                    project_domain,
                    json.dumps(
                        business_rules,
                        ensure_ascii=False,
                    ),
                ),
            )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()
