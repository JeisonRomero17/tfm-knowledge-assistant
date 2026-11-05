"""Reconstrucción local de la ejecución real 0c09a753accd (E6, tras la revisión 11).

Sin red, sin OpenAI y sin base de datos: el revisor es un Mock que captura la
petición y devuelve la salida registrada del modelo. Uso (desde prototype/):

  ..\\.venv\\Scripts\\python.exe -X utf8 -I docs\\revisiones\\E5_R1\\herramientas\\run_offline.py . \\
      docs\\revisiones\\ETIQUETAS_SALIDA\\revision_12\\herramientas\\reconstruccion_0c09a753accd.py

Secciones: 1) contrato del revisor de operación y verified_facts; 2) recorrido
de producción (validate_sql_semantics -> validate_sql_operation, como
SQLService._execute_checked en la ruta de SQL completo); 3) contraste en
SQLite de fechas ausentes e inconsistentes; 4) error de copia de `code`.
"""
import contextlib
import io
import json
import re
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, '.')
import backend.app.services.sql_semantic_validator_service as vm  # noqa: E402
from backend.app.services.sql_operation_facts_service import operation_facts  # noqa: E402

R10 = json.loads(Path('docs/revisiones/ETIQUETAS_SALIDA/revision_10/herramientas/registro_16d17b837188.json')
                 .read_text(encoding='utf-8'))
QUESTION = R10['question']  # misma pregunta que en 0c09a753accd
SCOPE = json.loads('{"scope_id": "cobalto_cases_sla_by_assigned_agent", "domain": "cobalto", "entity": '
                   '"support.cases", "criteria": {"population": {"statement": "Casos de soporte de Cobalto.", '
                   '"origin": "user", "evidence_quote": "casos de prioridad HIGH han incumplido su SLA por cada '
                   'agente asignado"}, "priority": {"statement": "Casos de prioridad HIGH.", "origin": "user", '
                   '"evidence_quote": "casos de prioridad HIGH"}, "sla_rule": {"statement": "Casos que han '
                   'incumplido su SLA documentado de Cobalto.", "origin": "documentation", "evidence_quote": '
                   '"han incumplido su SLA"}}}')
STEP_QUESTION = (QUESTION + "\n\nCRITERIOS VIGENTES INCORPORADOS POR EL BACKEND:\n"
                 "Aplica todos estos criterios.\n" + json.dumps(SCOPE, ensure_ascii=False))
# Esquema y evidencia del registro de la revisión 10: mismas tablas y FK
# (support.cases.assigned_agent_id -> support.agents.agent_id, acreditada con
# metadatos reales en revision_4) y los dos fragmentos SLA con el mismo texto.
SCHEMA, DEPENDENCY = R10['schema'], R10['dependency_context']

CAND_1 = ("SELECT CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar' ELSE a.agent_name END AS agent_name,\n"
          "       COUNT(*) AS case_count\nFROM support.cases c\nLEFT JOIN support.agents a\n"
          "  ON a.agent_id = c.assigned_agent_id\nWHERE c.priority = 'HIGH'\n  AND (\n    CASE\n"
          "      WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0\n"
          "      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at))"
          " / 3600.0\n      ELSE NULL\n    END\n  ) > 8\nGROUP BY c.assigned_agent_id, a.agent_name\n"
          "ORDER BY agent_name ASC;")
CAND_2 = ("WITH cases_with_sla AS (\n  SELECT\n    c.case_id,\n    c.assigned_agent_id,\n    c.priority,\n"
          "    c.status,\n    CASE\n"
          "      WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0\n"
          "      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at))"
          " / 3600.0\n      ELSE NULL\n    END AS elapsed_hours\n  FROM support.cases c\n"
          "  WHERE c.priority = 'HIGH'\n)\nSELECT\n  CASE\n    WHEN cw.assigned_agent_id IS NULL THEN 'Sin asignar'\n"
          "    ELSE a.agent_name\n  END AS agent_display_name,\n  COUNT(*) AS case_count\nFROM cases_with_sla cw\n"
          "LEFT JOIN support.agents a\n  ON a.agent_id = cw.assigned_agent_id\nWHERE cw.elapsed_hours > 8\n"
          "GROUP BY cw.assigned_agent_id, a.agent_name\nORDER BY a.agent_name ASC NULLS FIRST;")
