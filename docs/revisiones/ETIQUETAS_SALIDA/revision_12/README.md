# E6, revisión 12: diagnóstico de la ejecución real `0c09a753accd`

Estado a 2026-10-29: **ejecución real fallida; solo diagnóstico y propuesta**.

- **E6:** sin validación real completa.
- **Sin cambios de producción en este diagnóstico.** No hubo llamadas de pago,
  cambios en `.env` ni accesos a la base activa. No se repite la consulta.
- **Después:** Q1, Q2 y Q4 se implementaron con alcance conservador
  (`implementacion/README.md`). Q3 queda solo como contrato y Q5 no se
  implementa.
- **Herramienta:** `herramientas/reconstruccion_0c09a753accd.py`, que se ejecuta
  sin red con `run_offline.py`. Su salida está en
  `herramientas/salida_reconstruccion.txt`.

## La ejecución

- **Pregunta:** la misma que en `revision_10/`.
- **Respuesta:** `status=success` con `partial_tool_failure`. El paso SQL falló
  (`tool_execution_error`) y solo se respondió la parte documental.
- **Primer candidato:** rechazado por la barrera estructural. El alias
  `agent_name` de la etiqueta se reutiliza en `ORDER BY agent_name`. Además, la
  cita del revisor no era verificable (ver punto 4).
- **Candidato reparado** (CTE `cases_with_sla`, `WHERE cw.elapsed_hours > 8`):
  pasó la barrera y la revisión de criterios. Lo rechazó la revisión de
  operación con cinco errores:
  - dos del modelo: identidad de homónimos o etiqueta «Sin asignar», y
    ordenación;
  - tres añadidos por el backend a partir de la salida estructurada:
    `missing_data` rechazado, `inconsistent_data` rechazado y
    `preserved=false`.

## 1. Contrato reconstruido del revisor de operación

**Exactitud de la reconstrucción:**

- Los dos SQL reconstruidos tienen el mismo `sql_candidate_id` que el registro
  real: `sql-6b2e645f4fa165f4` y `sql-3c8789f2fee567cc`.
- El esquema es el del registro de la revisión 10, con las mismas tablas y FK.
  Esa FK se acreditó con metadatos reales en `revision_4/`.

`verified_facts` del candidato reparado:

| Hecho | Valor | Motivo |
|---|---|---|
| `grouping_identity.status` | `verified` | `cw.assigned_agent_id` → vía `cases_with_sla.assigned_agent_id` → `support.cases.assigned_agent_id`, FK a `support.agents.agent_id` |
| segunda clave | `a.agent_name` (`support.agents.agent_name`) | sin FK; no hace falta |
| `joins[0]` | `left join`, `to_one`, `keeps_unmatched_in_join=true`, `keeps_unmatched_in_result=true` | el `WHERE` solo usa `cw` |
| `joins_multiply_rows` | `false` | |
| `ordering_context` | `order_by=true`, sin cláusulas que seleccionen filas, `presentation_only=true` | |
| `filter_contexts` | un `CASE` con residuo `NULL`, alias `elapsed_hours`, 1 uso, **`context=other`** | el uso es `cw.elapsed_hours > 8`, una comparación, no `expr`/`expr IS TRUE` |

Ningún hecho es `unknown`. El primer candidato tiene los mismos hechos, sin
`via`. No llegó a la revisión de operación.

## 2. Llegada al modelo en el recorrido de producción

La herramienta ejecuta `validate_sql_semantics` →
`validate_sql_operation`, que es la ruta de SQL completo de
`SQLService._execute_checked` (`sql_service.py:145`):

- **El esquema que reciben los hechos es el diccionario de producción.**
  `validate_sql_semantics` usa `build_sql_context` (texto) para el revisor de
  criterios. Como no es un diccionario, `validate_sql_operation` recibe
  `get_domain_schema(domain)` (`sql_semantic_validator_service.py:1179`).
  - En el registro real, la línea `[SQL SCHEMA CACHE] hit domain=cobalto`
    inmediatamente anterior a `[SQL OPERATION REVIEW]` corresponde a esa
    llamada.
  - En la reconstrucción, `get_domain_schema` se llama una vez, para `cobalto`.
- **El contenido llega completo.** El mensaje `developer` capturado contiene
  `verified_facts`, que es idéntico al de la sección 1. El mensaje `user` lleva
  el `sql_candidate_id` del candidato reparado. Las tres pautas de P1–P3 están
  en los mensajes `system`/`developer`.
- **Se reproducen las mismas cinco causas de rechazo.** El backend decide solo
  con `valid`, `preserved` y `assessment`, y no con el texto de los motivos.

**Conclusión:** los hechos llegaron. Dos de ellos acreditaban lo contrario de lo
que rechazó el revisor, y uno (P3) no cubría la forma usada y empujaba hacia el
rechazo.

## 3. Contraste de cada rechazo con los hechos

