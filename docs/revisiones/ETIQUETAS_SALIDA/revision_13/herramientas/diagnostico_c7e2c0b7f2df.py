"""Diagnóstico local de la ejecución real c7e2c0b7f2df (E6 tras publicar la v6).

Sin LLM: los revisores son Mock con la salida registrada. Las secciones 2 y 4
ejecutan SQL en PostgreSQL en solo lectura (sesión READ ONLY, rollback; el
candidato real se ejecuta con execute_read_only_sql). Uso, desde prototype/:

  ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script> <salida.json>

1. Evidencias rechazadas: qué validación rechaza cada cita.
2. Falso positivo semántico: el predicado del candidato frente a la referencia
   v6 sobre la matriz aprobada (dos zonas de sesión).
3. Recorrido de reparación: qué defectos recibió la única reparación.
4. Datos actuales: candidato real frente a la referencia v6.
"""
import contextlib
import importlib.util
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, '.')
import backend.app.services.sql_semantic_validator_service as vm  # noqa: E402
from backend.app.repositories.vector_repository import get_connection  # noqa: E402
from backend.app.services.sql_executor import execute_read_only_sql  # noqa: E402
from backend.app.services.structured_sql_service import evidence_texts, has_documentary_quote  # noqa: E402

spec = importlib.util.spec_from_file_location(
    'referencia_v6', 'docs/revisiones/ETIQUETAS_SALIDA/revision_12/referencia_v6/referencia_sla_v6_lectura.py')
ref = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ref)

R10 = json.loads(Path('docs/revisiones/ETIQUETAS_SALIDA/revision_10/herramientas/registro_16d17b837188.json')
                 .read_text(encoding='utf-8'))
SCHEMA, QUESTION = R10['schema'], R10['question']
INDEX = json.loads(Path('docs/revisiones/ETIQUETAS_SALIDA/revision_12/publicacion_sla/indice.json')
                   .read_text(encoding='utf-8'))['chunk_texts']
# Los tres fragmentos v6 recuperados (mismo texto que en el registro de la ejecución).
DEPENDENCY = json.dumps([{"step_id": "step_1", "tool": "rag_search", "status": "success", "result": [
    {"chunk_id": key, "text": INDEX[key]} for key in
    ('confluence_524330_0000', 'confluence_524330_0001', 'confluence_524330_0002')]}], ensure_ascii=False)
SCOPE = {"scope_id": "cobalto_support_cases_sla_by_agent", "domain": "cobalto", "entity": "support.cases",
         "criteria": {
             "population": {"statement": "Casos de soporte de Cobalto.", "origin": "user",
                            "evidence_quote": "casos de prioridad HIGH han incumplido su SLA por cada agente asignado"},
             "priority": {"statement": "Casos con prioridad HIGH.", "origin": "user",
                          "evidence_quote": "casos de prioridad HIGH"},
             "sla_rule": {"statement": "Casos que han incumplido su SLA documentado de Cobalto.",
                          "origin": "documentation", "evidence_quote": "han incumplido su SLA"}}}
PREDICATE = [{"key": "sla_rule", "mode": "selection", "document_quotes": [
    "El SLA depende de la prioridad asignada al caso.", "Prioridad: HIGH", "SLA objetivo: 8 horas",
    "El SLA objetivo aplicable a cada prioridad corresponde a la tabla de niveles de servicio de esta página."],
    "applicability_columns": ["support.cases.priority"], "selection_criterion_keys": ["priority"]}]

FORMULA = ("  AND (\n    CASE\n      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM "
           "(CURRENT_TIMESTAMP - c.created_at)) / 3600.0\n      WHEN c.status = 'CLOSED' AND c.closed_at IS NOT NULL "
           "THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0\n      ELSE NULL\n    END\n  ) > 8\n")
BODY = ("  COUNT(*) AS case_count\nFROM support.cases c\nLEFT JOIN support.agents a\n  ON a.agent_id = "
        "c.assigned_agent_id\nWHERE c.priority = 'HIGH'\n  AND c.status IN ('OPEN', 'IN_PROGRESS', 'CLOSED')\n"
        + FORMULA + "GROUP BY c.assigned_agent_id, a.agent_name\n")
