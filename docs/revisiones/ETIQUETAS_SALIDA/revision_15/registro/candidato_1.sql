WITH sla_cases AS (
  SELECT
    c.case_id,
    c.assigned_agent_id,
    c.status,
    c.created_at,
    c.closed_at,
    CASE
      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at)) / 3600.0
      WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0
      ELSE NULL
    END AS elapsed_hours
  FROM support.cases c
  WHERE c.priority = 'HIGH'
    AND (
      (c.status IN ('OPEN', 'IN_PROGRESS') AND c.created_at <= CURRENT_TIMESTAMP)
      OR (
        c.status = 'CLOSED'
        AND c.closed_at IS NOT NULL
        AND c.created_at <= c.closed_at
        AND c.created_at <= CURRENT_TIMESTAMP
        AND c.closed_at <= CURRENT_TIMESTAMP
      )
    )
), breached_cases AS (
  SELECT
    case_id,
    assigned_agent_id
  FROM sla_cases
  WHERE elapsed_hours > 8
)
SELECT
  CASE
    WHEN a.agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END AS agent_name,
  COUNT(*) AS breached_case_count
FROM breached_cases bc
LEFT JOIN support.agents a
  ON a.agent_id = bc.assigned_agent_id
GROUP BY
  a.agent_id,
  a.agent_name,
  CASE
    WHEN a.agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END
ORDER BY
  agent_name;