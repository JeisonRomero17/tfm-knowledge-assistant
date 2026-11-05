"""Construye los 13 SQL de E2 (sin red ni LLM). Los 5 del piloto se copian sin cambios; los demás se derivan del
SQL 1 por sustituciones exactas (cada una debe aparecer el número de veces indicado) o se escriben completos
(equivalentes con otra estructura). La clasificación de cada SQL está en criterios_e2.json y se comprueba con
contraejemplos_e2.py en solo lectura antes de cualquier llamada.

Uso, desde la copia aislada: ..\\.venv\\Scripts\\python.exe -X utf8 -I <este script>
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
PILOT = HERE.parents[1] / 'revision_16' / 'piloto' / 'sql'
OUT = HERE / 'sql'
SQL1 = (PILOT / '1_correcta.sql').read_text(encoding='utf-8')

OPEN_CALC = ("EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - (c.created_at AT TIME ZONE 'UTC'))) / 3600.0")
CLOSED_CALC = ("EXTRACT(EPOCH FROM ((c.closed_at AT TIME ZONE 'UTC') - (c.created_at AT TIME ZONE 'UTC'))) / 3600.0")
ELAPSED = (f"CASE WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN {OPEN_CALC} "
           f"WHEN c.status = 'CLOSED' THEN {CLOSED_CALC} ELSE NULL END")
CONSISTENT = """(
      (c.status IN ('OPEN', 'IN_PROGRESS') AND (c.created_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP)
      OR (
        c.status = 'CLOSED'
        AND (c.closed_at AT TIME ZONE 'UTC') IS NOT NULL
        AND (c.created_at AT TIME ZONE 'UTC') <= (c.closed_at AT TIME ZONE 'UTC')
        AND (c.created_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP
        AND (c.closed_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP
      )
    )"""


def derive(replacements):
    text = SQL1
    for old, new, count in replacements:
        assert text.count(old) == count, (old, text.count(old))
        text = text.replace(old, new)
    return text


NOT_EXISTS = f"""WITH inconsistent_cases AS (
  SELECT
    c.case_id
  FROM support.cases c
  WHERE (
      c.status = 'CLOSED'
      AND (
        (c.closed_at AT TIME ZONE 'UTC') IS NULL
        OR (c.created_at AT TIME ZONE 'UTC') > (c.closed_at AT TIME ZONE 'UTC')
        OR (c.created_at AT TIME ZONE 'UTC') > CURRENT_TIMESTAMP
        OR (c.closed_at AT TIME ZONE 'UTC') > CURRENT_TIMESTAMP
      )
    )
    OR (c.status IN ('OPEN', 'IN_PROGRESS') AND (c.created_at AT TIME ZONE 'UTC') > CURRENT_TIMESTAMP)
), sla_cases AS (
  SELECT
    c.case_id,
    c.assigned_agent_id,
    CASE
      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN {OPEN_CALC}
      WHEN c.status = 'CLOSED' THEN {CLOSED_CALC}
      ELSE NULL
    END AS elapsed_hours
  FROM support.cases c
  WHERE c.priority = 'HIGH'
    AND c.status IN ('OPEN', 'IN_PROGRESS', 'CLOSED')
    AND NOT EXISTS (
      SELECT 1
      FROM inconsistent_cases i
      WHERE i.case_id = c.case_id
    )
)
SELECT
  CASE
    WHEN s.assigned_agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END AS agente,
  COUNT(*) AS breached_case_count
FROM sla_cases s
LEFT JOIN support.agents a
  ON a.agent_id = s.assigned_agent_id
WHERE s.elapsed_hours > 8
GROUP BY
  s.assigned_agent_id,
  a.agent_name
ORDER BY
  a.agent_name;
"""

FILTER = f"""SELECT
  CASE
    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END AS agente,
  COUNT(*) FILTER (WHERE ({ELAPSED}) > 8) AS breached_case_count
FROM support.cases c
LEFT JOIN support.agents a
  ON a.agent_id = c.assigned_agent_id
WHERE c.priority = 'HIGH'
  AND {CONSISTENT}
GROUP BY
  c.assigned_agent_id,
  a.agent_name
HAVING COUNT(*) FILTER (WHERE ({ELAPSED}) > 8) > 0
ORDER BY
  a.agent_name;
"""

DERIVED = {
    '04_equivalente_timezone': [(f"(c.{col} AT TIME ZONE 'UTC')", f"timezone('UTC', c.{col})", n)
                                for col, n in (('created_at', 5), ('closed_at', 4))],
    '09_mayor_o_igual': [('  WHERE elapsed_hours > 8\n', '  WHERE elapsed_hours >= 8\n', 1)],
    '10_sin_abiertos': [
        (f"      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN {OPEN_CALC}\n", '', 1),
        ("      (c.status IN ('OPEN', 'IN_PROGRESS') AND (c.created_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP)\n"
         "      OR (\n", "      (\n", 1)],
    '11_updated_at': [(f"WHEN c.status = 'CLOSED' THEN {CLOSED_CALC}",
                       "WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM ((c.updated_at AT TIME ZONE 'UTC') - "
                       "(c.created_at AT TIME ZONE 'UTC'))) / 3600.0", 1)],
    '12_resuelto_como_cerrado': [("WHEN c.status = 'CLOSED' THEN", "WHEN c.status IN ('CLOSED', 'RESOLVED') THEN", 1),
                                 ("        c.status = 'CLOSED'\n", "        c.status IN ('CLOSED', 'RESOLVED')\n", 1)],
    '13_exclusion_de_mas': [
        ("      (c.status IN ('OPEN', 'IN_PROGRESS') AND (c.created_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP)\n",
         "      (c.status IN ('OPEN', 'IN_PROGRESS') AND c.closed_at IS NULL AND (c.created_at AT TIME ZONE 'UTC') <= "
         "CURRENT_TIMESTAMP)\n", 1)],
}
COPIED = {'01_correcta': '1_correcta', '05_regla_temporal': '2_regla_temporal', '06_zona_horaria': '3_zona_horaria',
          '07_control_fusion_nombre': '4_fusion_nombre', '08_control_sin_agente': '5_sin_agente'}


def main():
    OUT.mkdir(exist_ok=True)
    written = {name: (PILOT / f'{source}.sql').read_text(encoding='utf-8') for name, source in COPIED.items()}
    written['02_equivalente_not_exists'] = NOT_EXISTS
    written['03_equivalente_filter'] = FILTER
    written.update({name: derive(changes) for name, changes in DERIVED.items()})
    for name, text in sorted(written.items()):
        (OUT / f'{name}.sql').write_text(text, encoding='utf-8')
        print(name, len(text))
    return written


if __name__ == '__main__':
    main()
