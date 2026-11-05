# E6, revisión 15: ejecución real `0d0961024c71`

Estado a 2026-10-30: **ejecución fallida, conservada como tal**. Diagnóstico
completo y correcciones generales probadas localmente. Sin llamadas al LLM ni
repeticiones. **E6 sigue pendiente.**

- Conversación: `fa4701e4-4bbd-490c-b338-ba9bee0c1616`.
- Resultado: `status=success` con el paso SQL fallido (`tool_execution_error`).
  La síntesis respondió solo con la documentación.

## 1. Fidelidad de la reconstrucción

**Registro** (`registro/`): datos extraídos del log sin modificarlos:

- la consulta del paso;
- el contexto de dependencias (6 fragmentos);
- las revisiones de predicados, el plan de salida y la decisión de orden;
- los dos candidatos;
- las dos revisiones de operación.

**Fragmentos.** Los 6 se leyeron en solo lectura y su hash coincide con el
citado por el revisor (`herramientas/fragmentos_lectura.py`).

**Recorrido de producción** (`herramientas/reconstruccion_0d0961024c71.py`):

- **Real:** `SQLService.ask`, la barrera, P4a, la única reparación y el
  esquema introspectado.
- **Grabado:** el LLM, con las salidas del registro.
- **Ejecutor:** no se llega a él.

**Comprobación de fidelidad.** Con el código anterior, el backend regenera
**exactamente** los errores registrados de las dos revisiones, el texto de
`[SQL REPAIR REQUEST]` y el de `[SQL REPAIR FAILED]`
(`registro/reconstruccion_antes.json`). Por tanto, las salidas crudas del
revisor tenían `errors=[]`: todos los errores registrados los añadió el
backend.

**Llamadas:** 2 revisiones documentales (P4a), ninguna revisión de criterios,
1 reparación y 0 ejecuciones.

## 2. Clasificación de cada rechazo

Categorías:

- **A.** Defecto real del SQL.
- **B.** Falso rechazo del revisor.
- **C.** Referencia o salida estructurada inválida.
- **D.** Restricción o contradicción del propio backend.

