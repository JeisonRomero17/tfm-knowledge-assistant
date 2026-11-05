WITH sla_violations AS (
  SELECT
    c.case_id,
    c.assigned_agent_id,
    c.closed_at,
    c.created_at,
    c.status,
    CASE
      WHEN c.status IN ('OPEN', 'IN_PROGRESS')
           AND c.created_at <= CURRENT_TIMESTAMP
           AND CURRENT_TIMESTAMP - c.created_at > INTERVAL '8 hours'
        THEN TRUE
      WHEN c.status = 'CLOSED'
           AND c.created_at <= c.closed_at
           AND c.created_at <= CURRENT_TIMESTAMP
           AND c.closed_at <= CURRENT_TIMESTAMP
           AND c.closed_at - c.created_at > INTERVAL '8 hours'
        THEN TRUE
      ELSE FALSE
    END AS sla_breached
  FROM support.cases c
  WHERE c.priority = 'HIGH'
    AND (
      (c.status IN ('OPEN', 'IN_PROGRESS') AND c.created_at <= CURRENT_TIMESTAMP)
      OR
      (c.status = 'CLOSED' AND c.closed_at IS NOT NULL AND c.created_at <= c.closed_at AND c.created_at <= CURRENT_TIMESTAMP AND c.closed_at <= CURRENT_TIMESTAMP)
    )
)
SELECT
  CASE
    WHEN sv.assigned_agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END AS agent_name,
  COUNT(*) AS case_count
FROM sla_violations sv
LEFT JOIN support.agents a
  ON a.agent_id = sv.assigned_agent_id
WHERE sv.sla_breached
GROUP BY
  sv.assigned_agent_id,
  a.agent_name
ORDER BY
  a.agent_name ASC NULLS FIRST;