LOGGED_IDS = {'candidate_1': 'sql-6b2e645f4fa165f4', 'candidate_2': 'sql-3c8789f2fee567cc'}
PREDICATE = [{"key": "sla_rule", "mode": "selection", "document_quotes": [
    "Un caso incumple el SLA cuando el tiempo transcurrido es estrictamente mayor al SLA objetivo de su prioridad.",
    "Prioridad: HIGH", "SLA objetivo: 8 horas"],
    "applicability_columns": ["support.cases.priority"], "selection_criterion_keys": ["priority"]}]

FORMULA = ("CASE\n      WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0\n"
           "      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at))"
           " / 3600.0\n      ELSE NULL\n    END")
MISSING = "Si faltan las fechas necesarias o son inconsistentes, no puede determinarse el cumplimiento del SLA de ese caso."


def ref(line_from, line_to, code, sql=CAND_2):
    return {"candidate_id": vm.sql_candidate(sql)['sql_candidate_id'], "line_from": line_from,
            "line_to": line_to, "code": code}


# Salida del modelo registrada (sin los errores que añade el backend).
CRITERIA_REVIEW_2 = {"checks": [
    {"key": "population", "covered": True, "reason": "registrada",
     "sql_lines": [ref(12, 13, "FROM support.cases c\n  WHERE c.priority = 'HIGH'")]},
    {"key": "priority", "covered": True, "reason": "registrada",
     "sql_lines": [ref(12, 13, "FROM support.cases c\n  WHERE c.priority = 'HIGH'")]},
    {"key": "sla_rule", "covered": True, "reason": "registrada",
     "sql_lines": [ref(7, 11, FORMULA + " AS elapsed_hours"), ref(24, 24, "WHERE cw.elapsed_hours > 8")]}]}
OPERATION_REVIEW_2 = {
    "valid": False,
    "errors": ["[registrado] identidad de homónimos y etiqueta «Sin asignar»",
               "[registrado] ordenación por a.agent_name y no por la etiqueta visible"],
    "grouping_kind": "entity",
    "entity_grouping_checks": [{"entity": "support.agents",
                                "identity_columns": ["support.cases.assigned_agent_id", "support.agents.agent_name"],
                                "identity_sql_lines": [ref(22, 25, "LEFT JOIN support.agents a\n  ON a.agent_id = "
                                                                   "cw.assigned_agent_id\nWHERE cw.elapsed_hours > 8\n"
                                                                   "GROUP BY cw.assigned_agent_id, a.agent_name")],
                                "preserved": False, "reason": "[registrado] la partición visible depende del nombre"}],
    "documentary_applicability_checks": [{
        "key": "sla_rule", "valid": True, "reason": "registrada", "mode": "selection",
        "document_quotes": PREDICATE[0]['document_quotes'],
        "sql_lines": [ref(7, 11, FORMULA + " AS elapsed_hours"), ref(24, 24, "WHERE cw.elapsed_hours > 8")],
        "applicability_columns": ["support.cases.priority"], "selection_criterion_keys": ["priority"],
        "formula_checks": [
            {"aspect": "branches", "assessment": "verified", "reason": "registrada",
             "document_quotes": [PREDICATE[0]['document_quotes'][0]], "sql_lines": [ref(7, 11, FORMULA + " AS elapsed_hours")]},
            {"aspect": "default_behavior", "assessment": "verified", "reason": "registrada",
             "document_quotes": [MISSING], "sql_lines": [ref(10, 10, "ELSE NULL"), ref(24, 24, "WHERE cw.elapsed_hours > 8")]},
            {"aspect": "missing_data", "assessment": "rejected", "reason": "[registrado] sin tratamiento explícito",
             "document_quotes": [MISSING], "sql_lines": [ref(24, 24, "WHERE cw.elapsed_hours > 8")]},
            {"aspect": "inconsistent_data", "assessment": "rejected", "reason": "[registrado] sin validación de coherencia",
             "document_quotes": [MISSING], "sql_lines": [ref(24, 24, "WHERE cw.elapsed_hours > 8")]}]}]}


