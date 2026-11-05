# E6, revisión 6: segunda validación real de I3 y cita del revisor

Estado a 2026-10-29:

- **Segunda validación real de I3: fallida** (parcial; no se ejecutó SQL).
- **Orden de la validación:** corregido; probado localmente.
- **Defecto de la cita del revisor:** pendiente de decisión (propuesta en la
  sección 5).

## 1. Ejecución real (observación)

Conversación `59cc4196-e8df-4292-a378-7998ff26dbae`, trace `06955e1749cf`, con
la misma pregunta.

- **Respuesta:** `partial_tool_failure`. El paso SQL falló con
  `tool_execution_error` y la respuesta solo contiene el SLA documental.
- **Intento 1:** la revisión LLM de criterios citó, para `sla_rule`,
  `END > INTERVAL '8 hours'`, pero el candidato contiene
  `END\n  ) > INTERVAL '8 hours'`. Error: "sla_rule: evidencia no literal del
  SQL".
- **Reparación:** la petición solo recibió ese error. El candidato 2 quitó la
  etiqueta del `GROUP BY`, pero conservó el `ELSE` temporal y
  `ORDER BY agent_name`.
- **Intento 2:** la misma cita no literal. `[SQL REPAIR FAILED]` (revisión 5)
  registró el motivo.

## 2. Diagnóstico (reproducido localmente)

Reproducido con los dos candidatos exactos y las dos revisiones registradas
(`verificar_evidencia_revisor_sla.py`).

- **Cita:** de los cuatro fragmentos citados para `sla_rule`, solo
  `END > INTERVAL '8 hours'` no es literal, y en los dos candidatos. Con el
  paréntesis (`END ) > INTERVAL '8 hours'`) sí lo sería. **El paréntesis es un
  lexema significativo: no se flexibiliza.**
- **Orden de las comprobaciones (causa):** `validate_sql_semantics` lanzaba el
  error de la revisión de criterios **antes** de `validate_sql_operation`,
  donde está la barrera `CASE`. Por eso la barrera determinista **no se
  ejecutó en ningún intento**, y la reparación no supo que el SQL tenía
  defectos estructurales.
- **Defectos estructurales conocidos** (barrera, sin LLM):
  - candidato 1: tres CASE (etiqueta reutilizada por `ORDER BY agent_name`,
    `ELSE` del SLA y etiqueta en `GROUP BY`);
  - candidato 2: dos CASE (etiqueta reutilizada y `ELSE` del SLA).
  - El revisor consideró cubierto el `ELSE`; la barrera lo rechaza
    igualmente.
- **Responsabilidades:**
  - la cita no literal es un defecto de la evidencia del revisor. No
    demuestra que el SQL sea incorrecto, pero tampoco acredita el criterio,
    así que se sigue rechazando;
  - los defectos estructurales son del SQL, y la reparación debía recibirlos.

`reproduccion_antes.txt`: con el código anterior, la reparación solo recibía
"sla_rule: evidencia no literal del SQL".

## 3. Corrección implementada (`REVISION_6.diff`)

`validate_sql_semantics`, vía SQL completa, con un criterio documental:

1. **La barrera se evalúa antes de la revisión LLM de criterios.** Su
   resultado no depende del revisor, así que un error de la revisión ya no lo
   oculta.
2. **La revisión de criterios se sigue haciendo**, sin llamadas nuevas ni
   reintentos. Si la barrera rechaza, ya no se llega a la revisión de
   operación, igual que antes.
3. **El rechazo reúne todos los diagnósticos, separados:**
   - `Estructura: <barrera, un motivo por CASE>`;
   - los errores de cobertura de los criterios;
   - `Evidencia del revisor: <clave>: evidencia no literal del SQL.`

   `[SQL SEMANTIC REVIEW]` añade `structural_rejection`.

**Sin cambios:**

- la literalidad (`sql_fragment_matches`);
- lo que acepta la barrera;
- el número de reparaciones;
- los prompts;
- la vía estructurada (ya ejecutaba la barrera primero).

## 4. Pruebas (`verificar_evidencia_revisor_sla.py`, nueva hoja; 7 pruebas)

**Real:** barrera, `validate_sql_semantics`, `validate_sql_operation` y
`SQLService.ask`. **Simulado:** generación y reparación, revisores LLM (las
dos revisiones registradas, literales del log), `validate_sql` y PostgreSQL.

