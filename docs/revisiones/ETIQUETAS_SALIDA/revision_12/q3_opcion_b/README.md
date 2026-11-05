# E6, revisión 12 · Q3, opción B: orden resuelto por política de interpretación

Estado a 2026-10-29: **implementado; probado localmente con revisores y planes
simulados**.

- Sin validación real; E6 sigue **sin validación real completa**.
- No hubo llamadas de pago, cambios en `.env`, accesos a la base activa ni
  cambios en Confluence.
- `inconsistent_data`: elegida la opción **I2**. No se implementa I3 ni se
  añaden consultas. La propuesta documental está en
  `../propuesta_documentacion_sla/README.md`.

Contrato de origen: `../q3_e_inconsistencia/README.md`, con la opción B que
eligió el usuario.

## Qué se implementa

### 1. Declaración del plan de salida (LLM)

`RequestedOutputPlan.ordering`, con `kind`, `evidence` y `rationale`.

- **`kind`** es una de las cuatro clases: `explicit`, `implicit_selection`,
  `none_by_interpretation` y `undetermined`.
- **`evidence`** contiene `source` y `quote`.
- **`null`** equivale a `undetermined`, para compatibilidad con los planes
  anteriores.
- **Pauta del plan:** agrupar no es ordenar, y no se declara un orden que el
  usuario no pidió.

### 2. Decisión determinista (`ordering_request_service.ordering_decision`)

**Registro:** cada decisión se imprime como `[SQL ORDERING DECISION]`, con
estos campos: `declared`, `effective`, `basis`, la evidencia con `verified`,
`consistency_checks` y `demoted_reason`.

| Declarado | Efectivo |
|---|---|
| `explicit` / `implicit_selection` | El mismo, con `basis=user_literal`, solo si toda la evidencia es literal en la pregunta actual (`USER_TEXT`). Una cita de `previous_request_output` no se puede verificar en el paso SQL: pasa a `undetermined` |
| `none_by_interpretation` | `none_by_interpretation`, con **`basis=llm_interpretation`**, solo si ninguna comprobación lo contradice. Si alguna lo hace, `undetermined` |
| `undetermined`, ausente u otro valor | `undetermined` |

**Comprobaciones de coherencia, que solo degradan:**

- términos de una lista cerrada de ordenación en la pregunta;
- los mismos términos en la salida de esta petición, es decir, en la cita y el
  enunciado de los criterios `output` del estado;
- que la petición anterior declarara una salida (`previous_request_output`), de
  cualquier tipo, porque podría heredarse;
- que no haya contexto de la petición.

**Superarlas no convierte la interpretación en prueba.**

### 3. Contexto por petición y paso (orquestador)

- **Contexto de cada paso:** `_prepare_sql_steps` registra la salida de esta
  petición y si la petición anterior tenía `request_output`
  (`remember_step_context`).
- **Uso del contexto:** `_execute_sql` ejecuta `SQLService.ask` dentro de
  `step_ordering_context(step_id)`.
- **Alcance por petición:** `ask` y `resume_confirmed_query` llevan
  `@ordering_context_scope`, así que cada petición empieza sin contexto y lo
  limpia al terminar.
- **Sin contexto,** por ejemplo en una llamada directa a `SQLService` o en una
  reanudación sin preparación, una interpretación «sin orden» pasa a
  `undetermined`.
- **El contexto no entra en ningún prompt** ni en el JSON del ámbito.

### 4. Transporte de la decisión

- `TextToSQLService.generate` adjunta `_ordering_decision`.
- `SQLService.ask` la traslada al candidato reparado, porque la reparación no
  vuelve a planificar la salida.
- `_execute_checked` la pasa a `validate_sql_operation`, tanto en la ruta
  estructurada como en la de SQL completo (vía `validate_sql_semantics`).

### 5. Issue de orden y resolución por política (`_ordering_policy_basis`)

**Aspecto nuevo:** `OperationIssue.aspect="ordering"`, separado de
`presentation`, que queda para el formato y la legibilidad de etiquetas. Lleva
dos campos:

- `ordering_claim`: `order_not_respected`, `selection_order`,
  `unrequested_order` u `other`;
- `request_quote`: la cita literal del orden que el revisor exige, o `null`.

**Cuándo se resuelve un issue `ordering`:** solo si se cumplen todas estas
condiciones:

1. **El plan:** su decisión efectiva es `none_by_interpretation`, con
   `basis=llm_interpretation`.
2. **El SQL:** tiene `presentation_only=true` demostrado y
   `row_selecting_clauses=[]` (hecho estructural).
3. **El revisor:** su `ordering_claim` es `order_not_respected` o
   `unrequested_order`, y su `request_quote` es `null`.
   - Por prudencia, cualquier cita del revisor bloquea, sea literal o no.

**Cómo se registra:**

```
[SQL OPERATION RESOLVED BY INTERPRETATION POLICY] {"aspect": "ordering", "resolution": "interpretation_policy",
  "not_a_proof": "no demuestra que el usuario no pidiera orden", "basis": {plan_ordering, ordering_context}, ...}
```

- **Otro prefijo que las pruebas:** las pruebas (Q2, Q4) se registran con
  `[SQL OPERATION CONTRADICTION RESOLVED]` y `"resolution": "proof"`.