| Rechazo | Hechos disponibles | Diagnóstico |
|---|---|---|
| **Identidad** («la partición visible depende del nombre», «puede confluir con nombres reales iguales a "Sin asignar"»), y `preserved=false` | `verified` con FK, `to_one`, sin multiplicación; el grupo NULL es otra clave | **El LLM contradice un hecho comprobado** y la pauta explícita «No rechaces la identidad por etiquetas visibles repetidas». En `revision_11` ya se comprobó con datos que las particiones se separan por clave (homónimos y un agente llamado «Sin asignar»). |
| **Ordenación** («`ORDER BY a.agent_name` no ordena por la etiqueta visible») | `presentation_only=true`; la pregunta no pide orden | **El LLM ignora el hecho y la pauta** («Agrupar no es ordenar»). Supone un orden pedido que no existe. |
| **Fechas ausentes** (`missing_data`) | `filter_contexts`: `other` | **Rechazo refutable, pero P3 no lo cubre.** Las ramas son aritmética que propaga NULL (`EXTRACT(EPOCH FROM (a - b)) / 3600.0`), con `ELSE NULL`, y se comparan con `> 8` en una conjunción de un `WHERE` sin `OR`. Una fecha ausente da NULL y el caso no se cuenta (casos 1–3 y estado `RESOLVED`). Sin embargo, P3 solo clasifica como `positive_filter` el uso `expr`/`expr IS TRUE` de un `CASE` booleano. Aquí el `CASE` es numérico y su uso es una comparación, así que el hecho dice `other`. La pauta asociada («NULL o FALSE solo equivale a excluir con `positive_filter`… distingue indeterminado») **apoyaba el rechazo**. |
| **Fechas inconsistentes** (`inconsistent_data`) | ninguno | **Juicio semántico sin contraejemplo.** Los dos casos claramente inconsistentes dan horas negativas y no se cuentan: cierre anterior a la creación (caso 4) y creación posterior al momento de la consulta (caso 5). Hay dos casos que sí se cuentan (6 y 7), pero **la documentación no define qué fechas son inconsistentes** («Si faltan las fechas necesarias o son inconsistentes…»), así que no son contraejemplos respaldados por la regla: ver más abajo. |

**Datos ejecutados** (SQLite; segundos enteros, porque `julianday` en coma
flotante falla en el umbral exacto, como ya se vio en `revision_10`; fecha de
consulta 2026-10-29 12:00):

| Caso | Estado | Horas | ¿Contado? | Qué representa |
|---|---|---|---|---|
| 1 | CLOSED | NULL | no | Falta la fecha de cierre |
| 2 | CLOSED | NULL | no | Falta la fecha de creación |
| 3 | OPEN | NULL | no | Falta la fecha de creación |
| 4 | CLOSED | −9 | no | Cierre anterior a la creación |
| 5 | OPEN | −12 | no | Creación posterior al momento de la consulta |
| 6 | CLOSED | 24 | **sí** | Cierre posterior al momento de la consulta (¿inconsistente?) |
| 7 | OPEN | 36 | **sí** | Abierto, pero con fecha de cierre (¿inconsistente?) |
| 8 | RESOLVED | NULL | no | Estado sin regla documentada |
| 9 | CLOSED | 8 | no | Exactamente 8 h: «estrictamente mayor» |
| 10 | CLOSED | 10 | sí | Control |

**Casos 6 y 7:** son los únicos contraejemplos posibles, y dependen de
interpretar «inconsistentes».

- **Caso 7:** para un caso abierto, la documentación solo usa la creación y el
  momento actual. La fecha de cierre no es una «fecha necesaria».
- **Caso 6:** un cierre futuro es físicamente imposible, pero la documentación
  no lo menciona.
- **Consecuencia:** ni el backend ni el revisor pueden demostrar con la regla
  que estos casos deban excluirse. Si el revisor los considera inconsistentes,
  debería decirlo con un contraejemplo concreto. No lo hizo: su motivo («la
  fórmula no incorpora validaciones explícitas de coherencia temporal») no es
  verificable.

## 4. Error de copia de `code` en el primer intento

- **El defecto reaparece.** En `sla_rule`, el revisor de criterios citó las
  líneas 8–13 con `code` terminado en `END > 8`. El candidato dice
  `END\n  ) > 8`: omitió el paréntesis de cierre.
- **El resolvedor lo rechaza correctamente** («la expresión citada no aparece
  como código en las líneas 8-13»). Con el paréntesis, la misma referencia se
  acepta.
- **No fue decisivo:** la barrera estructural ya rechazaba ese candidato.
- **Es el mismo defecto abierto** de `revision_8`/`revision_9` («copia de
  `code`»). Se mantiene como limitación, sin cambios.

## Propuesta acotada: separar lo demostrable del juicio del LLM

**Qué cambia respecto de P1–P3:**

- P1–P3 solo **informaban** al revisor, y el revisor real ignoró los hechos
  (identidad y orden).
- La propuesta traslada al backend la decisión de **aspectos concretos y
  tipados**, solo cuando una prueba determinista los demuestra. Sin prueba,
  decide el LLM como hasta ahora.
- **No se anula ningún rechazo libre:** un error que no pertenezca a un aspecto
  demostrado sigue bloqueando.