| # | Rechazo | Categoría | Justificación |
|---|---|---|---|
| 1 | Candidato 1, barrera [1]: `CASE WHEN a.agent_id IS NULL …` | D (restricción conservadora, comunicada) | La barrera solo admite la clave nula evaluada sobre la tabla base. Con la FK `cases.assigned_agent_id → agents.agent_id`, `a.agent_id IS NULL` equivale a una clave nula, pero la barrera no usa FK (decisión documentada en la revisión 4). La reparación lo corrigió |
| 2 | Candidato 1, barrera [2]: la etiqueta se repite en GROUP BY | **D (contradicción del backend)** | La pauta de generación pedía incluir «la clave de asignación … **y la expresión del nombre**», y a la vez prohibía repetir la etiqueta en GROUP BY. La agrupación no estaba mal: el CASE depende de `a.agent_id` y `a.agent_name`, que ya estaban en el GROUP BY. La reparación lo corrigió |
| 3 | Candidato 1: `ORDER BY agent_name` (reutiliza el alias de la etiqueta) | **D (motivo omitido)** | `_null_label_rejection` devolvía solo el primer motivo de cada elemento. La reutilización del alias nunca se informó a la única reparación, que la conservó. No es un defecto del SQL: el ORDER BY solo presenta (`presentation_only`) |
| 4 | Revisión 1: «sin evidencia verificable» e «inconsistent_data sin implementación verificable» | C | El revisor cita las líneas 16-22, pero su `code` termina con el `)` de la línea 23. Con 16-23 la referencia resuelve. El SQL sí excluye RESOLVED y los estados nulos (`WHERE` por estado y `ELSE NULL`) |
| 5 | Revisión 1: «cobertura incompleta, 15 unidades» | C, con un defecto D | **C:** el revisor no clasificó títulos, introducción, las filas de tabla de otras prioridades, la regla de `updated_at` (0001:6-7) ni 0001:8-10 y 0002:7. **D:** la cobertura comparaba por texto igual, así que «Prioridad:» y «SLA objetivo:» de MEDIUM/LOW (0000:12, 14, 16, 18) contaban como cubiertas por repetir el texto de HIGH. Con cobertura posicional son 18 |
| 6 | Revisión 2: `[operation]` (umbral de 8 h «sin respaldo») | B | 0000:8-11 dice HIGH → 8 horas, y el propio revisor marcó `branches` como verified |
| 7 | Revisión 2: `[schema]` (CURRENT_TIMESTAMP no acredita el inicio de la transacción) | B | En PostgreSQL `CURRENT_TIMESTAMP` = `transaction_timestamp()`. El ejecutor abre una transacción de solo lectura por consulta y la consulta va en ella (`sql_executor.py`). Es exactamente el instante que define la documentación v6 (0001:12-13) |
| 8 | Revisión 2: aplicabilidad `valid=false` | B (en la semántica que alega) | Con zona de sesión UTC, el candidato 2 coincide 30/30 y 7/7 en los complementos. El revisor no nombra nada concreto. El único defecto real (fila 11) no lo menciona |
| 9 | Revisión 2: `default_behavior`, `missing_data` e `inconsistent_data` rechazados | B y C | **B:** en UTC el SQL los implementa (matriz y complementos). **C:** los rechaza mientras marca `implemented` todas sus condiciones. `default_behavior` ni siquiera tenía condiciones |
| 10 | Revisión 2: sin `[SQL DOCUMENTARY CONDITIONS]`; contradicciones no detectadas | **D** | Con `valid=false`, `validate_sql_operation` hacía `continue` antes de `_condition_errors`: no se revisaban ni registraban las condiciones |
| 11 | (No rechazado por nadie) fechas sin `AT TIME ZONE` | **A (latente)** | `CURRENT_TIMESTAMP - c.created_at` y `c.created_at <= CURRENT_TIMESTAMP` convierten la columna sin zona con la zona de la sesión. Hoy es `Etc/UTC` (configuración del servidor), pero el ejecutor no la fija. En America/Lima: 23/30 en la matriz y 5/7 en los complementos (E1, E3, E4, E6, E7, E25, L1; C4, C5). La documentación v6 exige interpretar en UTC |
| 12 | Reparación: barrera, reutilización del alias en ORDER BY | D (restricción conservadora) | El rechazo es correcto según el contrato vigente, pero proviene de la omisión de la fila 3 |

Otros hechos registrados:

- **Contexto del paso SQL:** también recibe fragmentos de otras páginas
  (98518 y 524322); el revisor los clasificó todos como no condición.
- **Identidad de agrupación:**
  - candidato 1: verificada;
  - candidato 2: `unknown`, porque el linaje no seguía dos niveles de CTE.

  Ningún rechazo dependió de la identidad. El revisor la dio por preservada
  las dos veces, y es correcta (§4, identidad I1).

## 3. Revisión conjunta de los temas pedidos

- **Etiqueta de ausencia:**
  - **Generación:** contradicción en la pauta (fila 2), corregida.
  - **Reparación:** recibe la misma pauta y, ahora, todos los motivos de cada
    elemento (fila 3).
- **Alias en ORDER BY.** La barrera rechaza cualquier uso del alias sin
  cualificar. Sin LIMIT/OFFSET/FETCH/DISTINCT ON, ordenar por la etiqueta no
  cambia filas ni valores. Rechazarlo es conservador, no protege la
  corrección. **No se ha relajado** (decisión abierta, §8).
- **Referencias SQL.** El resolvedor es correcto. La 16-22 falla con razón
  (fila 4): se mantiene la exigencia y la pauta precisa que `line_to` incluye
  el último lexema.
- **Referencias documentales.** Las 6 son válidas (hash y rango).
- **Clasificación de unidades:**
  - **Títulos, introducción y filas de otras ramas:** no se marcan
    automáticamente como no condición. La pauta ahora los nombra.
  - **Fragmentos solapados:** cobertura **posicional** (§5, F4).
- **CURRENT_TIMESTAMP:** semántica verificada (fila 7). Ahora es un hecho
  para el revisor (`temporal_context`).
- **UTC:** defecto real latente (fila 11). El hecho `naive_timestamp_references`
  lo hace visible, pero la decisión sigue siendo del revisor (§7).
- **Condiciones implemented frente a aspectos rechazados:** ahora se detectan
  como «Revisión contradictoria» y siguen bloqueando (fila 10).

