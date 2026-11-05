"""
Crea de forma idempotente la tabla del historial conversacional:
assistant_config.conversation_turns.

La usa backend/app/services/conversation_context_service.py:
- lectura: SELECT created_at, payload ... WHERE conversation_id = %s
  ORDER BY id DESC LIMIT 4;
- escritura: INSERT (conversation_id, payload) con payload JSONB. id y
  created_at se completan con sus valores por defecto.

Si la tabla ya existe, primero comprueba que sea compatible con esas
lecturas y escrituras. Si no lo es, informa y termina sin ejecutar ningún
DDL: no borra, no altera columnas ni modifica datos. Sobre una tabla
compatible solo crea el índice de lectura si falta.
"""

import sys

SCHEMA = "assistant_config"
TABLE = "conversation_turns"
INDEX = "idx_conversation_turns_conversation_id"

CREATE_SCHEMA = f"CREATE SCHEMA IF NOT EXISTS {SCHEMA};"

CREATE_TABLE = f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA}.{TABLE} (
        -- Orden de los turnos: la lectura usa ORDER BY id DESC.
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

        -- Conversación a la que pertenece el turno.
        conversation_id TEXT NOT NULL,

        -- Turno serializado por save_conversation_turn.
        payload JSONB NOT NULL,

        -- Fecha del turno: la lectura la expone como recorded_at.
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        CONSTRAINT conversation_turns_conversation_id_check
            CHECK (conversation_id <> ''),

        CONSTRAINT conversation_turns_payload_object_check
            CHECK (jsonb_typeof(payload) = 'object')
    );
"""

# Cubre WHERE conversation_id = %s ORDER BY id DESC LIMIT 4.
CREATE_INDEX = f"""
    CREATE INDEX IF NOT EXISTS {INDEX}
    ON {SCHEMA}.{TABLE} (conversation_id, id DESC);
"""

INTEGER_TYPES = {"bigint", "integer"}
TEXT_TYPES = {"text", "character varying"}
TIMESTAMP_TYPES = {"timestamp with time zone", "timestamp without time zone"}


def _table_kind(cursor) -> str | None:
    cursor.execute(
        """
        SELECT table_type
        FROM information_schema.tables
        WHERE table_schema = %s AND table_name = %s
        """,
        (SCHEMA, TABLE),
    )
    row = cursor.fetchone()
    return row[0] if row else None


def _columns(cursor) -> dict[str, dict]:
    cursor.execute(
        """
        SELECT column_name, data_type, is_nullable,
               column_default, is_identity
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = %s
        """,
        (SCHEMA, TABLE),
    )
    return {
        name: {
            "data_type": data_type,
            "nullable": is_nullable == "YES",
            "default": default,
            "identity": is_identity == "YES",
        }
        for name, data_type, is_nullable, default, is_identity in cursor.fetchall()
    }


def compatibility_problems(table_kind: str | None, columns: dict[str, dict]) -> list[str]:
    """
    Problemas que impedirían las lecturas y escrituras del servicio.
    Lista vacía: la tabla es compatible.
    """

    if table_kind != "BASE TABLE":
        return [f"{SCHEMA}.{TABLE} existe, pero no es una tabla ({table_kind})."]

    problems = []

    def has_default(column):
        return column["identity"] or column["default"] is not None

    expected = {
        "id": INTEGER_TYPES,
        "conversation_id": TEXT_TYPES,
        "payload": {"jsonb"},
        "created_at": TIMESTAMP_TYPES,
    }

    for name, types in expected.items():
        column = columns.get(name)
        if column is None:
            problems.append(f"Falta la columna {name}.")
        elif column["data_type"] not in types:
            problems.append(
                f"La columna {name} es {column['data_type']}; "
                f"se esperaba {' o '.join(sorted(types))}."
            )

    # El INSERT del servicio solo aporta conversation_id y payload.
    for name in ("id", "created_at"):
        column = columns.get(name)
        if column is not None and not has_default(column):
            problems.append(
                f"La columna {name} no tiene valor por defecto ni es identity; "
                "el INSERT del servicio no la informa."
            )

    for name, column in sorted(columns.items()):
        if name in expected:
            continue
        if not column["nullable"] and not has_default(column):
            problems.append(
                f"La columna adicional {name} es NOT NULL sin valor por defecto; "
                "el INSERT del servicio fallaría."
            )

    return problems


def _index_exists(cursor) -> bool:
    cursor.execute(
        """
        SELECT 1 FROM pg_indexes
        WHERE schemaname = %s AND tablename = %s AND indexname = %s
        """,
        (SCHEMA, TABLE, INDEX),
    )
    return cursor.fetchone() is not None


def ensure_conversation_turns_table(connection) -> dict:
    """
    Crea o verifica la tabla en una sola transacción.

    Devuelve un informe {status, actions, problems}:
    - created: la tabla no existía y se creó con su índice.
    - verified: ya existía y es compatible (actions indica si se añadió el
      índice).
    - incompatible: ya existía con otra estructura. Se hace rollback sin
      ejecutar DDL; los datos no se tocan.
    """

    actions = []

    try:
        with connection.cursor() as cursor:
            kind = _table_kind(cursor)

            if kind is not None:
                problems = compatibility_problems(kind, _columns(cursor))
                if problems:
                    connection.rollback()
                    return {"status": "incompatible", "actions": [], "problems": problems}

                if not _index_exists(cursor):
                    cursor.execute(CREATE_INDEX)
                    actions.append(f"Índice {INDEX} creado sobre la tabla existente.")

                connection.commit()
                return {"status": "verified", "actions": actions, "problems": []}

            cursor.execute(CREATE_SCHEMA)
            cursor.execute(CREATE_TABLE)
            cursor.execute(CREATE_INDEX)
            actions.extend([
                f"Esquema {SCHEMA} verificado.",
                f"Tabla {SCHEMA}.{TABLE} creada.",
                f"Índice {INDEX} creado.",
            ])

        connection.commit()
        return {"status": "created", "actions": actions, "problems": []}

    except Exception:
        connection.rollback()
        raise


def main() -> int:
    from backend.app.repositories.vector_repository import get_connection

    connection = get_connection()

    try:
        report = ensure_conversation_turns_table(connection)
    finally:
        connection.close()

    print(f"{SCHEMA}.{TABLE}: {report['status']}")

    for action in report["actions"]:
        print(f"- {action}")

    if report["status"] == "incompatible":
        print("La tabla existente no es compatible con el servicio. No se modificó nada:")
        for problem in report["problems"]:
            print(f"- {problem}")
        print("Revisa la tabla manualmente; este script no la borra ni la altera.")
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
