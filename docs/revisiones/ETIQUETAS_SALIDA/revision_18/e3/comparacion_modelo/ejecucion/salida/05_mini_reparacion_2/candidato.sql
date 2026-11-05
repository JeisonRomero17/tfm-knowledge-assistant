WITH case_sla AS (
  SELECT
    c.case_id,
    c.assigned_agent_id,
    CASE
      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at)) / 3600.0
      WHEN c.status = 'CLOSED'
           AND c.closed_at IS NOT NULL
           AND c.created_at IS NOT NULL
           AND c.created_at <= c.closed_at
           AND c.created_at <= CURRENT_TIMESTAMP
           AND c.closed_at <= CURRENT_TIMESTAMP
        THEN EXTRACT(EPOCH FROM (c.closed_at - c.created_at)) / 3600.0
      ELSE NULL
    END AS elapsed_hours
  FROM support.cases c
  WHERE c.priority = 'HIGH'
    AND c.status IN ('OPEN', 'IN_PROGRESS', 'CLOSED')
    AND (
      (c.status IN ('OPEN', 'IN_PROGRESS') AND c.created_at <= CURRENT_TIMESTAMP)
      OR (
        c.status = 'CLOSED'
        AND c.closed_at IS NOT NULL
        AND c.created_at IS NOT NULL
        AND c.created_at <= c.closed_at
        AND c.created_at <= CURRENT_TIMESTAMP
        AND c.closed_at <= CURRENT_TIMESTAMP
      )
    )
)
SELECT
  CASE
    WHEN cs.assigned_agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END AS agent_display_name,
  COUNT(*) AS case_count
FROM case_sla cs
LEFT JOIN support.agents a
  ON a.agent_id = cs.assigned_agent_id
WHERE cs.elapsed_hours > 8
GROUP BY
  cs.assigned_agent_id,
  a.agent_name
ORDER BY
  agent_display_name ASC;