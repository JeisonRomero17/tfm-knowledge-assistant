SELECT
  CASE
    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END AS agent_name,
  COUNT(*) AS case_count
FROM support.cases c
LEFT JOIN support.agents a
  ON a.agent_id = c.assigned_agent_id
WHERE c.priority = 'HIGH'
  AND c.created_at IS NOT NULL
  AND (
    (c.status IN ('OPEN', 'IN_PROGRESS') AND c.created_at < CURRENT_TIMESTAMP - INTERVAL '8 hours')
    OR
    (c.status = 'CLOSED' AND c.closed_at IS NOT NULL AND c.closed_at > c.created_at AND c.closed_at - c.created_at > INTERVAL '8 hours')
  )
GROUP BY
  c.assigned_agent_id,
  a.agent_name,
  CASE
    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END;