- **Literalidad:** solo `END > INTERVAL '8 hours'` no es literal; con el
  paréntesis sí lo es.
- **Defectos estructurales:** los dos candidatos conservan los conocidos y la
  forma admitida no tiene ninguno.
- **Secuencia registrada** (candidato 1, reparación al candidato 2, con las
  dos revisiones del log): falla sin llegar a la base, pero ahora la
  reparación recibe la estructura (tres CASE) **y** la evidencia del revisor,
  separadas. Presupuesto: una revisión de criterios por intento.
- **Recorrido hasta un SQL admitido:** el intento 1 usa la revisión
  registrada. La reparación aborda todos los defectos:
  - ramas documentadas sin `ELSE`;
  - alias `agente`;
  - `ORDER BY a.agent_name`.

  Con una revisión coherente, se ejecuta una vez y conserva la selección
  (HIGH, las ramas del SLA y `> 8 horas`), la etiqueta y la identidad
  (`GROUP BY c.assigned_agent_id, a.agent_name`). Tres llamadas de revisión
  en total.
- **Límite demostrado:** la cita no literal registrada sobre el SQL admitido
  se sigue rechazando y agota la única reparación. El diagnóstico la marca
  como evidencia del revisor, sin estructura.
- **Rechazos conservados:**
  - una cita inventada (`c.status = 'RESOLVED'`);
  - la ampliación documental (`ELSE`) aunque todas las citas sean literales.

**Corrección en la cadena:** la suite definía `RejectionsKeptTests`, el mismo
nombre que una clase de `verificar_identificadores_sintesis.py`. En la cadena
la ocultaba, y sus 4 pruebas dejaban de ejecutarse (952 en la cadena frente a
956 clase por clase). Se renombró a `SLAEvidenceRejectionsKeptTests`. No hay
más nombres duplicados entre suites.

**Resultados (`regresion.txt`):** 956 de 956, en la cadena y en todas las
clases.

## 5. Pendiente: que la cita del revisor no consuma la reparación SQL (propuesta)

Hoy, si el único defecto es una cita no literal del revisor, se gasta la
única reparación SQL. El modelo SQL no puede corregir la cita del revisor y,
en la segunda revisión, la cita puede volver a fallar (es lo que ocurrió). No
se ha implementado porque cambia el contrato o el flujo de revisión.

### Opción A (recomendada): citas por referencia

- **Cómo funciona:**
  - el backend numera las líneas del SQL y se las pasa al revisor;
  - el revisor devuelve referencias (`line_from`, `line_to`) en lugar de
    texto libre en `sql_fragments`;
  - el backend reconstruye el fragmento literal con esas líneas.
- **Ventajas:**
  - literalidad garantizada por construcción, sin flexibilizar lexemas;
  - una referencia inexistente se sigue rechazando;
  - mismo número de llamadas.
- **Coste:**
  - cambia el esquema de `SQLCriteriaReview` y de los fragmentos de
    `SQLOperationReview` (aplicabilidad documental, fórmulas e identidad de
    agrupación), sus prompts y bastantes fixtures;
  - una línea completa puede citar más de lo necesario. Sigue siendo literal,
    pero es menos precisa.

### Opción B (mínima): la corrección única se dedica al revisor

- **Cómo funciona:**
  - solo cuando **el único** defecto es una cita no literal (sin estructura
    ni cobertura), la corrección única no es una reparación SQL;
  - se repite una vez la revisión de criterios, indicando qué fragmentos no
    son literales.
- **Ventajas:** usa una llamada en lugar de tres (reparación y dos
  revisiones), así que no aumenta el presupuesto.
- **Inconvenientes:** es un reintento nuevo, dependiente del modelo, que
  requiere autorización explícita.

### Opción C: limitación aceptada

Documentarlo y no tocar el flujo.

## Límites

- **Sin validación real.** Que el modelo produzca la forma admitida en la
  reparación sigue dependiendo del LLM. Ahora recibe todos los defectos
  conocidos, pero no está garantizado que los corrija.
- **Cita no literal en el SQL bueno:** mientras no se decida la sección 5,
  ese defecto del revisor puede seguir haciendo fallar una consulta correcta.
- **Mensaje público:** sigue siendo el genérico `tool_execution_error`.
- **Hoy hay 0 casos sin agente:** la etiqueta no aparecerá en el resultado
  real.

## Resolución de la sección 5

Opción A implementada en `../revision_7/`: citas por referencia a líneas del
candidato.
