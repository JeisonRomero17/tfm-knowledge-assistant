SELECT "agente_asignado" AS etiqueta, "casos_incumplidos" AS recuento
FROM (
SELECT
    CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar'
         ELSE a.agent_name
    END AS agente_asignado,
    COUNT(*) AS casos_incumplidos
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
             AND c.closed_at >= c.created_at
             AND c.created_at <= (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')
             AND c.closed_at <= (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')
          THEN c.closed_at - c.created_at
        ELSE NULL
      END > INTERVAL '8 hours'
GROUP BY c.assigned_agent_id, a.agent_name
) AS resultado_e6