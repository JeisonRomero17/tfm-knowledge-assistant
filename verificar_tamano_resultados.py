"""Regresión acumulada: total, filas devueltas y truncamiento hasta la síntesis.

Simulado: cursor de PostgreSQL, lectura del tablero Monday y respuestas del LLM.
Real: MondayService, execute_read_only_sql, SQLService.ask, el orquestador,
la evidencia de síntesis y el aviso determinista de resultados limitados.
"""
from verificar_respuesta_libre_opciones import *
import contextlib
import io
import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.app.models.planner_models import PlanStep, QueryPlan
from backend.app.models.synthesis_models import SynthesisGeneration
from backend.app.services import monday_confirmed_execution_service as confirmed_module
from backend.app.services import monday_service as monday_module
from backend.app.services import sql_executor as executor_module
from backend.app.services.execution_scope_service import append_scope, result_size
from backend.app.services.monday_service import MondayService
from backend.app.services.orchestrator_service import OrchestratorService
from backend.app.services.sql_service import SQLService
from backend.app.services.synthesis_service import SYNTHESIS_SYSTEM_PROMPT, SynthesisService


class FakeCursor:
    def __init__(self, columns, rows):
        self.description = [SimpleNamespace(name=name) for name in columns]
        self.rows = rows
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql):
        self.statements.append(sql)

    def fetchmany(self, size):
        return self.rows[:size]


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.rolled_back = False

    def cursor(self):
        return self._cursor

    def rollback(self):
        self.rolled_back = True

    def close(self):
        pass


LISTING_SQL = "SELECT record_id FROM ops.records"


def run_sql(rows, max_rows, columns=("record_id",), sql=LISTING_SQL, cursors=None):
    """Ejecutor real con una base simulada."""
    cursor = FakeCursor(list(columns), rows)
    connection = FakeConnection(cursor)
    with patch.object(executor_module, "get_connection", return_value=connection), \
         patch.object(executor_module, "validate_sql", return_value={"tables_used": ["ops.records"]}):
        result = executor_module.execute_read_only_sql(sql=sql, domain="demo", max_rows=max_rows)
    assert connection.rolled_back
    if cursors is not None:
        cursors.append(cursor)
    return result


def sql_service_result(rows, max_rows, columns=("record_id",), sql=LISTING_SQL, cursors=None):
    """SQLService.ask real; solo la generación del LLM está simulada."""
    service = SQLService.__new__(SQLService)
    service.text_to_sql = Mock(generate=Mock(return_value=SimpleNamespace(
        answerable=True, sql=sql, structured_query=None,
        tables_used=["ops.records"], explanation="Listado de registros.",
    )))
    service._execute_checked = lambda generation, **kwargs: run_sql(
        rows, max_rows, columns, sql=generation.sql, cursors=cursors)
    return service.ask(question="Listado de registros", domain="demo")


def monday_items(total):
    return [
        {"task": f"integracion modulo {index}", "description": "", "domain": "demo",
         "status": "Abierta", "priority": None, "group": None, "name": f"Elemento {index}"}
        for index in range(1, total + 1)
    ]


def monday_text_result(total, top_k):
    service = MondayService.__new__(MondayService)
    service.get_all_items = Mock(return_value=monday_items(total))
    return service.search(query="integracion", project="demo", top_k=top_k, board_id="10")


def filtered_board(matching, other):
    def item(index, label_index):
        return {"id": str(index), "name": f"Elemento {index}", "column_values": [
            {"id": "estado", "type": "status", "text": "x",
             "value": json.dumps({"index": label_index})}]}
    return {
        "description": "project-domain: demo",
        "columns": [{"id": "estado", "type": "status", "title": "Estado",
                     "settings_str": json.dumps({"labels": {"1": "Hecho", "2": "Abierta"}})}],
        "items_page": {"items": [item(i, 1) for i in range(matching)]
                       + [item(100 + i, 2) for i in range(other)]},
    }


def monday_filtered_result(matching, other):
    service = MondayService.__new__(MondayService)
    with patch.object(monday_module, "get_board", return_value=filtered_board(matching, other)):
        return service.search_by_column_filters(
            project="demo", board_id="10",
            filters=[{"column_id": "estado", "label_ids": ["1"]}],
        )