LABEL = "SELECT\n  CASE\n    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'\n    ELSE a.agent_name\n  END AS "
CAND_1 = LABEL + "agent_name,\n" + BODY + "ORDER BY agent_name;"
CAND_2 = LABEL + "agent_name_label,\n" + BODY + "ORDER BY a.agent_name ASC NULLS FIRST;"
LOGGED_IDS = {'candidate_1': 'sql-94e38146ec703f2e', 'candidate_2': 'sql-b75de2375d6aef45'}

CASE_CODE = ("CASE\n      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - "
             "c.created_at)) / 3600.0\n      WHEN c.status = 'CLOSED' AND c.closed_at IS NOT NULL THEN EXTRACT(EPOCH "
             "FROM (c.closed_at - c.created_at)) / 3600.0\n      ELSE NULL\n    END\n  ) > 8")
WHEN_CODE = ("WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at)) / "
             "3600.0\n      WHEN c.status = 'CLOSED' AND c.closed_at IS NOT NULL THEN EXTRACT(EPOCH FROM (c.closed_at "
             "- c.created_at)) / 3600.0")
APPLICABILITY_CODE = "WHERE c.priority = 'HIGH'\n  AND (\n    " + CASE_CODE  # omite la línea 11 (estado)
MISSING_QUOTE = ("Para casos abiertos ( OPEN o IN_PROGRESS ) son necesarias la fecha de creación y el instante de "
                 "referencia.")
INCONSISTENT_QUOTES = [
    "Si faltan las fechas necesarias o son inconsistentes, no puede determinarse el cumplimiento del SLA de ese caso.",
    "Tratamiento de las fechas. Las fechas ausentes o inconsistentes no se corrigen ni se sustituyen para calcular el SLA.",
    "Un caso cuyo cumplimiento no puede determinarse no se cuenta como incumplido ni como cumplido: queda fuera de "
    "ambos recuentos."]


def refs(sql, start, end, code):
    return [{"candidate_id": vm.sql_candidate(sql)['sql_candidate_id'], "line_from": start, "line_to": end,
             "code": code}]


def operation_review(sql):
    """Salida registrada del revisor de operación (sin los errores que añade el backend)."""
    def formula(aspect, quotes, lines):
        return {"aspect": aspect, "assessment": "verified", "reason": "registrada", "claim": None,
                "document_quotes": quotes, "sql_lines": lines}
    return {"valid": True, "errors": [], "issues": [], "grouping_kind": "entity",
            "entity_grouping_checks": [{"entity": "support.agents",
                                        "identity_columns": ["support.cases.assigned_agent_id"],
                                        "identity_sql_lines": refs(sql, 19, 19, "GROUP BY c.assigned_agent_id, a.agent_name")
                                        + refs(sql, 8, 9, "LEFT JOIN support.agents a\n  ON a.agent_id = c.assigned_agent_id"),
                                        "preserved": True, "reason": "registrada"}],
            "documentary_applicability_checks": [{
                "key": "sla_rule", "valid": True, "reason": "registrada", "mode": "selection",
                "document_quotes": PREDICATE[0]['document_quotes'],
                "sql_lines": refs(sql, 10, 18, APPLICABILITY_CODE),
                "applicability_columns": ["support.cases.priority"], "selection_criterion_keys": ["priority"],
                "formula_checks": [
                    formula("branches", [
                        "El SLA mide el tiempo transcurrido desde la creación del caso hasta su cierre, en horas corridas.",
                        "Para casos abiertos ( OPEN o IN_PROGRESS ), el tiempo transcurrido se calcula desde la fecha de "
                        "creación hasta la fecha y hora actual de la consulta.",
                        "Para casos cerrados ( CLOSED ), se calcula desde la fecha de creación hasta la fecha de cierre.",
                        "Un caso incumple el SLA cuando el tiempo transcurrido es estrictamente mayor al SLA objetivo de "
                        "su prioridad.",
                        "Estados sin regla de cálculo. Los casos RESOLVED, los de cualquier otro estado no indicado en "
                        "esta sección y los que no tienen estado no tienen una regla de cálculo del SLA definida.",
                        "Casos indeterminados. Un caso cuyo cumplimiento no puede determinarse no se cuenta como "
                        "incumplido ni como cumplido: queda fuera de ambos recuentos."], refs(sql, 13, 18, CASE_CODE)),
                    formula("default_behavior", INCONSISTENT_QUOTES, refs(sql, 16, 18, "ELSE NULL\n    END\n  ) > 8")),
                    formula("missing_data", [INCONSISTENT_QUOTES[0], MISSING_QUOTE,
                                             "Para casos cerrados ( CLOSED ) son necesarias la fecha de creación y la "
                                             "fecha de cierre."], refs(sql, 14, 15, WHEN_CODE)),
                    formula("inconsistent_data", INCONSISTENT_QUOTES, refs(sql, 13, 18, CASE_CODE))]}]}


