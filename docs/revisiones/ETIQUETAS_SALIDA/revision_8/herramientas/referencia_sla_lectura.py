"""Referencia independiente, de solo lectura, para la validación real de E6 I3.

Pregunta: casos de prioridad HIGH que incumplen el SLA documentado de Cobalto,
por agente asignado, con «Sin asignar» para los casos sin agente.

Reglas escritas a mano desde la documentación recuperada (no desde el SQL
generado):
- CLOSED: de created_at a closed_at;
- OPEN e IN_PROGRESS: de created_at al instante de referencia;
- otros estados: sin regla documentada → no se determina (no cuentan);
- fechas ausentes → no se determina; incumple si la duración es
  estrictamente mayor que 8 horas (objetivo HIGH).
Agrupa por la clave del agente (identidad) y muestra el nombre o
«Sin asignar» si la clave es NULL.

Comparabilidad del instante: el backend usa CURRENT_TIMESTAMP en su propia
transacción. Esta herramienta usa now() en la suya, con la misma conexión
(get_connection, misma zona horaria de sesión), e informa de los casos
abiertos cuyo estado cambiaría si el instante se desplaza ±ventana: si son
0, la diferencia de instante no afecta al conteo.

Sesión READ ONLY; solo agregados y nombres de agente (datos simulados); no
imprime host, usuario, base ni contraseña.

Uso, desde prototype/:
    ..\\.venv\\Scripts\\python.exe -I docs\\revisiones\\ETIQUETAS_SALIDA\\revision_8\\herramientas\\referencia_sla_lectura.py <salida.json> [ventana_minutos]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from backend.app.repositories.vector_repository import get_connection

window = int(sys.argv[2]) if len(sys.argv) > 2 else 120

BASE = """
WITH params AS (SELECT now() AS t_ref),
base AS (
  SELECT c.case_id, c.assigned_agent_id, a.agent_name, c.status, c.created_at, c.closed_at,
         CASE WHEN c.status = 'CLOSED' THEN c.closed_at - c.created_at
              WHEN c.status IN ('OPEN', 'IN_PROGRESS') THEN (SELECT t_ref FROM params) - c.created_at
         END AS elapsed
  FROM support.cases c
  LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id
  WHERE c.priority = 'HIGH'
)
"""

connection = get_connection()
connection.read_only = True
try:
    with connection.cursor() as cursor:
        cursor.execute("SHOW transaction_read_only")
        read_only = cursor.fetchone()[0]
        cursor.execute("SELECT now()::text, current_setting('TimeZone')")
        t_ref, timezone = cursor.fetchone()
        cursor.execute(BASE + """
            SELECT assigned_agent_id,
                   CASE WHEN assigned_agent_id IS NULL THEN 'Sin asignar' ELSE agent_name END,
                   COUNT(*)
            FROM base WHERE elapsed > INTERVAL '8 hours'
            GROUP BY assigned_agent_id, agent_name
            ORDER BY assigned_agent_id NULLS FIRST""")
        by_agent = [{"assigned_agent_id": key, "label": label, "count": count}
                    for key, label, count in cursor.fetchall()]
        cursor.execute(BASE + """
            SELECT status, COUNT(*),
                   COUNT(*) FILTER (WHERE elapsed IS NULL),
                   COUNT(*) FILTER (WHERE elapsed > INTERVAL '8 hours')
            FROM base GROUP BY status ORDER BY status""")
        by_status = [{"status": s, "high_cases": n, "undetermined": u, "breached": b}
                     for s, n, u, b in cursor.fetchall()]
        cursor.execute(BASE + """
            SELECT COUNT(*) FROM base
            WHERE status IN ('OPEN', 'IN_PROGRESS')
              AND elapsed > INTERVAL '8 hours' - make_interval(mins => %s)
              AND elapsed <= INTERVAL '8 hours' + make_interval(mins => %s)""", (window, window))
        boundary = cursor.fetchone()[0]
        cursor.execute(BASE + """
            SELECT COUNT(*) FILTER (WHERE assigned_agent_id IS NULL),
                   COUNT(*) FILTER (WHERE status = 'CLOSED' AND closed_at IS NULL),
                   COUNT(*) FILTER (WHERE closed_at < created_at)
            FROM base""")
        null_key, closed_without_date, inconsistent = cursor.fetchone()
    connection.rollback()
finally:
    connection.close()

report = {
    "session_read_only": read_only,
    "t_ref": t_ref,
    "session_timezone": timezone,
    "rules": "CLOSED: closed_at - created_at; OPEN/IN_PROGRESS: t_ref - created_at; otros estados: sin regla; > 8 horas",
    "breached_by_agent": by_agent,
    "breached_total": sum(item["count"] for item in by_agent),
    "high_by_status": by_status,
    "high_without_agent": null_key,
    "closed_without_closed_at": closed_without_date,
    "closed_before_created": inconsistent,
    "boundary_window_minutes": window,
    "open_cases_near_threshold": boundary,
}
Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1))