- **Rechazo resuelto por completo:** si un `valid=false` queda resuelto en
  todos sus defectos, se registra «resuelto … (pruebas o política de
  interpretación)».

**Siguen bloqueando:**

- **por la clase efectiva:** `explicit`, `implicit_selection`, `undetermined` o
  una decisión ausente;
- **por la consulta:** cualquier cláusula que seleccione filas, o la ausencia
  de `ORDER BY`;
- **por el issue:** una cita del revisor, `ordering_claim` `selection_order`,
  `other` o `null`;
- **por el aspecto:** todos los demás, incluidas las etiquetas (`presentation`),
  campos, selección y cardinalidad;
- `valid=false` sin defectos.

## Pruebas (`verificar_orden_interpretacion.py`, nueva hoja; 18 pruebas)

| Grupo | Casos |
|---|---|
| Decisión | **Pregunta de agrupación (E6):** `none_by_interpretation` como interpretación, sin hallazgos. **«Las últimas cinco»:** `implicit_selection` literal; declarada «sin orden» pasa a `undetermined` por «ultimas»; con cita no literal, también. **Orden heredado:** con salida previa, `undetermined`; «en el mismo orden» es `explicit` literal; una cita de la salida previa no es verificable. **Cambio de presentación:** sin salida previa se mantiene; con salida previa o con un criterio de salida que menciona orden, `undetermined`. **«Órdenes de compra»:** falso positivo, `undetermined`. Sin contexto, sin declaración o explícito sin cita: `undetermined`. **Contexto:** solo existe dentro de su petición y su paso. **Construcción desde el estado.** |
| Resolución | `unrequested_order` y `order_not_respected` se resuelven con la etiqueta de política, sin prueba. **Forma tipada de la ejecución real:** identidad (prueba) y orden (política) se resuelven, pero la etiqueta «Sin asignar» (`presentation`) **bloquea**. |
| Bloqueos | `explicit`, `implicit_selection`, `undetermined`, una interpretación degradada por la salida previa y una decisión ausente. La cita del revisor, literal o no. Los `claim` `selection_order`, `other` y `null`. `LIMIT` y la falta de `ORDER BY`. **Ocho aspectos ajenos al orden,** con un motivo que menciona orden y etiquetas. `valid=false` sin defectos. |
| Transporte | El candidato reparado conserva la decisión original. La ruta de SQL completo la pasa a la revisión de operación. El orquestador ejecuta SQL dentro del contexto de su paso, y su código aplica el decorador dos veces y registra el contexto. |
| Contrato | Esquemas del plan y del issue; pautas del plan y del revisor |

**Control negativo:** con `_ordering_policy_basis` forzado a `None`:

- fallan exactamente las 3 comprobaciones de resolución;
- las 5 pruebas de bloqueo siguen pasando (`regresion.txt`).

**Ajuste de una herramienta de prueba:**

- **Qué cambia:** `verificar_aclaraciones.load_code` reconstruye
  `OrchestratorService` desde el AST con un entorno a mano. Como la clase usa
  ahora cuatro funciones de `ordering_request_service`, se añaden **las
  funciones reales** a ese entorno. No tienen efectos externos.
- **Qué no cambia:** ninguna expectativa.

## Resultados

| Estado | Resultado |
|---|---|
| Anterior: Q1, Q2 y Q4 (reconstruido con una copia de backend, scripts, suites, frontend y el registro de la revisión 10) | 1031 de 1031 (`estado_anterior.txt`) |
| Con Q3, opción B | **1049 de 1049**, en la cadena y en todas las clases; sin nombres de `TestCase` repetidos (`regresion.txt`) |

`Q3_OPCION_B.diff` incluye:

- validador: issue, política, registro y transporte;
- plan de salida: modelo, pauta y decisión;
- `SQLService`;
- orquestador;
- módulo nuevo `ordering_request_service.py`;
- herramienta `verificar_aclaraciones.py`;
- suite nueva.

## Qué cambia para la pregunta de E6

**Si el LLM real hace lo siguiente:**

- el plan declara `none_by_interpretation`;
- el revisor tipa el orden como `ordering` sin cita;

**entonces** el defecto de orden de `0c09a753accd` se resuelve y queda
registrado como política.

**La consulta seguiría fallando si:**

- el revisor clasifica la ambigüedad de la etiqueta «Sin asignar» como
  `presentation`, porque bloquea;
- `inconsistent_data` sigue rechazado, porque bloquea hasta que la
  documentación defina la inconsistencia (I2);
- el plan no declara `ordering` o lo declara indeterminado.

**No se ha comprobado en real.**

## Límites

- **La interpretación es del LLM:** el sistema puede aceptar un `ORDER BY` de
  presentación cuando el usuario sí quería otro orden y no lo expresó con los
  términos de la lista. Es el riesgo aceptado con la opción B, y queda
  registrado.
- **La lista léxica** es incompleta y tiene falsos positivos. Solo degrada.
- **Cualquier `request_output` previo degrada,** aunque no fuera un orden. Es
  conservador.
- **Sin el orquestador** (pruebas aisladas o reanudación) no hay contexto, y la
  política no se aplica.