def synthesis_service(answer="Respuesta.", used=()):
    from backend.app.models.synthesis_models import RetrievalAssertionReview
    service = SynthesisService.__new__(SynthesisService)
    generation = SynthesisGeneration(answer=answer, used_evidence_ids=list(used), evidence_sufficient=True)

    # El revisor de recuperación recibe una revisión sin afirmaciones.
    def parse(**kwargs):
        if kwargs["text_format"] is RetrievalAssertionReview:
            return SimpleNamespace(output_parsed=RetrievalAssertionReview(assertions=[]))
        return SimpleNamespace(output_parsed=generation)
    service.client = Mock(responses=Mock(parse=Mock(side_effect=parse)))
    return service


def synthesis_call(service):
    """Argumentos de la llamada de síntesis (no la del revisor)."""
    return next(call.kwargs for call in service.client.responses.parse.call_args_list
                if call.kwargs["text_format"] is SynthesisGeneration)


def step(step_id, tool, result, domain="demo"):
    return {"step_id": step_id, "tool": tool, "domain": domain, "query": None,
            "depends_on": [], "status": "success", "result": result, "error": None}


def summaries(serialized):
    evidence = json.loads(serialized)
    return {item["step_id"]: item["result_summary"] for item in evidence if item.get("result_summary")}


