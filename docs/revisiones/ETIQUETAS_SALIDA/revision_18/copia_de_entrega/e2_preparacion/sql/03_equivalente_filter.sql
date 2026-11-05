SELECT
  CASE
    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END AS agente,
  COUNT(*) FILTER (WHERE (CASE WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - (c.created_at AT TIME ZONE 'UTC'))) / 3600.0 WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM ((c.closed_at AT TIME ZONE 'UTC') - (c.created_at AT TIME ZONE 'UTC'))) / 3600.0 ELSE NULL END) > 8) AS breached_case_count
FROM support.cases c
LEFT JOIN support.agents a
  ON a.agent_id = c.assigned_agent_id
WHERE c.priority = 'HIGH'
  AND (
      (c.status IN ('OPEN', 'IN_PROGRESS') AND (c.created_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP)
      OR (
        c.status = 'CLOSED'
        AND (c.closed_at AT TIME ZONE 'UTC') IS NOT NULL
        AND (c.created_at AT TIME ZONE 'UTC') <= (c.closed_at AT TIME ZONE 'UTC')
        AND (c.created_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP
        AND (c.closed_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP
      )
    )
GROUP BY
  c.assigned_agent_id,
  a.agent_name
HAVING COUNT(*) FILTER (WHERE (CASE WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - (c.created_at AT TIME ZONE 'UTC'))) / 3600.0 WHEN c.status = 'CLOSED' THEN EXTRACT(EPOCH FROM ((c.closed_at AT TIME ZONE 'UTC') - (c.created_at AT TIME ZONE 'UTC'))) / 3600.0 ELSE NULL END) > 8) > 0
ORDER BY
  a.agent_name;