def criteria_review(sql):
    return {"checks": [
        {"key": "population", "covered": True, "reason": "registrada", "sql_lines": refs(
            sql, 7, 11, "FROM support.cases c\nLEFT JOIN support.agents a\n  ON a.agent_id = c.assigned_agent_id\n"
                        "WHERE c.priority = 'HIGH'\n  AND c.status IN ('OPEN', 'IN_PROGRESS', 'CLOSED')")},
        {"key": "priority", "covered": True, "reason": "registrada", "sql_lines": refs(sql, 10, 10, "WHERE c.priority = 'HIGH'")},
        {"key": "sla_rule", "covered": True, "reason": "registrada", "sql_lines": refs(sql, 12, 18, "AND (\n    " + CASE_CODE)}]}


def reviewer(replies, calls):
    def parse(**kwargs):
        calls.append(kwargs['text_format'].__name__)
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(replies.pop(0)))
    return SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=mock.Mock(side_effect=parse))))


def step_question():
    return QUESTION + "\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\nx\n" + json.dumps(SCOPE, ensure_ascii=False)


def run_semantics(sql, replies):
    calls, error = [], None
    with mock.patch.object(vm, 'build_sql_context', lambda domain: 'esquema en texto'), \
            mock.patch.object(vm, 'get_domain_schema', lambda domain: json.loads(json.dumps(SCHEMA))), \
            contextlib.redirect_stdout(io.StringIO()):
        try:
            vm.validate_sql_semantics(reviewer(list(replies), calls), step_question(), 'cobalto', sql, DEPENDENCY,
                                      documentary_predicate_reviews=PREDICATE)
        except ValueError as exc:
            error = str(exc)
    return calls, error


def section_1():
    texts = evidence_texts(SCOPE, DEPENDENCY)
    candidate_ref = vm.SQLLineRef(**refs(CAND_2, 10, 18, APPLICABILITY_CODE)[0])
    with_line_11 = vm.SQLLineRef(**refs(CAND_2, 10, 18, APPLICABILITY_CODE.replace(
        "WHERE c.priority = 'HIGH'\n", "WHERE c.priority = 'HIGH'\n  AND c.status IN ('OPEN', 'IN_PROGRESS', 'CLOSED')\n"))[0])
    published = ("Para un caso abierto ( OPEN o IN_PROGRESS ) son necesarias la fecha de creación y el instante de "
                 "referencia.")
    calls, error = run_semantics(CAND_2, [criteria_review(CAND_2), operation_review(CAND_2)])
    return {
        'applicability_sql_ref': {
            'validation': 'resolve_sql_refs (code ejecutable contiguo dentro de las líneas citadas)',
            'error': vm.resolve_sql_refs([candidate_ref], CAND_2)[1],
            'diagnostic_only_with_line_11': vm.resolve_sql_refs([with_line_11], CAND_2)[1],
            'documentary_quotes_literal': [has_documentary_quote(q, texts) for q in PREDICATE[0]['document_quotes']],
        },
        'missing_data_quote': {
            'validation': 'has_documentary_quote (política DOCUMENT de literal_quote_service)',
            'quote_literal': has_documentary_quote(MISSING_QUOTE, texts),
            'published_sentence_literal': has_documentary_quote(published, texts),
            'other_quotes_literal': [has_documentary_quote(q, texts) for q in (
                INCONSISTENT_QUOTES[0], "Para casos cerrados ( CLOSED ) son necesarias la fecha de creación y la "
                                        "fecha de cierre.")],
            'sql_ref_error': vm.resolve_sql_refs([vm.SQLLineRef(**refs(CAND_2, 14, 15, WHEN_CODE)[0])], CAND_2)[1],
        },
        'production_path_candidate_2': {'model_calls': calls, 'error': error},
    }


