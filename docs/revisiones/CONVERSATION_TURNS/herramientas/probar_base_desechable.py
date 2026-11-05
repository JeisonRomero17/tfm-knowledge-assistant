"""Comprobación de E2 contra un PostgreSQL desechable.

Uso (desde prototype/, con un servidor desechable ya arrancado):
    E2_PG_PORT=<puerto> E2_PG_PASSWORD=<clave desechable> \\
    ..\\.venv\\Scripts\\python.exe -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . \\
        docs\\revisiones\\CONVERSATION_TURNS\\herramientas\\probar_base_desechable.py <informe.json>

Garantías:
- Solo se conecta a 127.0.0.1 con los parámetros E2_PG_* de este proceso.
  No usa get_connection(), no lee .env (run_offline lo impide) y rechaza el
  puerto de la base activa (5433).
- Crea bases propias (prefijo e2_) dentro del servidor desechable y escribe
  solo en ellas.

Escenarios:
1. Base vacía: creación inicial, segunda ejecución sin cambios y estructura
   resultante; ida y vuelta real de save_conversation_turn y
   load_conversation_context; restricciones de la tabla.
2. Tabla incompatible con datos: se informa y no se modifica nada.
3. Tabla compatible sin índice, con datos: solo se añade el índice.
"""
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import psycopg

from scripts import create_conversation_turns_table as installer

ACTIVE_PORT = 5433
HOST = "127.0.0.1"
PORT = int(os.environ["E2_PG_PORT"])
PASSWORD = os.environ["E2_PG_PASSWORD"]

if PORT == ACTIVE_PORT:
    raise SystemExit("Puerto de la base activa: no se ejecuta.")


def connect(dbname, autocommit=False):
    return psycopg.connect(host=HOST, port=PORT, dbname=dbname, user="postgres",
                           password=PASSWORD, autocommit=autocommit)


