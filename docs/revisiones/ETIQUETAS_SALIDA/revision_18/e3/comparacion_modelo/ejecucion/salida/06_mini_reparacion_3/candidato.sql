SELECT
  CASE
    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END AS agent_name_label,
  COUNT(*) AS case_count
FROM support.cases c
LEFT JOIN support.agents a
  ON a.agent_id = c.assigned_agent_id
WHERE c.priority = 'HIGH'
  AND c.created_at IS NOT NULL
  AND c.status IN ('OPEN', 'IN_PROGRESS', 'CLOSED')
  AND (
    CASE
      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN
        c.created_at <= CURRENT_TIMESTAMP
        AND CURRENT_TIMESTAMP - c.created_at > INTERVAL '8 hours'
      WHEN c.status = 'CLOSED' THEN
        c.closed_at IS NOT NULL
        AND c.created_at <= c.closed_at
        AND c.created_at <= CURRENT_TIMESTAMP
        AND c.closed_at <= CURRENT_TIMESTAMP
        AND c.closed_at - c.created_at > INTERVAL '8 hours'
      ELSE FALSE
    END
  )
GROUP BY
  c.assigned_agent_id,
  a.agent_name
ORDER BY
  agent_name_label ASC;