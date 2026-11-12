SELECT
    CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'
         ELSE a.agent_name
    END AS agente_asignado,
    COUNT(*) AS casos_sla_incumplido
FROM support.cases AS c
LEFT JOIN support.agents AS a
    ON a.agent_id = c.assigned_agent_id
WHERE c.priority = 'HIGH'
  AND CASE
        WHEN c.status IN ('OPEN', 'IN_PROGRESS')
             AND c.created_at IS NOT NULL
             AND c.created_at <= (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')
          THEN (CURRENT_TIMESTAMP AT TIME ZONE 'UTC') - c.created_at
        WHEN c.status = 'CLOSED'
             AND c.created_at IS NOT NULL
             AND c.closed_at IS NOT NULL
             AND c.created_at <= (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')
             AND c.closed_at <= (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')
             AND c.closed_at >= c.created_at
          THEN c.closed_at - c.created_at
        ELSE NULL
      END > CASE
        WHEN c.priority = 'CRITICAL' THEN INTERVAL '2 hours'
        WHEN c.priority = 'HIGH' THEN INTERVAL '8 hours'
        WHEN c.priority = 'MEDIUM' THEN INTERVAL '24 hours'
        WHEN c.priority = 'LOW' THEN INTERVAL '48 hours'
        ELSE NULL
      END
GROUP BY c.assigned_agent_id, a.agent_name;