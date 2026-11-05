"""Referencia independiente, de solo lectura, del SLA de Cobalto según la
documentación publicada en la versión 6 de «Cobalto - Gestión de SLA».

Sustituye para nuevas validaciones a
`../../revision_8/herramientas/referencia_sla_lectura.py`, que se conserva sin
cambios como evidencia histórica (aplicaba la versión 5: sin UTC explícito,
sin fechas futuras ni duraciones negativas como inconsistentes).

Reglas aplicadas (texto publicado, escritas a mano desde la documentación, no
desde el SQL generado):
- Instante de referencia: inicio de la transacción de lectura
  (transaction_timestamp()), único y constante en toda la consulta.
- Zona: created_at y closed_at (sin zona) se interpretan en UTC con
  AT TIME ZONE 'UTC', con independencia de la zona de la sesión.
- OPEN / IN_PROGRESS: necesitan created_at; closed_at no interviene (ni en el
  cálculo ni en la consistencia). Creación posterior al instante → duración
  negativa → indeterminado. Si no, instante − creación.
- CLOSED: necesitan created_at y closed_at. Indeterminado si falta una, si el
  cierre es anterior a la creación (negativa), si el cierre o la creación son
  posteriores al instante. Si no, cierre − creación.
- RESOLVED, cualquier otro estado y estado nulo: sin regla → indeterminado.
- Duración exacta (microsegundos), sin truncar ni redondear; incumple si es
  estrictamente mayor que el objetivo (HIGH: 8 horas).
- Los indeterminados no cuentan como incumplidos ni como cumplidos. No se
  corrigen ni sustituyen fechas; updated_at no interviene.

Modos (desde prototype/, sin LLM, sesión READ ONLY con rollback):
    ..\\.venv\\Scripts\\python.exe -I <este script> matriz <salida.json>
        Comprueba la clasificación con la matriz aprobada (filas VALUES, sin
        tablas ni escrituras), con dos zonas de sesión distintas.
    ..\\.venv\\Scripts\\python.exe -I <este script> datos <salida.json> [ventana_minutos]
        Aplica las reglas a los casos HIGH actuales. Solo agregados, claves y
        nombres de agente (datos simulados); nunca credenciales.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from backend.app.repositories.vector_repository import get_connection

TARGET = "INTERVAL '8 hours'"

# Clasificación única, aplicada a una fuente con columnas
# (case_id, assigned_agent_id, agent_name, status, created_at, closed_at).
CLASSIFY = """
WITH params AS (SELECT COALESCE(%(t_ref)s::timestamptz, transaction_timestamp()) AS t_ref),
source AS ({source}),
utc AS (
  SELECT s.*, s.created_at AT TIME ZONE 'UTC' AS created_utc, s.closed_at AT TIME ZONE 'UTC' AS closed_utc,
         p.t_ref
  FROM source s CROSS JOIN params p
),
classified AS (
  SELECT u.*,
    CASE
      WHEN u.status IN ('OPEN', 'IN_PROGRESS') THEN
        CASE WHEN u.created_utc IS NULL THEN 'missing_date'
             WHEN u.created_utc > u.t_ref THEN 'negative_duration'
             ELSE NULL END
      WHEN u.status = 'CLOSED' THEN
        CASE WHEN u.created_utc IS NULL OR u.closed_utc IS NULL THEN 'missing_date'
             WHEN u.closed_utc < u.created_utc THEN 'negative_duration'
             WHEN u.closed_utc > u.t_ref THEN 'closed_after_reference'
             WHEN u.created_utc > u.t_ref THEN 'created_after_reference'
             ELSE NULL END
      ELSE 'status_without_rule'
    END AS undetermined_reason,
    CASE
      WHEN u.status IN ('OPEN', 'IN_PROGRESS') THEN u.t_ref - u.created_utc
      WHEN u.status = 'CLOSED' THEN u.closed_utc - u.created_utc
    END AS elapsed
  FROM utc u
)
SELECT c.*,
  CASE WHEN c.undetermined_reason IS NOT NULL THEN 'undetermined'
       WHEN c.elapsed > """ + TARGET + """ THEN 'breached'
       ELSE 'compliant' END AS outcome
