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
  AND c.status IN ('OPEN', 'IN_PROGRESS', 'CLOSED')
  AND (
    CASE
      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at)) / 3600.0
      WHEN c.status = 'CLOSED' AND c.closed_at IS NOT NULL THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0
      ELSE NULL
    END
  ) > 8
GROUP BY c.assigned_agent_id, a.agent_name
ORDER BY a.agent_name ASC NULLS FIRST;