def candidate_predicate(sql, t_ref):
    where = sql.split('\nWHERE ', 1)[1].split('\nGROUP BY', 1)[0]
    return where.replace('CURRENT_TIMESTAMP', f"'{t_ref}'::timestamptz")


def section_2():
    source = ("SELECT m.*, 'HIGH'::text AS priority FROM (" + ref.matrix_source() + ") AS m")
    predicate = candidate_predicate(CAND_2, ref.T)
    out = {}
    connection = get_connection()
    connection.read_only = True
    try:
        with connection.cursor() as cursor:
            for zone in ('UTC', 'America/Lima'):
                cursor.execute(f"SET LOCAL TimeZone = '{zone}'")
                cursor.execute(f"SELECT c.case_id, ({predicate}) FROM ({source}) AS c ORDER BY c.case_id")
                candidate = dict(cursor.fetchall())
                cursor.execute(ref.CLASSIFY.format(source=ref.matrix_source()), {'t_ref': ref.T})
                columns = [d.name for d in cursor.description]
                reference = {row[columns.index('case_id')]: row[columns.index('outcome')] for row in cursor.fetchall()}
                rows = []
                for index, (name, status, created, closed, expected) in enumerate(ref.MATRIX):
                    counted = candidate[index] is True
                    rows.append({'id': name, 'status': status, 'created_at': created, 'closed_at': closed,
                                 'reference': reference[index], 'candidate_counts_as_breached': counted,
                                 'agrees': counted == (reference[index] == 'breached')})
                out[zone] = {'disagreements': [r for r in rows if not r['agrees']], 'rows': rows}
        connection.rollback()
    finally:
        connection.close()
    return {'t_ref': ref.T, 'utc': out['UTC'], 'lima_disagreements': out['America/Lima']['disagreements']}


def section_3():
    calls, error = run_semantics(CAND_1, [criteria_review(CAND_1)])
    return {'candidate_1_model_calls': calls, 'operation_review_ran': 'AuthorizedDocumentaryOperationReview' in calls,
            'repair_request_error': error}


def section_4():
    with contextlib.redirect_stdout(io.StringIO()):
        result = execute_read_only_sql(sql=CAND_2, domain='cobalto')
    reference = json.loads(Path('docs/revisiones/ETIQUETAS_SALIDA/revision_12/referencia_v6/datos_actuales.json')
                           .read_text(encoding='utf-8'))
    return {'candidate_rows': result['rows'], 'candidate_total': sum(row['case_count'] for row in result['rows']),
            'reference_v6_total_earlier': reference['breached_total'],
            'reference_v6_by_agent_earlier': [(i['label'], i['breached']) for i in reference['breached_by_agent']]}


report = {'candidate_ids': {name: vm.sql_candidate(sql)['sql_candidate_id'] == LOGGED_IDS[name]
                            for name, sql in (('candidate_1', CAND_1), ('candidate_2', CAND_2))},
          '1_evidence': section_1(), '2_semantic': section_2(), '3_repair_path': section_3(), '4_current_data': section_4()}
Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
summary = dict(report)
summary['2_semantic'] = {k: v for k, v in report['2_semantic'].items() if k != 'utc'} | {
    'utc_disagreements': report['2_semantic']['utc']['disagreements']}
print(json.dumps(summary, ensure_ascii=False, indent=1, default=str))
