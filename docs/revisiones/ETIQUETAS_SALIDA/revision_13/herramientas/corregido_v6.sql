SELECT
  CASE
    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END AS agente,
  COUNT(*) AS case_count
FROM support.cases c
LEFT JOIN support.agents a
  ON a.agent_id = c.assigned_agent_id
WHERE c.priority = 'HIGH'
  AND (
    CASE
      WHEN c.status IN ('OPEN', 'IN_PROGRESS')
        AND (c.created_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP
        THEN CURRENT_TIMESTAMP - (c.created_at AT TIME ZONE 'UTC')
      WHEN c.status = 'CLOSED'
        AND (c.closed_at AT TIME ZONE 'UTC') >= (c.created_at AT TIME ZONE 'UTC')
        AND (c.closed_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP
        AND (c.created_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP
        THEN (c.closed_at AT TIME ZONE 'UTC') - (c.created_at AT TIME ZONE 'UTC')
      ELSE NULL
    END
  ) > INTERVAL '8 hours'
GROUP BY c.assigned_agent_id, a.agent_name
ORDER BY a.agent_name ASC NULLS FIRST;