class ResultSizeTests(unittest.TestCase):
    # ---------------- SQL: ejecutor y servicio ----------------
    def test_sql_complete_result_declares_total(self):
        result = run_sql([(i,) for i in range(2)], max_rows=3)
        self.assertEqual((result["returned_row_count"], result["total_row_count"], result["truncated"]), (2, 2, False))
        self.assertEqual(result["row_count"], 2)

    def test_sql_truncated_result_never_infers_total(self):
        result = run_sql([(i,) for i in range(5)], max_rows=3)
        self.assertEqual((result["returned_row_count"], result["truncated"]), (3, True))
        self.assertIsNone(result["total_row_count"])

    def test_sql_empty_result_is_complete_zero(self):
        result = run_sql([], max_rows=3)
        self.assertEqual((result["returned_row_count"], result["total_row_count"], result["truncated"]), (0, 0, False))

    def test_sql_service_transmits_size_fields(self):
        result = sql_service_result([(i,) for i in range(5)], max_rows=3)
        self.assertEqual((result["row_count"], result["returned_row_count"], result["total_row_count"], result["truncated"]),
                         (3, 3, None, True))

    # ---------------- Monday ----------------
    def test_monday_text_search_keeps_total_when_limited(self):
        result = monday_text_result(total=12, top_k=5)
        self.assertEqual((result["count"], result["returned_count"], len(result["items"]), result["truncated"]),
                         (12, 5, 5, True))

    def test_monday_text_search_complete_and_empty(self):
        complete = monday_text_result(total=3, top_k=5)
        self.assertEqual((complete["count"], complete["returned_count"], complete["truncated"]), (3, 3, False))
        service = MondayService.__new__(MondayService)
        service.get_all_items = Mock(return_value=monday_items(4))
        empty = service.search(query="inexistente", project="demo", top_k=5, board_id="10")
        self.assertEqual((empty["count"], empty["returned_count"], empty["truncated"]), (0, 0, False))

    def test_monday_structured_filters_return_every_match(self):
        result = monday_filtered_result(matching=7, other=4)
        self.assertEqual((result["count"], result["returned_count"], len(result["items"]), result["truncated"]),
                         (7, 7, 7, False))
        empty = monday_filtered_result(matching=0, other=4)
        self.assertEqual((empty["count"], empty["returned_count"], empty["items"], empty["truncated"]), (0, 0, [], False))

    def test_confirmed_monday_execution_transmits_size_fields(self):
        filtered = monday_filtered_result(matching=2, other=1)
        service = Mock(get_project_metadata=Mock(return_value={"board_id": "10", "columns": [
            {"id": "estado", "type": "status", "labels": [{"id": "1", "name": "Hecho"}]}]}),
            search_by_column_filters=Mock(return_value=filtered))
        with patch.object(confirmed_module, "MondayService", return_value=service), \
             patch.object(confirmed_module, "build_confirmed_monday_filters",
                          return_value=[{"column_id": "estado", "label_ids": ["1"]}]):
            result = confirmed_module.execute_confirmed_monday_query({
                "status": "confirmed", "project": "demo", "board_id": "10",
                "query_plan": {}, "confirmed_selection": {},
            })
        self.assertEqual((result["count"], result["returned_count"], result["truncated"]), (2, 2, False))

    # ---------------- Contrato común ----------------
    def test_contract_never_derives_unknown_total(self):
        self.assertEqual(result_size("sql_query", {"rows": [{}] * 3, "truncated": True}), {
            "measures": "result_rows", "unit": "filas del resultado", "returned_count": 3,
            "total_count": None, "total_known": False, "truncated": True, "metadata_consistent": True})
        # Resultado sin declaración de completitud: total y truncamiento desconocidos.
        self.assertEqual(result_size("monday_search", {"items": [{}] * 3}), {
            "measures": "population_matches", "unit": "elementos", "returned_count": 3,
            "total_count": None, "total_known": False, "truncated": None, "metadata_consistent": True})
        # Resultados simulados anteriores (sin campos nuevos) siguen siendo completos.
        self.assertEqual(result_size("sql_query", {"rows": [{}] * 2, "row_count": 2, "truncated": False})["total_count"], 2)
        self.assertIsNone(result_size("sql_query", {"status": "not_answerable", "rows": []}))

    # ---------------- Punto 5: metadatos contradictorios ----------------
    def test_contradictory_metadata_is_never_an_accredited_total(self):
        cases = {
            "count_menor_completo": {"items": [{}] * 5, "count": 3, "truncated": False},
            "count_menor_parcial": {"items": [{}] * 5, "count": 3, "truncated": True},
            "count_menor_sin_declarar": {"items": [{}] * 5, "count": 3},
            "count_mayor_completo": {"items": [{}] * 5, "count": 9, "truncated": False},
            "count_igual_parcial": {"items": [{}] * 5, "count": 5, "truncated": True},
            "vacio_con_count": {"items": [], "count": 4, "truncated": False},
            "count_negativo": {"items": [{}] * 2, "count": -1},
            "count_texto": {"items": [{}] * 2, "count": "2"},
            "count_booleano": {"items": [{}], "count": True},
            "truncated_no_booleano": {"items": [{}] * 2, "count": 2, "truncated": "no"},
        }
        # truncated solo admite True, False o None por identidad.
        for value in (0, 1, 0.0, 1.0, "true", "false", "", [], {}):
            for extra in ({}, {"count": 2}):
                cases[f"truncated={value!r}{'+count' if extra else ''}"] = {
                    "items": [{}] * 2, "truncated": value, **extra}
        for name, data in cases.items():
            with self.subTest(case=name):
                size = result_size("monday_search", data)
                self.assertFalse(size["metadata_consistent"])
                self.assertIsNone(size["total_count"])
                self.assertFalse(size["total_known"])
                self.assertIsNone(size["truncated"])
                self.assertEqual(size["returned_count"], len(data["items"]))
        # Combinaciones coherentes siguen acreditándose.
        self.assertEqual(result_size("monday_search", {"items": [{}] * 5, "count": 9, "truncated": True})["total_count"], 9)
        self.assertEqual(result_size("monday_search", {"items": [{}] * 5, "count": 9})["truncated"], True)
        self.assertEqual(result_size("monday_search", {"items": [{}] * 5, "count": 5})["truncated"], False)

    # ---------------- Vacíos: la completitud la declara el productor ----------------
    def test_empty_results_follow_producer_declaration(self):
        expected = {
            "declarado_completo_count": ({"items": [], "count": 0}, (0, False, True)),
            "declarado_completo_flag": ({"items": [], "truncated": False}, (0, False, True)),
            # Sin metadatos, un vacío no se considera completo.
            "sin_metadatos": ({"items": []}, (None, None, True)),
            # Un vacío parcial es coherente: el límite pudo excluir todo.
            "parcial_con_total": ({"items": [], "count": 4}, (4, True, True)),
            "parcial_declarado": ({"items": [], "truncated": True}, (None, True, True)),
            "parcial_declarado_con_total": ({"items": [], "count": 4, "truncated": True}, (4, True, True)),
        }
        for name, (data, triple) in expected.items():
            with self.subTest(case=name):
                size = result_size("monday_search", data)
                self.assertEqual((size["total_count"], size["truncated"], size["metadata_consistent"]), triple)
        self.assertIsNone(result_size("sql_query", {"rows": []})["truncated"])
        self.assertIn("no se pudo confirmar que el resultado esté completo",
                      append_scope("R.", {"s": step("s", "sql_query", {"rows": []})}))
        # Los productores reales sí declaran el vacío completo.
        for name, data in {
            "sql": sql_service_result([], 3),
            "monday_texto": monday_text_result(0, 5),
            "monday_filtros": monday_filtered_result(0, 2),
        }.items():
            with self.subTest(producer=name):
                tool = "sql_query" if name == "sql" else "monday_search"
                size = result_size(tool, data)
                self.assertEqual((size["total_count"], size["truncated"], size["metadata_consistent"]), (0, False, True))
                self.assertNotIn("Resultados limitados", append_scope("R.", {"s": step("s", tool, data)}))

    # ---------------- Límites admitidos por los productores ----------------
    def test_producers_reject_non_positive_limits_before_executing(self):
        for top_k in (0, -1, True, False, 2.5, "5", None):
            with self.subTest(top_k=top_k):
                service = MondayService.__new__(MondayService)
                service.get_all_items = Mock(return_value=monday_items(4))
                with self.assertRaisesRegex(ValueError, "top_k debe ser un entero positivo"):
                    service.search(query="integracion", project="demo", top_k=top_k, board_id="10")
                service.get_all_items.assert_not_called()
        for max_rows in (0, -1, True, False, 1.5, "3", None):
            with self.subTest(max_rows=max_rows):
                connect, validate = Mock(), Mock(return_value={"tables_used": []})
                with patch.object(executor_module, "get_connection", connect), \
                     patch.object(executor_module, "validate_sql", validate), \
                     self.assertRaisesRegex(ValueError, "max_rows debe ser un entero positivo"):
                    executor_module.execute_read_only_sql(LISTING_SQL, "demo", max_rows=max_rows)
                connect.assert_not_called()
                validate.assert_not_called()
        # El límite mínimo admitido sigue funcionando.
        self.assertEqual(monday_text_result(total=3, top_k=1)["returned_count"], 1)
        self.assertEqual(run_sql([(1,), (2,)], max_rows=1)["truncated"], True)

    def test_contradictory_metadata_reaches_synthesis_conservatively(self):
        step_results = {
            "menor": step("menor", "monday_search", {"items": monday_items(5), "count": 3, "truncated": False}),
            "mayor": step("mayor", "monday_search", {"items": monday_items(5), "count": 9, "truncated": False}),
            "vacio": step("vacio", "monday_search", {"items": [], "count": 4, "truncated": False}),
        }
        serialized, _ = synthesis_service()._build_evidence(step_results)
        found = summaries(serialized)
        for step_id in step_results:
            with self.subTest(step_id=step_id):
                self.assertEqual((found[step_id]["total_count"], found[step_id]["truncated"],
                                  found[step_id]["metadata_consistent"]), (None, None, False))
        # El dato público del resultado vacío no repite el count incoherente.
        empty = [item for item in json.loads(serialized)
                 if item.get("step_id") == "vacio" and item.get("empty_result")][0]
        self.assertEqual(empty["data"], {"items": [], "count": None})
        answer = append_scope("Respuesta.", step_results)
        self.assertEqual(answer.count("sus datos de tamaño son incoherentes"), 3)
        for wrong in ("de 3 elementos", "de 9 elementos", "de 4 elementos"):
            self.assertNotIn(wrong, answer)

    # ---------------- Punto 1: LIMIT explícito en SQL ----------------
    def test_sql_limit_is_complete_result_not_population_total(self):
        cursors = []
        limited_sql = LISTING_SQL + " ORDER BY record_id LIMIT 3"
        result = sql_service_result([(1,), (2,), (3,)], max_rows=100, sql=limited_sql, cursors=cursors)
        # Solo se ejecuta el SQL generado: no se añade un COUNT adicional.
        executed = [s for s in cursors[0].statements if not s.startswith("SET ")]
        self.assertEqual(executed, [limited_sql])
        self.assertNotIn("count(", " ".join(cursors[0].statements).lower())
        size = result_size("sql_query", result)
        self.assertEqual((size["measures"], size["returned_count"], size["total_count"], size["truncated"]),
                         ("result_rows", 3, 3, False))
        service = synthesis_service(used=["step_1_sql"])
        answer = service.synthesize(question="Pregunta", step_results={
            "step_1": step("step_1", "sql_query", result)}).answer
        call = synthesis_call(service)
        self.assertIn('"measures": "result_rows"', call["input"])
        for rule in ("Con measures=result_rows, total_count son filas del resultado del SQL",
                     "truncated=false\n  solo indica que ese resultado llegó completo",
                     "No lo presentes como el total\n  de registros que cumplen los criterios"):
            self.assertIn(rule, call["instructions"])
        # Un resultado completo de la herramienta no recibe aviso de límite.
        self.assertNotIn("Resultados limitados", answer)

    # ---------------- Punto 2: resultado indeterminado ----------------
    def test_undetermined_completeness_is_never_presented_as_complete(self):
        # Opción A: el backend redacta la completitud; el modelo no la afirma.
        self.assertIn("Los hechos de recuperación de Monday y PostgreSQL, y su efecto en la", SYNTHESIS_SYSTEM_PROMPT)
        step_results = {"step_1": step("step_1", "monday_search", {"items": monday_items(3)})}
        serialized, _ = synthesis_service()._build_evidence(step_results)
        self.assertEqual(summaries(serialized)["step_1"]["truncated"], None)
        answer = append_scope("Respuesta.", step_results)
        self.assertIn("la herramienta recuperó 3 elementos; no se pudo confirmar que el resultado esté completo",
                      answer)

    # ---------------- Punto 3: síntesis parcial ----------------
    def test_partial_synthesis_keeps_limit_and_pending_notices(self):
        orchestrator = OrchestratorService.__new__(OrchestratorService)
        monday = MondayService.__new__(MondayService)
        monday.get_all_items = Mock(return_value=monday_items(9))
        orchestrator.monday_service = monday
        orchestrator.sql_service = Mock(ask=Mock(side_effect=RuntimeError("fallo simulado")))
        orchestrator.synthesis_service = synthesis_service(answer="Parcial.", used=["step_1_monday_1"])
        plan = QueryPlan(reasoning="prueba", status="ready", steps=[
            PlanStep(step_id="step_1", tool="monday_search", domain="demo", query="integracion"),
            PlanStep(step_id="step_2", tool="sql_query", domain="demo", query="Listado de registros"),
        ])
        result = orchestrator._execute_validated_plan(
            question="Pregunta", plan=plan, catalog={"demo": {"monday": {"board_id": "10"}}},
            validation={"valid": True}, monday_contexts={}, start_time=time.perf_counter(),
        )
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["error"]["type"], "partial_tool_failure")
        self.assertFalse(result["evidence_sufficient"])
        answer = result["answer"]
        self.assertIn("**Resultados limitados o no confirmados**", answer)
        self.assertIn("la herramienta recuperó 5 de 9 elementos", answer)
        self.assertIn("**Información pendiente**", answer)
        self.assertIn("**PostgreSQL · Proyecto: demo**", answer)
        # El aviso de límite precede al de información pendiente y ambos se conservan.
        self.assertLess(answer.index("Resultados limitados"), answer.index("Información pendiente"))
        sent = synthesis_call(orchestrator.synthesis_service)["input"]
        self.assertIn('"total_count": 9', sent)
        self.assertNotIn("step_2_sql", sent)

    # ---------------- Diagnóstico de tamaño en el log ----------------
    def test_size_log_matches_summary_sent_to_synthesis(self):
        sentinel = "VALOR_DE_FILA_NO_REGISTRABLE"
        step_results = {
            "monday_limited": step("monday_limited", "monday_search", monday_text_result(12, 5)),
            "monday_empty": step("monday_empty", "monday_search", monday_text_result(0, 5)),
            "monday_filters": step("monday_filters", "monday_search", monday_filtered_result(3, 1)),
            "monday_incoherente": step("monday_incoherente", "monday_search",
                                       {"items": monday_items(5), "count": 3, "truncated": False}),
            "sql_limited": step("sql_limited", "sql_query",
                                sql_service_result([(sentinel,)] * 5, 3)),
            "sql_complete": step("sql_complete", "sql_query", sql_service_result([(sentinel,)], 3)),
            "sql_empty": step("sql_empty", "sql_query", sql_service_result([], 3)),
            # Sin resumen de tamaño: no deben registrar entrada.
            "sql_no_respondible": step("sql_no_respondible", "sql_query",
                                       {"status": "not_answerable", "rows": []}),
            "rag": step("rag", "rag_search", [{"chunk_id": "c1", "text": sentinel}]),
            "fallido": {**step("fallido", "sql_query", None), "status": "failed",
                        "error": {"type": "tool_execution_error"}},
        }
        service = synthesis_service(used=["monday_limited_monday_1"])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            service.synthesize(question="Pregunta", step_results=step_results)
        lines = [line for line in output.getvalue().splitlines() if line.startswith("[RESULT SIZE] ")]
        logged = [json.loads(line.split("[RESULT SIZE] ", 1)[1]) for line in lines]
        # Una sola entrada por resultado con resumen de tamaño.
        expected_ids = ["monday_limited", "monday_empty", "monday_filters", "monday_incoherente",
                        "sql_limited", "sql_complete", "sql_empty"]
        self.assertEqual([entry["step_id"] for entry in logged], expected_ids)
        sent = synthesis_call(service)["input"]
        evidence = json.loads(sent.split("EVIDENCIA RECUPERADA POR EL SISTEMA:", 1)[1]
                              .split("Genera una respuesta final", 1)[0])
        sent_summaries = {item["step_id"]: item["result_summary"] for item in evidence
                          if item.get("result_summary")}
        required = {"measures", "returned_count", "total_count", "total_known",
                    "truncated", "metadata_consistent"}
        for entry in logged:
            with self.subTest(step_id=entry["step_id"]):
                self.assertEqual(set(entry), {"step_id", "tool", "domain", "result_summary"})
                source = step_results[entry["step_id"]]
                self.assertEqual((entry["tool"], entry["domain"]), (source["tool"], source["domain"]))
                self.assertTrue(required <= set(entry["result_summary"]))
                # El log representa exactamente el resumen enviado a síntesis.
                self.assertEqual(entry["result_summary"], sent_summaries[entry["step_id"]])
        by_id = {entry["step_id"]: entry["result_summary"] for entry in logged}
        self.assertEqual((by_id["monday_empty"]["returned_count"], by_id["monday_empty"]["total_count"],
                          by_id["monday_empty"]["truncated"]), (0, 0, False))
        self.assertEqual((by_id["sql_empty"]["returned_count"], by_id["sql_empty"]["total_count"],
                          by_id["sql_empty"]["truncated"]), (0, 0, False))
        self.assertFalse(by_id["monday_incoherente"]["metadata_consistent"])
        # Sin filas, documentos ni contenido de los elementos.
        log_text = "\n".join(lines)
        for forbidden in (sentinel, "integracion modulo", "Elemento", '"rows":', '"items":',
                          '"chunk_id"', '"text"', "generated_sql"):
            self.assertNotIn(forbidden, log_text)

    # ---------------- Punto 4: el aviso describe lo recuperado ----------------
    def test_notice_describes_tool_result_not_answer_content(self):
        step_results = {
            "step_1": step("step_1", "monday_search", monday_text_result(12, 5)),
            "step_2": step("step_2", "sql_query", sql_service_result([(i,) for i in range(5)], 3)),
        }
        answer = append_scope("Solo menciono dos elementos.", step_results)
        self.assertIn("la herramienta recuperó 5 de 12 elementos.", answer)
        self.assertIn("la herramienta recuperó solo las primeras 3 filas del resultado; el total no se calculó.",
                      answer)
        self.assertNotIn("se muestran", answer)

    # ---------------- Evidencia enviada a síntesis ----------------
    def test_synthesis_evidence_carries_size_for_each_case(self):
        step_results = {
            "monday_limited": step("monday_limited", "monday_search", monday_text_result(12, 5)),
            "monday_empty": step("monday_empty", "monday_search", monday_filtered_result(0, 3)),
            "monday_filters": step("monday_filters", "monday_search", monday_filtered_result(4, 1)),
            "sql_limited": step("sql_limited", "sql_query", sql_service_result([(i,) for i in range(5)], 3)),
            "sql_complete": step("sql_complete", "sql_query", sql_service_result([(1,), (2,)], 3)),
            "sql_empty": step("sql_empty", "sql_query", sql_service_result([], 3)),
        }
        serialized, _ = synthesis_service()._build_evidence(step_results)
        found = summaries(serialized)
        expect = {
            "monday_limited": (5, 12, True), "monday_empty": (0, 0, False), "monday_filters": (4, 4, False),
            "sql_limited": (3, None, True), "sql_complete": (2, 2, False), "sql_empty": (0, 0, False),
        }
        for step_id, (returned, total, truncated) in expect.items():
            with self.subTest(step_id=step_id):
                summary = found[step_id]
                self.assertEqual((summary["returned_count"], summary["total_count"], summary["truncated"]),
                                 (returned, total, truncated))
                self.assertEqual(summary["total_known"], total is not None)
        # Ningún resumen de Monday usa la cantidad devuelta como total.
        self.assertNotIn("total_matching_items", serialized)

    def test_synthesis_prompt_and_answer_mark_limited_results(self):
        step_results = {
            "step_1": step("step_1", "monday_search", monday_text_result(12, 5)),
            "step_2": step("step_2", "sql_query", sql_service_result([(i,) for i in range(5)], 3)),
            "step_3": step("step_3", "sql_query", sql_service_result([(1,)], 3)),
        }
        service = synthesis_service(used=["step_1_monday_1", "step_2_sql", "step_3_sql"])
        result = service.synthesize(question="Pregunta", step_results=step_results)
        call = synthesis_call(service)
        self.assertIn("TAMAÑO DE LOS RESULTADOS", call["instructions"])
        self.assertIn('"total_count": 12', call["input"])
        self.assertIn("**Resultados limitados o no confirmados**", result.answer)
        self.assertIn("la herramienta recuperó 5 de 12 elementos", result.answer)
        self.assertIn("la herramienta recuperó solo las primeras 3 filas del resultado; el total no se calculó",
                      result.answer)
        # El resultado SQL completo no recibe aviso.
        self.assertEqual(result.answer.count("PostgreSQL · demo"), 1)

    def test_complete_and_empty_results_add_no_limit_notice(self):
        step_results = {
            "step_1": step("step_1", "monday_search", monday_filtered_result(0, 2)),
            "step_2": step("step_2", "sql_query", sql_service_result([], 3)),
            "step_3": step("step_3", "sql_query", sql_service_result([(1,), (2,)], 3)),
        }
        answer = append_scope("Respuesta.", step_results)
        self.assertNotIn("Resultados limitados", answer)

    # ---------------- Recorrido completo por el orquestador ----------------
    def test_orchestrator_transmits_tool_sizes_to_synthesis(self):
        orchestrator = OrchestratorService.__new__(OrchestratorService)
        monday = MondayService.__new__(MondayService)
        monday.get_all_items = Mock(return_value=monday_items(9))
        orchestrator.monday_service = monday
        sql = SQLService.__new__(SQLService)
        sql.text_to_sql = Mock(generate=Mock(return_value=SimpleNamespace(
            answerable=True, sql="SELECT record_id FROM ops.records", structured_query=None,
            tables_used=["ops.records"], explanation="Listado.")))
        sql._execute_checked = lambda **kwargs: run_sql([(i,) for i in range(4)], max_rows=3)
        orchestrator.sql_service = sql
        orchestrator.synthesis_service = synthesis_service(used=["step_1_monday_1", "step_2_sql"])
        plan = QueryPlan(reasoning="prueba", status="ready", steps=[
            PlanStep(step_id="step_1", tool="monday_search", domain="demo", query="integracion"),
            PlanStep(step_id="step_2", tool="sql_query", domain="demo", query="Listado de registros"),
        ])
        catalog = {"demo": {"monday": {"board_id": "10"}}}
        result = orchestrator._execute_validated_plan(
            question="Pregunta", plan=plan, catalog=catalog, validation={"valid": True},
            monday_contexts={}, start_time=time.perf_counter(),
        )
        self.assertEqual(result["status"], "success")
        sent = synthesis_call(orchestrator.synthesis_service)["input"]
        evidence = json.loads(sent.split("EVIDENCIA RECUPERADA POR EL SISTEMA:", 1)[1]
                              .split("Genera una respuesta final", 1)[0])
        found = {item["step_id"]: item["result_summary"] for item in evidence if item.get("result_summary")}
        self.assertEqual((found["step_1"]["returned_count"], found["step_1"]["total_count"]), (5, 9))
        self.assertEqual((found["step_2"]["returned_count"], found["step_2"]["total_count"],
                          found["step_2"]["truncated"]), (3, None, True))
        self.assertIn("la herramienta recuperó 5 de 9 elementos", result["answer"])
        self.assertIn("la herramienta recuperó solo las primeras 3 filas del resultado; el total no se calculó",
                      result["answer"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
