"""Análisis local del fallo real 16d17b837188 (E6), sin modificar código ni red.

1. Referencias `code` de las dos revisiones de criterios registradas.
2. Barrera estructural sobre los dos candidatos.
3. Revisión de operación registrada (JSON literal del log) sobre el candidato 2,
   con la validación real: qué errores son texto libre del revisor y cuáles
   aplica el backend por sus banderas.
4. Semántica de ambos candidatos con datos de prueba en SQLite, frente a la
   regla documental escrita a mano. El SQL se traduce solo en la aritmética de
   fechas (INTERVAL y CURRENT_TIMESTAMP de PostgreSQL → datetime de SQLite con un
   instante fijo); CASE, NULL, WHERE, LEFT JOIN y GROUP BY no cambian.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_10\\herramientas\\analisis_16d17b837188.py
"""
import contextlib
import io
import json
import re
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path.cwd()))
from backend.app.services import sql_semantic_validator_service as vm

LOG = json.loads(Path(__file__).with_name('registro_16d17b837188.json').read_text(encoding='utf-8'))
CAND_1, CAND_2 = LOG['candidate_1'], LOG['candidate_2']
NOW = '2026-10-29 12:00:00'


def section(title):
    print('\n== ' + title)


section('1. Referencias code de las revisiones de criterios registradas')
for name, sql, review in (('candidato 1', CAND_1, LOG['criteria_review_1']),
                          ('candidato 2', CAND_2, LOG['criteria_review_2'])):
    print(name, 'candidate_id esperado:', vm.sql_candidate(sql)['sql_candidate_id'])
    for check in review['checks']:
        refs = [vm.SQLLineRef(**ref) for ref in check['sql_lines']]
        fragments, error = vm.resolve_sql_refs(refs, sql)
        print('  ', check['key'], '→', 'válida' if error is None else 'INVÁLIDA: ' + error)

section('2. Barrera estructural')
for name, sql in (('candidato 1', CAND_1), ('candidato 2', CAND_2)):
    try:
        vm.assert_documentary_case_residuals(sql)
        print(name, '→ acepta')
    except ValueError as error:
        print(name, '→ rechaza:', str(error)[:220])

section('3. Revisión de operación registrada sobre el candidato 2 (validación real)')
recorded = LOG['operation_review_2']


def parse(**kwargs):
    return SimpleNamespace(output_parsed=kwargs['text_format'].model_validate(recorded))


reviewer = SimpleNamespace(model='mock', client=SimpleNamespace(responses=SimpleNamespace(parse=Mock(side_effect=parse))))
with contextlib.redirect_stdout(io.StringIO()):
    try:
        vm.validate_sql_operation(reviewer, LOG['question'], LOG['scope'], LOG['schema'], CAND_2, [], 'cobalto',
                                  dependency_context=LOG['dependency_context'])
        message = ''
        print('acepta')
    except ValueError as error:
        message = str(error)
# Cada error se busca por su texto completo (algunos contienen '; ').
expected = [(text, 'texto libre del revisor (errors)') for text in recorded['errors']] + [
    ('Comportamiento documental rechazado para sla_rule/missing_data', 'backend, por formula_checks.assessment=rejected'),
    ('Comportamiento documental rechazado para sla_rule/inconsistent_data', 'backend, por formula_checks.assessment=rejected'),
    ('Agrupación sin identidad preservada para support.agents', 'backend, por entity_grouping_checks.preserved=false')]
for index, (text, origin) in enumerate(expected, start=1):
    print(f'  [{index}] presente={text in message} · {origin}: {text[:95]}')
print('  Errores deterministas propios del backend (sin bandera del revisor): ninguno'
      if all(text in message for text, _ in expected) else '  Hay diferencias con el registro')

section('4. Linaje de oc.assigned_agent_id y relación autorizada')
print('  overdue_cases (CTE) proyecta c.assigned_agent_id desde support.cases c sin transformarla.')
fks = [fk for table in LOG['schema']['tables'] for fk in table.get('foreign_keys', [])]
print('  FK en el esquema:', json.dumps(fks, ensure_ascii=False))
print('  GROUP BY principal: oc.assigned_agent_id, a.agent_name')

