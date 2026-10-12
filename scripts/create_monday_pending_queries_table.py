
from backend.app.repositories.vector_repository import get_connection


def main():
    """
    Crea la tabla de consultas que esperan
    confirmación del usuario.

    No modifica las reglas empresariales
    ni los datos de Monday.
    """

    connection = get_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS
                    assistant_config.monday_pending_queries (
                        request_id UUID PRIMARY KEY,

                        -- Identifica la conversación que
                        -- originó la consulta.
                        conversation_id TEXT NOT NULL,

                        -- Contexto original de la pregunta.
                        project_domain TEXT NOT NULL,
                        board_id TEXT NOT NULL,
                        original_question TEXT NOT NULL,

                        -- Propuesta generada para que
                        -- el usuario pueda revisarla.
                        proposed_selection JSONB NOT NULL,

                        -- Ciclo de vida de la solicitud.
                        status TEXT NOT NULL DEFAULT 'pending',

                        created_at TIMESTAMPTZ NOT NULL
                            DEFAULT NOW(),

                        expires_at TIMESTAMPTZ NOT NULL,

                        resolved_at TIMESTAMPTZ,

                        CONSTRAINT pending_selection_object_check
                            CHECK (
                                jsonb_typeof(proposed_selection)
                                = 'object'
                            ),

                        CONSTRAINT pending_status_check
                            CHECK (
                                status IN (
                                    'pending',
                                    'confirmed',
                                    'cancelled',
                                    'expired'
                                )
                            ),

                        CONSTRAINT pending_expiration_check
                            CHECK (expires_at > created_at)
                    );
            """)

            # Facilita buscar solicitudes pendientes
            # pertenecientes a una conversación.
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS
                    idx_monday_pending_conversation
                ON assistant_config.monday_pending_queries
                    (conversation_id, status);
            """)

        connection.commit()

        print("Tabla de consultas pendientes verificada.")
        print("Indice de conversacion verificado.")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    main()