### Q1. Tipar los errores del revisor de operación

Hoy `errors` es texto libre, así que el backend no puede saber a qué aspecto
se refiere cada uno. Propuesta:

- `errors` pasa a ser `issues: [{aspect, reason}]`, con
  `aspect ∈ {identity, ordering, fields, filters, operation, schema, other}`;
- `other` y cualquier aspecto sin prueba siguen bloqueando;
- no hay más llamadas: es el mismo formato estructurado.

### Q2. Identidad decidida por el backend cuando está demostrada

**Prueba** (ya calculada por P1):

- `grouping_identity.status=verified` para la entidad que pide el revisor
  (`grouping_kind=entity`, `entity` igual a `entity` del hecho);
- todos los `JOIN` `to_one`;
- `joins_multiply_rows=false`.

**Efecto:**

- `preserved=false` y los `issues` con `aspect=identity` de **esa entidad** no
  bloquean;
- sigue bloqueando si el revisor dice que la entidad pedida es otra, porque eso
  es un juicio semántico que no se toca;
- el `[SQL OPERATION REVIEW]` registra la discrepancia
  (`identity_overridden_by_proof`).

### Q3. Orden: separar «se pidió un orden» de «el orden selecciona filas»

- **Lo estructural:** que el orden no selecciona filas ya es un hecho
  (`presentation_only`).
- **Lo semántico:** si se pidió un orden. Se declara en el plan de salida
  existente (`plan_requested_output`) con una cita literal de la pregunta
  (`USER_TEXT`), o `null` si no se pidió.
- **Efecto:** con `presentation_only=true` y sin orden pedido, los `issues` de
  `ordering` no bloquean. Con una cita de orden, el revisor decide como hoy.
- **Dependencia del LLM:** que no haya orden pedido lo declara el plan de
  salida, que también es un LLM. La mejora es que esa declaración es verificable
  si existe una cita, y que un orden pedido nunca se ignora.

### Q4. Fechas ausentes: ampliar P3 a la comparación que rechaza NULL

**Hecho nuevo, acotado:**

- `null_rejecting_filter=true` cuando cada uso del valor es una comparación
  simple `valor <op> constante` en una conjunción de un `WHERE` sin `OR` a ese
  nivel (la misma prueba que `positive_filter`, con la comparación);
- y cada rama no residual es **estricta frente a NULL** en las columnas de
  fecha: solo resta, división o multiplicación por constante,
  `EXTRACT(EPOCH FROM …)` o `CURRENT_TIMESTAMP`, sin `COALESCE`, `CASE` anidado
  ni funciones.

**Efecto:**

- con ese hecho, `missing_data` queda demostrado: una fecha ausente da NULL y
  la fila se excluye;
- un `rejected` del LLM en ese aspecto no bloquea, y sin el hecho sigue
  bloqueando;
- también se corrige la pauta actual, que con `other` sugería el rechazo.

**Pruebas:**

- SQLite con los casos 1–3 y 8;
- negativos: `COALESCE(closed_at, created_at)`, `OR`, `NOT (… > 8)`, uso en
  `SELECT`, y `IS NULL` en el `WHERE`.

### Q5. Fechas inconsistentes: el juicio sigue siendo del LLM, pero refutable

- **Sin hecho determinista:** la documentación no define «inconsistentes».
- **Exigencia:** un `rejected` en `inconsistent_data` debe incluir un
  contraejemplo estructurado (`{status, created_at, closed_at}`) y la cita
  documental que lo hace inconsistente.
- **Comprobación del backend:** evalúa la expresión del candidato sobre el
  contraejemplo con un evaluador local limitado al subconjunto de Q4 (sin
  ejecutar SQL en la base). Si no da TRUE, el rechazo queda refutado. Si da
  TRUE (casos 6 o 7), el rechazo se mantiene, porque la interpretación es del
  revisor.
- **Un rechazo sin contraejemplo sigue bloqueando**, para no relajar la
  validación. La propuesta solo da al backend un modo de refutarlo.
- **Alternativa más simple, sin Q5:** documentar que, con la documentación
  actual, `inconsistent_data` depende del juicio del LLM y puede bloquear SQL
  correctos.

### Orden sugerido y alcance

1. **Q1 + Q2 + Q4** resuelven tres de las cinco causas de esta ejecución con
   pruebas demostrables:
   - identidad y `preserved=false`, con Q2;
   - fechas ausentes, con Q4.
2. **La ordenación necesita Q3**, que depende del plan de salida.
3. **`inconsistent_data` solo se resuelve con Q5**, o aceptando la limitación.
4. **Sin Q3 y Q5, la consulta seguiría fallando** si el revisor repite esos
   juicios.

**Límites comunes:**

- los revisores simulados no demuestran el juicio del LLM real;
- Q2–Q4 cambian quién decide un aspecto demostrado, no la calidad del juicio
  semántico restante;
- siguen pendientes la copia de `code`, el modo coherente pero semánticamente
  incorrecto, P4 y que hay 0 casos sin agente en la base activa.