FROM classified c
"""

LIVE_SOURCE = """
SELECT c.case_id, c.assigned_agent_id, a.agent_name, c.status, c.created_at, c.closed_at
FROM support.cases c LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id
WHERE c.priority = 'HIGH'
"""

T = '2026-10-29 12:00:00+00'
# Matriz aprobada (README de propuesta_documentacion_sla, sección 4). Fechas
# almacenadas sin zona, expresadas respecto de T = 2026-10-29 12:00 UTC.
MATRIX = [
    ('E1', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 10:00:00', 'breached'),
    ('E2', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 08:00:00', 'compliant'),
    ('E3', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 08:00:00.000001', 'breached'),
    ('E4', 'CLOSED', '2026-10-29 00:00:00', '2026-10-29 08:40:00', 'breached'),
    ('E5', 'CLOSED', '2026-10-29 07:00:00', '2026-10-29 07:00:00', 'compliant'),
    ('E6', 'CLOSED', '2026-10-29 03:00:00', '2026-10-29 12:00:00', 'breached'),
    ('E7', 'OPEN', '2026-10-29 02:00:00', None, 'breached'),
    ('E8', 'IN_PROGRESS', '2026-10-29 11:00:00', None, 'compliant'),
    ('E9', 'OPEN', '2026-10-29 04:00:00', None, 'compliant'),
    ('E10', 'OPEN', '2026-10-28 00:00:00', '2026-10-28 01:00:00', 'breached'),
    ('E11', 'IN_PROGRESS', '2026-10-29 10:00:00', '2026-10-29 07:00:00', 'compliant'),
    ('E12', 'OPEN', '2026-10-29 11:00:00', '2026-10-29 22:00:00', 'compliant'),
    ('E13', 'CLOSED', '2026-10-29 00:00:00', None, 'undetermined'),
    ('E14', 'OPEN', None, None, 'undetermined'),
    ('E15', 'CLOSED', '2026-10-29 10:00:00', '2026-10-29 07:00:00', 'undetermined'),
    ('E16', 'OPEN', '2026-10-29 15:00:00', None, 'undetermined'),
    ('E17', 'CLOSED', '2026-10-29 10:00:00', '2026-10-29 22:00:00', 'undetermined'),
    ('E18', 'CLOSED', '2026-10-29 13:00:00', '2026-10-30 08:00:00', 'undetermined'),
    ('E19', 'CLOSED', '2026-10-29 14:00:00', '2026-10-29 13:00:00', 'undetermined'),
    ('E20', 'RESOLVED', '2026-10-28 16:00:00', None, 'undetermined'),
    ('E21', 'RESOLVED', '2026-10-28 16:00:00', '2026-10-28 21:00:00', 'undetermined'),
    ('E22', 'CANCELLED', '2026-10-28 16:00:00', None, 'undetermined'),
    ('E23', None, '2026-10-28 16:00:00', None, 'undetermined'),
    ('E24', 'OPEN', '2026-10-29 04:00:00', None, 'compliant'),
    ('E25', 'OPEN', '2026-10-29 03:59:59.999999', None, 'breached'),
    # Límites adicionales de precisión e instante.
    ('L1', 'OPEN', '2026-10-29 03:59:59.999999', '2026-10-29 03:00:00', 'breached'),
    ('L2', 'IN_PROGRESS', '2026-10-29 12:00:00', None, 'compliant'),
    ('L3', 'IN_PROGRESS', '2026-10-29 12:00:00.000001', None, 'undetermined'),
    ('L4', 'CLOSED', '2026-10-29 04:00:00', '2026-10-29 12:00:00.000001', 'undetermined'),
    ('L5', 'CLOSED', '2026-10-29 12:00:00', '2026-10-29 12:00:00', 'compliant'),
]


def matrix_source():
    rows = []
    for index, (_, status, created, closed, _) in enumerate(MATRIX):
        rows.append("(%d, NULL::int, NULL::text, %s, %s, %s)" % (
            index,
            'NULL::text' if status is None else "'%s'::text" % status,
            'NULL::timestamp' if created is None else "'%s'::timestamp" % created,
            'NULL::timestamp' if closed is None else "'%s'::timestamp" % closed))
    return ("SELECT * FROM (VALUES " + ", ".join(rows)
            + ") AS m(case_id, assigned_agent_id, agent_name, status, created_at, closed_at)")


def run_matrix(cursor):
    results = {}
    for zone in ('UTC', 'America/Lima'):
        cursor.execute(f"SET LOCAL TimeZone = '{zone}'")
        cursor.execute(CLASSIFY.format(source=matrix_source()), {'t_ref': T})
        columns = [d.name for d in cursor.description]
        rows = {row[columns.index('case_id')]: dict(zip(columns, row)) for row in cursor.fetchall()}
        results[zone] = [{
            'id': name, 'expected': expected, 'outcome': rows[index]['outcome'],
            'reason': rows[index]['undetermined_reason'],
            'elapsed': None if rows[index]['elapsed'] is None else str(rows[index]['elapsed']),
            'ok': rows[index]['outcome'] == expected,
        } for index, (name, _, _, _, expected) in enumerate(MATRIX)]
    return {
        't_ref': T,
        'all_ok': all(item['ok'] for zone in results.values() for item in zone),
        'session_zone_independent': [i['outcome'] for i in results['UTC']] == [i['outcome'] for i in results['America/Lima']],
        'results_utc_session': results['UTC'],
        'failures': [dict(item, zone=zone) for zone, items in results.items() for item in items if not item['ok']],
    }


def run_data(cursor, window):
    sql = CLASSIFY.format(source=LIVE_SOURCE)
    cursor.execute("SELECT transaction_timestamp()::text, current_setting('TimeZone'), "
                   "current_setting('transaction_read_only')")
    t_ref, zone, read_only = cursor.fetchone()
    cursor.execute(f"WITH r AS ({sql}) SELECT assigned_agent_id, "
                   "CASE WHEN assigned_agent_id IS NULL THEN 'Sin asignar' ELSE agent_name END, "
                   "COUNT(*) FILTER (WHERE outcome = 'breached'), COUNT(*) FILTER (WHERE outcome = 'compliant'), "
                   "COUNT(*) FILTER (WHERE outcome = 'undetermined') "
                   "FROM r GROUP BY assigned_agent_id, agent_name ORDER BY assigned_agent_id NULLS FIRST",
                   {'t_ref': None})
    by_agent = [{'assigned_agent_id': key, 'label': label, 'breached': b, 'compliant': c, 'undetermined': u}
                for key, label, b, c, u in cursor.fetchall()]
    cursor.execute(f"WITH r AS ({sql}) SELECT COALESCE(status, '(nulo)'), outcome, "
                   "COALESCE(undetermined_reason, '-'), COUNT(*) FROM r GROUP BY 1, 2, 3 ORDER BY 1, 2, 3",
                   {'t_ref': None})
    by_status = [{'status': s, 'outcome': o, 'reason': r, 'cases': n} for s, o, r, n in cursor.fetchall()]
    cursor.execute(f"WITH r AS ({sql}) SELECT "
                   "COUNT(*) FILTER (WHERE status IN ('OPEN','IN_PROGRESS') AND closed_at IS NOT NULL), "
                   "COUNT(*) FILTER (WHERE status IN ('OPEN','IN_PROGRESS') AND undetermined_reason IS NULL "
                   "  AND elapsed > " + TARGET + " - make_interval(mins => %(w)s) "
                   "  AND elapsed <= " + TARGET + " + make_interval(mins => %(w)s)), "
                   "COUNT(*) FILTER (WHERE assigned_agent_id IS NULL) FROM r", {'t_ref': None, 'w': window})
    open_with_closed, near_threshold, without_agent = cursor.fetchone()
    breached = sum(item['breached'] for item in by_agent)
    return {
        'session_read_only': read_only, 't_ref': t_ref, 'session_timezone': zone,
        'rules': 'documentación v6: UTC explícito, instante único (inicio de la transacción), fechas futuras y '
                 'duraciones negativas indeterminadas, estados sin regla indeterminados, closed_at ignorado en abiertos',
        'breached_by_agent': by_agent,
        'breached_total': breached,
        'compliant_total': sum(item['compliant'] for item in by_agent),
        'undetermined_total': sum(item['undetermined'] for item in by_agent),
        'high_by_status_outcome_reason': by_status,
        'open_cases_with_closed_at_ignored': open_with_closed,
        'high_without_agent': without_agent,
        'boundary_window_minutes': window,
        'open_cases_near_threshold': near_threshold,
    }


def main():
    mode, output = sys.argv[1], Path(sys.argv[2])
    window = int(sys.argv[3]) if len(sys.argv) > 3 else 120
    connection = get_connection()
    connection.read_only = True
    try:
        with connection.cursor() as cursor:
            report = run_matrix(cursor) if mode == 'matriz' else run_data(cursor, window)
        connection.rollback()
    finally:
        connection.close()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k != 'results_utc_session'}, ensure_ascii=False, indent=1,
                     default=str))


if __name__ == '__main__':
    main()
