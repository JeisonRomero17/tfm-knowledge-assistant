SELECT
  CASE
    WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'
    ELSE a.agent_name
  END AS nombre_agente,
  COUNT(*) AS casos_incumplidos
FROM support.cases AS c
LEFT JOIN support.agents AS a
  ON a.agent_id = c.assigned_agent_id
WHERE c.priority = 'HIGH'
  AND c.created_at IS NOT NULL
  AND c.created_at <= (CURRENT_TIMESTAMP AT TIME ZONE 'America/Lima')
  AND (
    (
      c.status IN ('OPEN', 'IN_PROGRESS')
      AND (CURRENT_TIMESTAMP AT TIME ZONE 'America/Lima') - c.created_at > INTERVAL '8 hours'
    )
    OR
    (
      c.status = 'CLOSED'
      AND c.closed_at IS NOT NULL
      AND c.closed_at >= c.created_at
      AND c.closed_at <= (CURRENT_TIMESTAMP AT TIME ZONE 'America/Lima')
      AND c.closed_at - c.created_at > INTERVAL '8 hours'
    )
  )
GROUP BY c.assigned_agent_id, a.agent_name
ORDER BY a.agent_name ASC;