def section(title):
    print('\n' + '=' * 78 + '\n' + title + '\n' + '=' * 78)


def production_path():
    """validate_sql_semantics con el mismo esquema en texto que en producción."""
    captured = []
    replies = iter([CRITERIA_REVIEW_2, OPERATION_REVIEW_2])

    def parse(**kwargs):
        captured.append(kwargs)
        return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(next(replies)))
    generator = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(
        parse=mock.Mock(side_effect=parse))))
    schema_calls = []

    def domain_schema(domain):
        schema_calls.append(domain)
        return json.loads(json.dumps(SCHEMA))
    error = None
    with mock.patch.object(vm, 'build_sql_context', lambda domain: 'ESQUEMA EN TEXTO (build_sql_context)'), \
            mock.patch.object(vm, 'get_domain_schema', domain_schema), \
            contextlib.redirect_stdout(io.StringIO()):
        try:
            vm.validate_sql_semantics(generator, STEP_QUESTION, 'cobalto', CAND_2, DEPENDENCY,
                                      documentary_predicate_reviews=PREDICATE)
        except ValueError as exc:
            error = str(exc)
    return captured, schema_calls, error


SQLITE = """
CREATE TABLE support.agents(agent_id INTEGER PRIMARY KEY, agent_name TEXT);
CREATE TABLE support.cases(case_id INTEGER PRIMARY KEY, assigned_agent_id INTEGER, priority TEXT, status TEXT,
                           created_at TEXT, closed_at TEXT);
INSERT INTO support.agents VALUES (1, 'Ana');
"""
NOW = '2026-10-29 12:00:00'
# (caso, estado, creado, cerrado, qué representa)
DATE_CASES = [
    (1, 'CLOSED', '2026-10-29 00:00:00', None, 'falta: cerrado sin fecha de cierre'),
    (2, 'CLOSED', None, '2026-10-29 10:00:00', 'falta: sin fecha de creación (cerrado)'),
    (3, 'OPEN', None, None, 'falta: abierto sin fecha de creación'),
    (4, 'CLOSED', '2026-10-29 10:00:00', '2026-10-29 01:00:00', 'inconsistente: cierre anterior a la creación'),
    (5, 'OPEN', '2026-10-30 00:00:00', None, 'inconsistente: creación posterior al momento de la consulta'),
    (6, 'CLOSED', '2026-10-29 10:00:00', '2026-10-30 10:00:00', 'dudoso: cierre posterior al momento de la consulta'),
    (7, 'OPEN', '2026-10-28 00:00:00', '2026-10-28 01:00:00', 'dudoso: abierto con fecha de cierre'),
    (8, 'RESOLVED', '2026-10-28 00:00:00', None, 'estado sin regla documentada'),
    (9, 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 08:00:00', 'control: exactamente 8 horas'),
    (10, 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 10:00:00', 'control: 10 horas'),
]


def to_sqlite(sql):
    sql = re.sub(r"EXTRACT\(EPOCH FROM \((\S+) - (\S+)\)\)",
                 # Segundos enteros: julianday en coma flotante falla en el umbral exacto.
                 r"((CAST(strftime('%s', \1) AS INTEGER) - CAST(strftime('%s', \2) AS INTEGER)) * 1.0)", sql)
    return sql.replace('CURRENT_TIMESTAMP', f"'{NOW}'").replace(' NULLS FIRST', '').rstrip(';')


def date_contrast():
    db = sqlite3.connect(':memory:')
    db.execute("ATTACH DATABASE ':memory:' AS support")
    db.executescript(SQLITE)
    db.executemany('INSERT INTO support.cases VALUES (?, 1, ?, ?, ?, ?)',
                   [(case, 'HIGH', status, created, closed) for case, status, created, closed, _ in DATE_CASES])
    body = CAND_2.split('SELECT\n  CASE\n    WHEN cw', 1)[0]
    probe = to_sqlite(body + "SELECT cw.case_id, cw.elapsed_hours, cw.elapsed_hours > 8 AS breach FROM cases_with_sla cw")
    rows = {row[0]: row[1:] for row in db.execute(probe)}
    counted = {row[0] for row in db.execute(to_sqlite(
        body + "SELECT cw.case_id FROM cases_with_sla cw LEFT JOIN support.agents a "
               "ON a.agent_id = cw.assigned_agent_id WHERE cw.elapsed_hours > 8"))}
    return rows, counted


def main():
    section('0. Candidatos reconstruidos (identificador = el del registro real)')
    for name, sql in (('candidate_1', CAND_1), ('candidate_2', CAND_2)):
        got = vm.sql_candidate(sql)['sql_candidate_id']
        print(f'{name}: {got} {"== registro" if got == LOGGED_IDS[name] else "!= registro " + LOGGED_IDS[name]}')

    section('1. verified_facts del candidato reparado (esquema del registro)')
    print(json.dumps(operation_facts(CAND_2, SCHEMA), ensure_ascii=False, indent=2))
    print('\nverified_facts del primer candidato (no llegó a la revisión de operación):')
    print(json.dumps(operation_facts(CAND_1, SCHEMA), ensure_ascii=False, indent=2))

    section('2. Recorrido de producción: validate_sql_semantics -> validate_sql_operation')
    captured, schema_calls, error = production_path()
    print('llamadas al modelo:', len(captured), '| get_domain_schema llamado para:', schema_calls)
    operation = captured[1]
    developer = next(item['content'] for item in operation['input'] if item['role'] == 'developer')
    contract = json.loads(developer[developer.index('{"documentary_criterion_keys"'):])
    print('claves del contrato enviado:', sorted(contract))
    same = contract['verified_facts'] == operation_facts(CAND_2, SCHEMA)
    print('verified_facts enviado == calculado en la sección 1:', same)
    user = json.loads(next(item['content'] for item in operation['input'] if item['role'] == 'user'))
    print('sql_candidate_id del mensaje user:', user['sql_candidate_id'])
    system = next(item['content'] for item in operation['input'] if item['role'] == 'system')
    for phrase in ('No rechaces la identidad\npor etiquetas visibles repetidas', 'presentation_only es true',
                   'verified_facts.filter_contexts lo marca positive_filter'):
        print(f'pauta presente ({phrase.splitlines()[0][:45]}…):', phrase in system or phrase in developer)
    print('\nerror resultante (mismas causas que el registro real):')
    for part in error.split('; '):
        print('  -', part[:150])

    section('3. Fechas ausentes e inconsistentes en SQLite (filtro WHERE cw.elapsed_hours > 8)')
    rows, counted = date_contrast()
    for case, status, created, closed, label in DATE_CASES:
        hours, breach = rows[case]
        print(f'caso {case:>2} {status:<8} horas={hours if hours is None else round(hours, 2)!s:<7} '
              f'> 8: {breach!s:<4} contado: {case in counted!s:<5} | {label}')

    section('4. Error de copia de `code` en el primer intento')
    code = ("CASE\n      WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0\n"
            "      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at))"
            " / 3600.0\n      ELSE NULL\n    END > 8")
    print('referencia registrada (líneas 8-13, code con «END > 8»):',
          vm.resolve_sql_refs([vm.SQLLineRef(**ref(8, 13, code, CAND_1))], CAND_1)[1])
    print('misma referencia con «END\\n  ) > 8» (texto del candidato):',
          vm.resolve_sql_refs([vm.SQLLineRef(**ref(8, 13, code.replace('END > 8', 'END\n  ) > 8'), CAND_1))],
                              CAND_1)[1])
    print('barrera estructural del primer candidato (independiente de la cita):')
    try:
        vm.assert_documentary_case_residuals(CAND_1)
        print('  aceptado')
    except ValueError as exc:
        print('  rechazado:', str(exc)[:160])


if __name__ == '__main__':
    main()
