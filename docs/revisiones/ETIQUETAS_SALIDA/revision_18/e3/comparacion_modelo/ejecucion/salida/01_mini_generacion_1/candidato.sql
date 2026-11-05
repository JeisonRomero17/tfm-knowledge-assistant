WITH sla_cases AS (
  SELECT
    c.case_id,
    c.assigned_agent_id,
    c.created_at,
    c.closed_at,
    c.status,
    CASE
      WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN CURRENT_TIMESTAMP - c.created_at
      WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at
      ELSE NULL
    END AS elapsed_interval,
    CASE
      WHEN c.status IN ('OPEN', 'IN_PROGRESS') AND c.created_at > CURRENT_TIMESTAMP THEN TRUE
      WHEN c.status = 'CLOSED' AND (c.closed_at IS NULL OR c.closed_at < c.created_at OR c.closed_at > CURRENT_TIMESTAMP OR c.created_at > CURRENT_TIMESTAMP) THEN TRUE
      ELSE FALSE
    END AS inconsistent_dates
  FROM support.cases c
  WHERE c.priority = 'HIGH'
), overdue_cases AS (
  SELECT
    sc.case_id,
    sc.assigned_agent_id
  FROM sla_cases sc
  WHERE sc.inconsistent_dates = FALSE
    AND sc.elapsed_interval > INTERVAL '8 hours'
)
SELECT
  CASE
    WHEN o.assigned_agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END AS agent_name,
  COUNT(*) AS case_count
FROM overdue_cases o
LEFT JOIN support.agents a
  ON a.agent_id = o.assigned_agent_id
GROUP BY
  o.assigned_agent_id,
  a.agent_name
;