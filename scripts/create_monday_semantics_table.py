
from backend.app.repositories.vector_repository import get_connection


def main():
    """
    Crea el esquema y la tabla de reglas semánticas
    para los tableros de Monday.

    No inserta reglas ni modifica tablas existentes.
    """

    connection = get_connection()

    try:
        with connection.cursor() as cursor:

            # Separamos la configuración interna
            # de las tablas operativas del prototipo.
            cursor.execute("""
                CREATE SCHEMA IF NOT EXISTS assistant_config;
            """)

            # Cada tablero tendrá un registro de reglas.
            # JSONB permite guardar definiciones estructuradas.
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS
                    assistant_config.monday_board_semantics (
                        board_id TEXT PRIMARY KEY,
                        project_domain TEXT NOT NULL,
                        business_rules JSONB NOT NULL
                            DEFAULT '{}'::jsonb,
                        updated_at TIMESTAMPTZ NOT NULL
                            DEFAULT NOW(),

                        CONSTRAINT monday_rules_object_check
                            CHECK (
                                jsonb_typeof(business_rules)
                                = 'object'
                            )
                    );
            """)

        # Confirmamos ambos cambios en PostgreSQL.
        connection.commit()

        print("Esquema assistant_config verificado.")
        print("Tabla monday_board_semantics verificada.")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    main()
