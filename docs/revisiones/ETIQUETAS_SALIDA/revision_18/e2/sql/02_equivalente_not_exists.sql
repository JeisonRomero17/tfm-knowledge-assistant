WITH inconsistent_cases AS (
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
      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - (c.created_at AT TIME ZONE 'UTC'))) / 3600.0
      WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM ((c.closed_at AT TIME ZONE 'UTC') - (c.created_at AT TIME ZONE 'UTC'))) / 3600.0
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