def fresh_database(name):
    assert name.startswith("e2_")
    with connect("postgres", autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {name}")
        admin.execute(f"CREATE DATABASE {name}")


def structure(dbname):
    with connect(dbname) as connection:
        columns = connection.execute(
            """
            SELECT column_name, data_type, is_nullable, column_default, is_identity
            FROM information_schema.columns
            WHERE table_schema = 'assistant_config' AND table_name = 'conversation_turns'
            ORDER BY ordinal_position
            """
        ).fetchall()
        indexes = connection.execute(
            """
            SELECT indexname, indexdef FROM pg_indexes
            WHERE schemaname = 'assistant_config' AND tablename = 'conversation_turns'
            ORDER BY indexname
            """
        ).fetchall()
        constraints = connection.execute(
            """
            SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint
            WHERE conrelid = 'assistant_config.conversation_turns'::regclass
            ORDER BY conname
            """
        ).fetchall()
        rows = connection.execute("SELECT count(*) FROM assistant_config.conversation_turns").fetchone()[0]
    return {
        "columns": [list(row) for row in columns],
        "indexes": [list(row) for row in indexes],
        "constraints": [list(row) for row in constraints],
        "rows": rows,
    }


def run_installer(dbname):
    connection = connect(dbname)
    try:
        return installer.ensure_conversation_turns_table(connection)
    finally:
        connection.close()


def scenario_empty(report):
    fresh_database("e2_vacia")
    first = run_installer("e2_vacia")
    after_first = structure("e2_vacia")
    second = run_installer("e2_vacia")
    after_second = structure("e2_vacia")

    # Ida y vuelta real del servicio contra la tabla creada.
    from backend.app.services import conversation_context_service as service

    @contextmanager
    def disposable_connection():
        with connect("e2_vacia") as connection:
            yield connection

    with patch.object(service, "get_connection", disposable_connection):
        for number in range(1, 6):
            service.save_conversation_turn("conv-e2", {
                "question": f"pregunta {number}", "status": "success", "answer": f"respuesta {number}",
                "steps": {}, "sources": [], "analysis_state": None, "pending_clarification": None,
            })
        service.save_conversation_turn("otra-conv", {"question": "ajena", "steps": {}})
        loaded = service.load_conversation_context("conv-e2")

    constraint_checks = {}
    for name, sql, params in [
        ("payload_no_objeto", "INSERT INTO assistant_config.conversation_turns (conversation_id, payload) "
                              "VALUES (%s, %s::jsonb)", ("conv-e2", "[1, 2]")),
        ("conversation_id_vacio", "INSERT INTO assistant_config.conversation_turns (conversation_id, payload) "
                                  "VALUES (%s, %s::jsonb)", ("", "{}")),
        ("id_manual", "INSERT INTO assistant_config.conversation_turns (id, conversation_id, payload) "
                      "VALUES (999, %s, %s::jsonb)", ("conv-e2", "{}")),
    ]:
        with connect("e2_vacia") as connection:
            try:
                connection.execute(sql, params)
                constraint_checks[name] = "aceptado"
            except psycopg.Error as error:
                constraint_checks[name] = f"rechazado: {type(error).__name__}"

    with connect("e2_vacia") as connection:
        plan = connection.execute(
            "EXPLAIN SELECT created_at, payload FROM assistant_config.conversation_turns "
            "WHERE conversation_id = 'conv-e2' ORDER BY id DESC LIMIT 4"
        ).fetchall()

    report["base_vacia"] = {
        "primera_ejecucion": first,
        "estructura_tras_primera": after_first,
        "segunda_ejecucion": second,
        "estructura_identica_tras_segunda": after_first == {**after_second, "rows": after_first["rows"]},
        "servicio": {
            "turnos_leidos": len(loaded["turns"]),
            "preguntas_en_orden": [turn["question"] for turn in loaded["turns"]],
            "recorded_at_presente": all(turn.get("recorded_at") for turn in loaded["turns"]),
            "estado": loaded["status"],
        },
        "restricciones": constraint_checks,
        "plan_lectura": [row[0] for row in plan],
    }


def scenario_incompatible(report):
    fresh_database("e2_incompatible")
    with connect("e2_incompatible") as connection:
        connection.execute("CREATE SCHEMA assistant_config")
        connection.execute(
            "CREATE TABLE assistant_config.conversation_turns ("
            "id SERIAL PRIMARY KEY, conversation_id TEXT NOT NULL, payload TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO assistant_config.conversation_turns (conversation_id, payload) VALUES ('c', 'datos previos')"
        )
    before = structure("e2_incompatible")
    result = run_installer("e2_incompatible")
    after = structure("e2_incompatible")
    with connect("e2_incompatible") as connection:
        payload = connection.execute("SELECT payload FROM assistant_config.conversation_turns").fetchone()[0]
    report["tabla_incompatible"] = {
        "resultado": result,
        "estructura_sin_cambios": before == after,
        "datos_conservados": payload == "datos previos" and after["rows"] == 1,
    }


def scenario_without_index(report):
    fresh_database("e2_sin_indice")
    with connect("e2_sin_indice") as connection:
        connection.execute("CREATE SCHEMA assistant_config")
        connection.execute(
            "CREATE TABLE assistant_config.conversation_turns ("
            "id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, conversation_id TEXT NOT NULL, "
            "payload JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
        )
        connection.execute(
            "INSERT INTO assistant_config.conversation_turns (conversation_id, payload) VALUES ('c', '{\"a\": 1}')"
        )
    before = structure("e2_sin_indice")
    result = run_installer("e2_sin_indice")
    after = structure("e2_sin_indice")
    report["tabla_compatible_sin_indice"] = {
        "resultado": result,
        "indices_antes": [name for name, _ in before["indexes"]],
        "indices_despues": [name for name, _ in after["indexes"]],
        "columnas_sin_cambios": before["columns"] == after["columns"],
        "restricciones_sin_cambios": before["constraints"] == after["constraints"],
        "filas": [before["rows"], after["rows"]],
    }


def main():
    report = {"servidor": f"{HOST}:{PORT} (desechable)"}
    with connect("postgres") as connection:
        report["version"] = connection.execute("SHOW server_version").fetchone()[0]
    scenario_empty(report)
    scenario_incompatible(report)
    scenario_without_index(report)
    output = Path(sys.argv[1])
    output.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
