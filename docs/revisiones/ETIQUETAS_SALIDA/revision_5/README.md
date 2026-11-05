# E6, revisión 5: validación real de I3 fallida y diagnóstico por CASE

Estado a 2026-10-29:

- **Validación real de I3: fallida.** Solo se respondió la parte documental y
  no se ejecutó SQL.
- **Corrección de la representación:** probada localmente. Sin validación
  real.
- **I3:** sigue sin validarse en real.

## 1. Ejecución real (observación)

- **Ejecutada por el usuario,** una vez, en la conversación
  `e2b7fb61-e6fd-4b10-a422-1a9cfc34b34e` (trace `24a41ca92e07`).
- **Pregunta:** la de `../revision_4/VALIDACION_MANUAL.md`.
- **Respuesta:** `status=success`, pero con
  `error.type=partial_tool_failure`. El paso `step_2` (`sql_query`) terminó en
  `tool_execution_error` con el mensaje genérico "No se pudo determinar una
  causa más específica". La respuesta solo explica el SLA (8 horas), con
  `evidence_sufficient=false`.
- **Veredicto:** fallida. Un `success` parcial no supera la prueba.

**Recorrido registrado:**

1. `step_1` (`rag_search`) recuperó la página del SLA.
2. El estado de análisis incluyó `sla_rule` con `origin=documentation`, así
   que la barrera estaba activa.
3. Ruta SQL completa: `[SQL GENERATION MODE] sql`.
4. **SQL 1:** la revisión de criterios fue válida. La barrera lo rechazó
   (`sql.operation_review` terminó en `raised` en 2 ms) con el mensaje
   genérico "Cobertura estructural no acreditada: CASE tiene una alternativa
   residual…".
5. **Única reparación, SQL 2:** la revisión de criterios fue válida y la
   barrera lo rechazó de nuevo. **No quedó ningún registro del motivo.**

Los SQL exactos están en `verificar_reparacion_etiqueta_sla.py` (`SQL_1`,
`SQL_2`).

## 2. Causa observada localmente (`reproduccion_antes.txt`)

Los dos SQL exactos se pasaron a la barrera con un criterio documental, y se
analizó cada CASE con sus funciones reales. Una copia reconstruida de la
barrera anterior reproduce el mensaje genérico del log en los dos SQL.

### SQL 1: tres CASE rechazados

| CASE | Comprobación que falla |
|---|---|
| [1] La etiqueta del `SELECT` (`ELSE a.agent_name`, `LEFT JOIN` exacto) | **Reutilización:** `ORDER BY agent_name` usa el alias de la etiqueta |
| [2] La fórmula del SLA: `WHEN status='CLOSED' THEN … ELSE CURRENT_TIMESTAMP - created_at` | **Residuo sin cobertura:** el `ELSE` extiende la fórmula de los abiertos a cualquier estado distinto de CLOSED. **Rechazo justificado; se conserva.** |
| [3] La copia de la etiqueta en `GROUP BY` | **Fuera de la proyección principal** |

### SQL 2 (reparación): un CASE rechazado

- **La fórmula del SLA** queda sin `ELSE`, con ramas para CLOSED y para
  OPEN/IN_PROGRESS. Es admisible: su residuo es NULL.
- **La etiqueta** (`CASE WHEN sbc.assigned_agent_id IS NULL … ELSE
  a.agent_name END` con `LEFT JOIN support.agents a ON a.agent_id =
  sbc.assigned_agent_id`) cumple la forma de I3, también con el CTE como
  origen.
- **Se rechaza solo por `ORDER BY agent_name`.** En PostgreSQL, ese nombre
  sin cualificar se resuelve primero contra el alias de salida, así que
  ordena por la etiqueta.
- **Contraste:** sin el `ORDER BY`, con `ORDER BY a.agent_name` o con otro
  alias para la etiqueta, la barrera lo acepta. **El CTE no es la causa.**

La reutilización del alias es una **limitación deliberada** de la revisión 2
(`order_by_alias` es un caso adversario). No se amplía la exención.

### Representación contradictoria (defecto)

- **Mensaje único para todos los CASE.** La barrera devolvía el mismo mensaje
  sin decir qué CASE fallaba ni por qué.
  - Aplicado a la etiqueta, ese mensaje ("usa un resultado indeterminado")
    empujaba a convertirla en `ELSE NULL`, es decir, a perder el nombre del
    agente.
  - No mencionaba la reutilización. La reparación corrigió el SLA y el
    `GROUP BY`, pero conservó `ORDER BY agent_name`.
- **Prompt incompleto.** La pauta de generación prohibía reutilizar el alias,
  pero no decía cómo ordenar. El modelo dio a la etiqueta el nombre de una
  columna (`agent_name`) y ordenó por él.
- **Sin registro interno.** El rechazo de la reparación no dejaba ningún
  rastro y solo quedaba el `tool_execution_error` genérico.