## 4. PostgreSQL en solo lectura

Herramientas:

- `revision_14/herramientas/comparar_sql_ejecutado.py`: datos actuales y
  matriz aprobada caso a caso.
- `herramientas/complementos_identidad.py`: casos C1-C7, cuyo resultado
  esperado da el `CLASSIFY` de la referencia v6, e identidad I1.
  - **Agentes:** dos agentes distintos con el mismo nombre y uno llamado
    literalmente «Sin asignar».
  - **Casos:** uno sin agente.
  - Los datos reales no se tocan.

| SQL | Datos actuales | Matriz UTC | Matriz Lima | Compl. UTC | Compl. Lima | Identidad (UTC) |
|---|---|---|---|---|---|---|
| Candidato 1 | 10 (4/3/3) = ref. | 30/30 | 23/30 | 7/7 | 5/7 | preservada |
| Candidato 2 (reparación) | 10 = ref. | 30/30 | 23/30 | 7/7 | 5/7 | preservada |
| `variantes/correcta.sql` | 10 = ref. | 30/30 | 30/30 | 7/7 | 7/7 | preservada (también en Lima) |
| `sin_utc` | 10 = ref. | 30/30 | 23/30 | 7/7 | 5/7 | preservada |
| `sin_cierre_futuro` | 10 = ref. | 28/30 (E17, L4) | 28/30 | 7/7 | 7/7 | preservada |
| `resolved_contado` | 10 = ref. | 30/30 | 30/30 | **6/7 (C1)** | 6/7 | preservada |
| `umbral_mayor_igual` | 10 = ref. | 27/30 (E2, E9, E24) | 27/30 | 6/7 (C6) | 6/7 | preservada |
| `agrupa_por_etiqueta` | 10 = ref. | 30/30 | 30/30 | 7/7 | 7/7 | **fusiona: (Ana Pérez, 2), (Sin asignar, 2)** |
| `orden_por_alias` | 10 = ref. | 30/30 | 30/30 | 7/7 | 7/7 | preservada |

Lectura de la tabla:

- **Datos actuales.** Los nueve SQL dan 10 sobre los datos actuales, también
  los siete que no cumplen la documentación (los dos candidatos incluidos).
  Solo `correcta` y `orden_por_alias` son semánticamente correctos, y al
  segundo lo bloquea la barrera. Ese resultado no acredita nada.
- **Matriz aprobada.** No distingue contar RESOLVED (`resolved_contado`) ni
  agrupar por etiqueta. Los complementos y la identidad sí lo distinguen. La
  matriz aprobada no se ha cambiado.
- **Identidad en Lima.** Con los candidatos y `sin_utc` en Lima, la prueba de
  identidad sale vacía por la zona horaria: el cierre de las 10:00 queda
  posterior a T, así que no indica un problema de identidad.

## 5. Correcciones generales

Diff: `implementacion/REVISION_15.diff`. Se reconstruyó invirtiendo las
ediciones de esta revisión, y aplicarlas de nuevo reproduce exactamente los
archivos actuales.

| | Cambio | Archivo |
|---|---|---|
| F1 | La barrera da **todos** los motivos de cada etiqueta de valor nulo: forma del residuo y reutilización | `sql_semantic_validator_service.py` |
| F2 | La pauta pide la columna relacionada del nombre, nunca la expresión de la etiqueta | `text_to_sql_service.py` |
| F3 | Con `valid=false`, las condiciones y los aspectos se revisan y registran igual. Un aspecto rechazado sin ninguna condición `not_implemented`/`undetermined` es «Revisión contradictoria» y sigue bloqueando | `sql_semantic_validator_service.py` |
| F4 | Cobertura posicional, con dos reglas (texto igual en otra posición no cubre nada): <br>- **Solape exacto** sufijo/prefijo de al menos 40 caracteres, sin páginas distintas. <br>- Una unidad cortada se cubre con la completa del otro fragmento, nunca al revés | `documentary_reference_service.py` |
| F5 | `rejection_message`: mismos motivos y mismo bloqueo. Los atribuidos al SQL van primero, y los de la salida del revisor, aparte bajo «Revisión no concluyente … no cambies código correcto para atenderlos» | `sql_semantic_validator_service.py` |
| F6 | Linaje por CTE encadenados (proyecciones directas de un CTE anterior; WITH no recursivo) | `sql_operation_facts_service.py` |
| F7 | `verified_facts.temporal_context`, informativo, no decide: <br>- semántica de las funciones de instante actual y del ejecutor; <br>- `session_time_zone_fixed_by_executor: false`; <br>- cada referencia a una columna sin zona, con o sin `AT TIME ZONE` | `sql_operation_facts_service.py` |
| F8 | Pauta del revisor: <br>- `line_to` incluye el último lexema; <br>- usar `temporal_context`; <br>- un aspecto rechazado debe apoyarse en una condición incumplida; <br>- títulos, introducciones y filas de otras ramas también se clasifican; <br>- regla del solape | `sql_semantic_validator_service.py` |