section('5. Semántica con datos de prueba (SQLite)')
db = sqlite3.connect(':memory:')
db.execute("ATTACH DATABASE ':memory:' AS support")
db.executescript("""
CREATE TABLE support.agents(agent_id INTEGER PRIMARY KEY, agent_name TEXT NOT NULL);
CREATE TABLE support.cases(case_id INTEGER PRIMARY KEY, assigned_agent_id INTEGER, priority TEXT,
                           status TEXT, created_at TEXT, closed_at TEXT);
INSERT INTO support.agents VALUES (1,'Ana'),(2,'Ana'),(3,'Sin asignar'),(4,'Luis');
INSERT INTO support.cases VALUES
 (1, 1, 'HIGH', 'CLOSED',      '2026-10-29 00:00:00', '2026-10-29 10:00:00'),
 (2, 2, 'HIGH', 'CLOSED',      '2026-10-29 00:00:00', '2026-10-29 09:00:00'),
 (3, 2, 'HIGH', 'OPEN',        '2026-10-28 00:00:00', NULL),
 (4, NULL, 'HIGH', 'IN_PROGRESS', '2026-10-28 00:00:00', NULL),
 (5, 3, 'HIGH', 'CLOSED',      '2026-10-29 00:00:00', '2026-10-29 09:00:00'),
 (6, 4, 'HIGH', 'CLOSED',      '2026-10-29 00:00:00', NULL),
 (7, 4, 'HIGH', 'CLOSED',      '2026-10-29 10:00:00', '2026-10-29 01:00:00'),
 (8, 4, 'HIGH', 'RESOLVED',    '2026-10-28 00:00:00', NULL),
 (9, 4, 'HIGH', 'CLOSED',      '2026-10-29 00:00:00', '2026-10-29 08:00:00'),
 (10, 1, 'MEDIUM', 'CLOSED',   '2026-10-28 00:00:00', '2026-10-29 00:00:00'),
 (11, 4, 'HIGH', 'OPEN',       '2026-10-29 11:00:00', NULL);
""")
print('  Casos: 1 y 2 de agentes homónimos «Ana» (1 y 2); 4 sin agente; 5 de un agente llamado «Sin asignar»;')
print('  6 CLOSED sin closed_at; 7 CLOSED con closed_at < created_at; 8 RESOLVED (sin regla);')
print('  9 CLOSED exactamente 8 h (no incumple); 10 MEDIUM; 11 OPEN con 1 h.')


def sqlite(sql):
    sql = re.sub(r"(\w+\.\w+)\s*\+\s*INTERVAL '8 hours'", r"datetime(\1, '+8 hours')", sql)
    sql = sql.replace('CURRENT_TIMESTAMP', f"'{NOW}'").replace(' NULLS FIRST', '')
    return sql


def documented(row):
    """Regla documental a mano: True incumple, False cumple, None indeterminado."""
    _, _, _, status, created, closed = row
    end = closed if status == 'CLOSED' else NOW if status in ('OPEN', 'IN_PROGRESS') else None
    if created is None or end is None or end < created:
        return None
    seconds = sqlite3.connect(':memory:').execute(
        "SELECT CAST(strftime('%s', ?) AS INTEGER) - CAST(strftime('%s', ?) AS INTEGER)", (end, created)).fetchone()[0]
    return seconds > 8 * 3600


rows = db.execute("SELECT * FROM support.cases WHERE priority = 'HIGH'").fetchall()
reference = {}
for row in rows:
    if documented(row):
        reference[row[1]] = reference.get(row[1], 0) + 1
print('  Referencia documental (clave → incumplidos):', dict(sorted(reference.items(), key=lambda item: str(item[0]))))
for name, sql in (('candidato 1', CAND_1), ('candidato 2', CAND_2)):
    keyed = sqlite(sql).replace('SELECT\n  CASE', 'SELECT\n  {key} AS agent_key,\n  CASE', 1)
    keyed = keyed.replace('{key}', 'oc.assigned_agent_id' if 'overdue_cases oc' in sql else 'c.assigned_agent_id')
    result = db.execute(keyed).fetchall()
    print(f'  {name}:', result)
    print(f'    por clave = referencia:', {row[0]: row[2] for row in result} == reference)

section('6. ELSE FALSE y fechas ausentes o inconsistentes')
flag_sql = sqlite("""SELECT c.case_id,
    CASE
      WHEN c.status = 'CLOSED' THEN c.closed_at > c.created_at + INTERVAL '8 hours'
      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN CURRENT_TIMESTAMP > c.created_at + INTERVAL '8 hours'
      ELSE FALSE
    END AS is_overdue
  FROM support.cases c WHERE c.priority = 'HIGH' ORDER BY c.case_id""")
flags = dict(db.execute(flag_sql).fetchall())
for row in rows:
    print(f'  caso {row[0]:>2} ({row[3]:<11}) is_overdue={flags[row[0]]!s:<5} regla documental={documented(row)}')
breached = {case for case, flag in flags.items() if flag}
complies = {case for case, flag in flags.items() if flag == 0}
undetermined = {row[0] for row in rows if documented(row) is None}
print('  Contar incumplidos (WHERE is_overdue):', sorted(breached),
      '= regla:', breached == {row[0] for row in rows if documented(row)})
print('  Clasificar cumplimiento (NOT is_overdue):', sorted(complies),
      '→ incluye indeterminados:', sorted(complies & undetermined))