## 3. Corrección (sin ampliar exenciones, `REVISION_5.diff`)

1. **Barrera (`assert_documentary_case_residuals`).** Diagnostica **todos**
   los CASE rechazados, numerados y con su motivo, en un único error que
   conserva el prefijo "Cobertura estructural no acreditada".
   - **Etiqueta de valor nulo** (`WHEN col IS NULL THEN '<texto>' ELSE
     <columna>`): recibe el motivo concreto (fuera de la proyección, residuo
     no admitido o resultado reutilizado, nombrando el alias, la posición o
     `DISTINCT`) y la indicación de conservarla, sin sustituirla por NULL ni
     eliminarla (`_null_label_rejection`, `_reuse_reason`).
   - **Cualquier otro CASE:** conserva el motivo de residuo general.
   - **No cambia qué se acepta ni qué se rechaza.**
2. **`SQLService.ask`.** Registra `[SQL REPAIR FAILED] <tipo> <motivo>` cuando
   la reparación se rechaza, y después propaga el error. Los errores del
   proveedor no se registran.
3. **Pauta de generación (`SYSTEM_PROMPT`).** Si se ordena, hay que hacerlo
   por las columnas de origen cualificadas, y la etiqueta debe llevar un
   alias distinto de los nombres de columna. `ORDER BY` por ese alias
   reutiliza la etiqueta y se rechaza.

**Lo que no cambia:**

- no hay reintentos ni excepciones por proyecto;
- no se elimina la etiqueta;
- no cambia el mensaje público del paso (`tool_execution_error`);
- no se toca I4;
- las exenciones son las de las revisiones 2 a 4.

## 4. Pruebas (`verificar_reparacion_etiqueta_sla.py`, nueva hoja; 10 pruebas)

**Real:** la barrera, `validate_sql_semantics`, `validate_sql_operation` y
`SQLService.ask`/`_execute_checked`. **Simulado:** generación, reparación y
revisores LLM (con citas literales del SQL y del documento), `validate_sql`
y PostgreSQL.

- **Rechazos observados:**
  - SQL 1 enumera sus tres CASE con el motivo de cada uno;
  - el rechazo del `ELSE` del SLA se mantiene aunque la etiqueta esté bien;
  - SQL 2 falla solo por la reutilización del alias (no por el SLA ni por el
    CTE);
  - cuatro variantes de SQL 2 se aceptan;
  - la forma admitida usa la ruta de I3.
- **Motivos:**
  - las etiquetas (reutilizada, en `GROUP BY` o con `INNER JOIN`) reciben un
    motivo que pide conservarlas y nunca "usa un resultado indeterminado";
  - las reglas de nulidad, las etiquetas numéricas y los umbrales conservan
    el motivo general;
  - el prompt incluye la pauta de orden.
- **Recorrido completo:**
  - **secuencia registrada** (SQL 1 → reparación SQL 2): falla sin llegar a
    la base. La reparación recibe los tres motivos y `[SQL REPAIR FAILED]`
    registra la reutilización de `agent_name`;
  - **reparación admitida:** se ejecuta una vez, con `sql_repaired=true`, y
    conserva:
    - la selección (`priority = 'HIGH'`, las dos ramas del SLA y
      `> INTERVAL '8 hours'`);
    - la identidad del agente (`GROUP BY sbc.assigned_agent_id, a.agent_name`);
    - la etiqueta solicitada.
- **Pruebas adversarias anteriores:** E6 (29 casos), I3 (19 más 7 de
  reutilización) y la semántica con datos, sin cambios.

**Resultados (`regresion.txt`):** 949 de 949, en la cadena y en todas las
clases.

## Límites

- **Sin validación real de la corrección.** El modelo puede volver a ordenar
  por el alias o a generar otra forma no admitida. Con una sola reparación,
  la respuesta seguiría siendo parcial. Hace falta repetir la pregunta de
  `../revision_4/VALIDACION_MANUAL.md`, una vez y con autorización.
- **Mensaje público genérico.** `tool_execution_error` no distingue un
  rechazo estructural. El motivo concreto solo queda en el log interno
  (`[SQL REPAIR REQUEST]` y `[SQL REPAIR FAILED]`).
- **La reutilización del alias sigue siendo una limitación deliberada.**
  Ordenar por la etiqueta (por ejemplo, para que "Sin asignar" quede en una
  posición concreta) no está admitido.
- **Recorrido completo con SQL de PostgreSQL** (`INTERVAL`,
  `CURRENT_TIMESTAMP`): la ejecución está simulada. La semántica de la
  etiqueta con datos está en `../revision_4/SEMANTICA.md`.
- **Hoy hay 0 casos sin agente** en la base activa: aunque la validación real
  salga bien, el resultado no mostrará la etiqueta.
