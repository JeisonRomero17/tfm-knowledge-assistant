WITH sla_cases AS (
  SELECT
    c.case_id,
    c.assigned_agent_id,
    c.priority,
    c.status,
    c.created_at,
    c.closed_at,
    CASE
      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at)) / 3600.0
      WHEN c.status = 'CLOSED' AND c.closed_at IS NOT NULL THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0
      ELSE NULL
    END AS elapsed_hours
  FROM support.cases c
  WHERE c.priority = 'HIGH'
    AND (
      (c.status IN ('OPEN', 'IN_PROGRESS')
       AND c.created_at <= CURRENT_TIMESTAMP
       AND EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at)) / 3600.0 > 8)
      OR
      (c.status = 'CLOSED'
       AND c.closed_at IS NOT NULL
       AND c.created_at <= c.closed_at
       AND c.created_at <= CURRENT_TIMESTAMP
       AND c.closed_at <= CURRENT_TIMESTAMP
       AND EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0 > 8)
    )
)
SELECT
  CASE WHEN s.assigned_agent_id IS NULL THEN 'Sin asignar' ELSE a.agent_name END AS agent_display_name,
  COUNT(*) AS case_count
FROM sla_cases s
LEFT JOIN support.agents a
  ON a.agent_id = s.assigned_agent_id
GROUP BY
  s.assigned_agent_id,
  a.agent_name
ORDER BY
  agent_display_name ASC;