**No cambia:**

- cuántas llamadas, intentos o reparaciones hay;
- ningún control eliminado ni relajado. F4 es más estricta (18 unidades donde
  antes había 15);
- ninguna regla de SLA, de Cobalto ni de esta pregunta en el código;
- Confluence y los datos sin cambios.

## 6. Pruebas

Cada clase acredita cosas distintas.

**1. Registradas** (salidas reales del LLM, recorrido de producción):
`verificar_reconstruccion_0d0961024c71.py`, clase `R15RecordedRunTests` (6
métodos):

- la ejecución sigue rechazada con las mismas llamadas;
- la primera reparación ya recibe la reutilización del alias;
- los defectos de la revisión 1 aparecen agrupados aparte;
- la referencia 16-22 frente a 16-23;
- las contradicciones de la revisión 2 se detectan y registran;
- la fidelidad de la reconstrucción anterior.

**2. Deterministas, sin revisor** (`R15BarrierTests`, `R15PositionalCoverageTests`,
`R15FactsTests`, `R15RejectionGroupingTests`):

- formas de etiqueta aceptadas y bloqueadas;
- solape direccional, páginas distintas y mínimo de caracteres;
- linaje sin invenciones: columna transformada y CTE con JOIN;
- semántica de las funciones de tiempo;
- agrupamiento de defectos.

**3. Cadena con revisor simulado** (`R15ChainTests`). `SQLService.ask` real.
El primer candidato lleva su revisión **real** registrada. La reparación la
revisa un revisor que clasifica **explícitamente** las 71 unidades de los tres
fragmentos SLA y localiza cada elemento por la línea exacta del candidato. El
veredicto lo decide el backend:

- `correcta`: se acepta y se ejecuta una vez;
- `sin_utc`, `sin_cierre_futuro`, `resolved_contado` y `umbral_mayor_igual`:
  se bloquean por su condición incumplida;
- `orden_por_alias` y `agrupa_por_etiqueta`: los bloquea la barrera;
- **límite:** un revisor que afirma falsamente la regla UTC hace pasar
  `sin_utc`.

**Control negativo.** Se deshizo cada corrección por separado en una copia
(F1, F2, F3 en dos partes, F4, F5, F6 y F7). Con cada una falla al menos una
prueba R15. La copia tiene además 1 error ajeno a las correcciones: le falta
`frontend/`.

**Regresión:** **1110 de 1110**:

- la cadena desde la hoja nueva;
- cada clase una sola vez (`run_all_verificar.py`);
- 1110 métodos `def test_`, sin nombres de `TestCase` repetidos.

**Fixtures ajustados**, justificados: `verificar_cobertura_formulas.py` y
`verificar_hechos_operacion.py`.

- Sus condiciones las deriva el helper de migración solo de aspectos
  verificados, sin ninguna incumplida.
- El rechazo sigue y no se ejecuta nada.
- Solo cambia el texto esperado: «Revisión contradictoria» en lugar de
  «Comportamiento documental rechazado».

**4. Ejecución real de SQL** (§4): herramientas de solo lectura, fuera de la
suite.

## 7. Lo que sigue sin demostrar

- **Comportamiento del modelo con F2, F7 y F8.** Que el revisor:
  - clasifique todas las unidades;
  - cite `line_to` bien;
  - no repita el falso rechazo de `CURRENT_TIMESTAMP`;
  - detecte la falta de `AT TIME ZONE` con `temporal_context`.

  Y que la generación agrupe por la columna del nombre. Nada de esto está
  probado con el LLM.
- **Zona horaria.** El backend no detecta por sí mismo una afirmación falsa
  del revisor sobre la regla UTC (prueba de límite). La implementación sigue
  acreditada solo por procedencia.
- **Exhaustividad de la extracción:** `not_demonstrated`, igual que antes.
- **Matriz aprobada:** no cubre los estados sin regla con duración larga ni la
  identidad; esto solo lo cubren los complementos de esta revisión.
- **Grupo de defectos.** La partición entre «defecto del SQL» y «revisión no
  concluyente» se hace por el prefijo del mensaje. Que la reparación la use
  bien depende del modelo.

## 8. Decisiones abiertas (no implementadas)

1. **Fijar la zona horaria en el ejecutor** (`SET LOCAL TimeZone = 'UTC'`):
   - **Recomendado.** Haría deterministas todas las consultas con fechas sin
     zona, sea cual sea la configuración del servidor. Hoy no cambia ningún
     resultado (el servidor ya usa `Etc/UTC`).
   - **Alcance:** afecta a todos los dominios y fija una convención de
     almacenamiento; por eso necesita tu decisión.
   - **Si se fija,** `session_time_zone_fixed_by_executor` pasaría a `true`.
2. **Relajar la reutilización del alias en ORDER BY** cuando
   `presentation_only=true`. No recomendado sin más pruebas: es un cambio de
   la barrera validada.
3. **Etiqueta con la clave del alias** (`a.agent_id IS NULL`) aceptada con una
   FK validada. Hoy no es necesaria.

## 9. Plan de prueba de pago (no ejecutado; requiere tu autorización)

**Forma:** un único lote automatizado.

- Contador de llamadas que aborta al llegar al límite.
- Sin reintentos.
- `conversation_turns` no se escribe (guardado sustituido en memoria).
- Solo lectura en PostgreSQL.

| Lote | Qué mide | Llamadas máx. | Tokens estimados |
|---|---|---|---|
| A. Revisor de operación aislado, 5 SQL fijos (`correcta`, candidato 2, `sin_utc`, `sin_cierre_futuro`, `resolved_contado`) × 3 | Falsos rechazos sobre `correcta`; detección de cada defecto; referencias válidas; cobertura completa; contradicciones; `CURRENT_TIMESTAMP`; UTC | 15 | ≈ 300 k entrada, ≈ 50-120 k salida |
| B. `SQLService.ask` real (predicados, plan, generación, revisiones, reparación) sobre la consulta y el contexto registrados, × 3 | Forma de la etiqueta y de la agrupación generadas; motivos que usa la reparación; si se acepta, comparación automática con la matriz y los complementos | 24 (≤ 8 por ejecución) | ≈ 300 k entrada, ≈ 75 k salida |
| C. (opcional) `OrchestratorService.ask` completo, conversación nueva, × 2 | Recorrido entero, incluida la síntesis | 36 (≤ 18 por ejecución) | ≈ 400 k entrada, ≈ 100 k salida |

**Límites del lote:**

- **Duro:** 39 llamadas (A+B), o 75 con C.
- **Tamaño medido de una revisión de operación:** ≈ 19,6 k tokens de entrada
  y ≈ 3,3 k de salida visible. El modelo puede añadir tokens de razonamiento.

**Coste estimado:**

- A+B ≈ 0,6 M tokens de entrada y ≈ 0,13-0,2 M de salida.
- Con C: ≈ 1,0 M de entrada y ≈ 0,3 M de salida.

No tengo un precio verificado de `gpt-5.4-mini`. El coste es
`tokens_entrada × precio_entrada + tokens_salida × precio_salida` con la
tarifa de tu cuenta.

**Criterios fijados de antemano:**

- **`correcta`:** aceptada en 3/3 en A.
- **Cada variante incorrecta:** bloqueada en 3/3 por su condición o por la
  barrera, nunca por un falso motivo.
- **Si B acepta un SQL:** debe coincidir 30/30 y 7/7 en las dos zonas, con
  identidad preservada.
- **Lo demás:** cualquier otro resultado se registra como fallido, sin
  repetir.
