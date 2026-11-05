# E6, revisión 12 · implementación de Q1, Q2 y Q4 (alcance conservador)

Estado a 2026-10-29: **implementado; probado localmente con revisores
simulados**.

- Q3 solo se presenta como contrato (más abajo); Q5 no se implementa.
- E6 sigue **sin validación real completa**.
- No hubo llamadas de pago, cambios en `.env` ni accesos a la base activa.
- **Esto no resuelve todo el recorrido.** Ver «Qué cambia para la ejecución
  real».

Origen: `../README.md` (diagnóstico de `0c09a753accd`).

## Q1. Defectos tipados (`issues`)

`SQLOperationReview.issues: [{aspect, entity, reason}]`, con
`aspect ∈ {identity_merge, requested_entity, output_fields, cardinality,
selection, presentation, operation, schema, other}`.

- **Solo se resuelve lo que la prueba demuestra exactamente.**
  - `identity_merge` (la partición de `GROUP BY` fusiona registros de la
    entidad) se resuelve solo con la prueba de Q2 **para esa misma entidad**.
  - Cualquier otro `aspect`, o un `identity_merge` sin prueba para su entidad,
    bloquea como `[aspect entidad] motivo`.
- **`errors` se conserva por compatibilidad** y debe quedar vacío. Todo texto
  en `errors` bloquea siempre, porque su aspecto es desconocido.
- **`valid=false` sin defectos refutados sigue bloqueando**, incluido
  «Operación no validada» cuando no se declara ningún defecto. Solo deja de
  bloquear si todos sus defectos declarados quedan refutados.
- **`formula_checks[].claim`** (`missing_not_excluded`, `treatment_differs`,
  `other` o `null`) tipa el motivo de un `rejected`. Solo
  `missing_not_excluded` es refutable (Q4).

## Q2. Identidad: la prueba prevalece solo sobre «esta agrupación fusiona identidades»

**`_identity_proof(facts, entity)`.** Hay prueba si:

- `grouping_identity.status=verified`;
- el `GROUP BY` principal contiene una columna cuyo linaje es la clave de
  `entity` (FK autorizada);
- y `output_dedup=[]`: no hay `DISTINCT`, `UNION`, `INTERSECT` ni `EXCEPT` en
  el nivel principal. Es un hecho nuevo, porque `DISTINCT` puede volver a unir
  filas de grupos distintos.

**Qué refuta:** el `preserved=false` de `entity_grouping_checks` y los
`issues` `identity_merge` cuya entidad coincide exactamente.

**Qué no refuta** (siguen bloqueando): entidad pedida (`requested_entity`),
campos, cardinalidad, selección, presentación, operación y esquema. Tampoco
`preserved=false` para otra entidad, ni `preserved=true` sin evidencia.

**Registro:** cada contradicción resuelta se imprime como

```
[SQL OPERATION CONTRADICTION RESOLVED] {"source", "aspect", "entity"|"criterion", "claim", "proof"}
```

con la prueba completa: la clave del `GROUP BY` con `base_column`, `via` y
`references`, y `output_dedup`. Si el rechazo queda refutado entero, además se
registra `[SQL OPERATION REVIEW] Rechazo del revisor refutado en todos sus
defectos declarados.`

## Q4. Datos ausentes: solo la propagación de NULL

**Hecho nuevo:** `filter_contexts[].null_propagation`. Es `status=verified`
solo si se cumplen todas estas condiciones:

- **Ramas:** cada rama no residual es una expresión estricta frente a NULL:
  columnas `alias.col`, números, `+ - * /`, paréntesis,
  `EXTRACT(EPOCH FROM …)` y `CURRENT_TIMESTAMP`.
- **Residuo:** es NULL, explícito o implícito.
- **Usos:** cada uso del valor (en línea, o su alias proyectado por un CTE y
  usado en la consulta principal con el calificador de ese CTE) es una
  comparación `valor <op> número` o `número <op> valor`.
- **Contexto del uso:** esa comparación es una conjunción de un `WHERE` sin
  `OR` a ese nivel.

El hecho informa también de `branch_columns` y de
`branch_columns_used_elsewhere`: columnas de las ramas que aparecen fuera de
los `CASE` acreditados. Cualquier otra forma es `unknown`, con su motivo:
`COALESCE`, funciones, `INTERVAL`, columnas sin calificar, `CASE` anidado,
residuo `FALSE`, `NOT`, `OR`, `IS NULL`, comparación con una columna o con un
número negativo, uso en una proyección o un alias de otra relación.

**Refutación de `missing_data` (`_missing_data_proof`).** Un
`missing_data`/`rejected` con `claim=missing_not_excluded` deja de bloquear
solo si se cumple todo lo siguiente:

- todas las entradas de `filter_contexts` tienen `null_propagation` verificado;
- `branch_columns_used_elsewhere` está vacío en todas;
- el propio revisor dio `branches` como `verified`, con evidencia verificable.
  Qué columnas exige la documentación lo juzga el LLM, no esta prueba;
- hay un único criterio documental, para poder atribuirle el `CASE`.

**Qué no demuestra:** nada sobre `inconsistent_data`. El registro lo hace
explícito con `"not_proven": "inconsistent_data"`, e `inconsistent_data`
rechazado bloquea siempre, con cualquier `claim`.

**Pauta del revisor:** con `null_propagation` verificado, un NULL en
`branch_columns` excluye la fila. Eso no acredita los datos inconsistentes ni
que esas sean las columnas que exige la documentación. Se pide `claim` en cada
rechazo.

**La definición de inconsistencia temporal sigue sin precisar.** La
documentación dice «Si faltan las fechas necesarias o son inconsistentes…»,
pero no define qué es inconsistente:

- un cierre posterior al momento de la consulta se cuenta como incumplido
  (probado con datos);
- un caso abierto con fecha de cierre, también (en el diagnóstico);
- no se ha añadido ninguna regla de negocio, y la falta de un contraejemplo del
  revisor no acepta la consulta.

## Q3. Contrato propuesto (no implementado; **sustituido** por `../q3_e_inconsistencia/README.md`)

> Este primer borrador presentaba las comprobaciones de ausencia como si
> acreditaran `not_requested`. Eso no es válido: el contrato vigente las limita
> a degradar a `undetermined` y rotula la interpretación del LLM como tal.

**Principio:** que no haya una cita de orden no demuestra que el usuario no lo
pidiera. Hacen falta tres estados, y solo una decisión acreditada permite
resolver la contradicción con `presentation_only`.

**Campo nuevo en el plan de salida** (`plan_requested_output`):

```
ordering_request: {
  status: "requested" | "not_requested" | "undetermined",
  request_quote: str | null,       # USER_TEXT literal de current_question
  context_source: "current" | "previous_request_output" | null,
  reason: str
}
```

**Validación determinista:**

| Estado declarado | Condición del backend | Estado efectivo |
|---|---|---|
| `requested` | `request_quote` literal en la pregunta actual. Si la referencia remite al turno anterior, debe existir un orden en `previous_request_output` | `requested`; si falla la cita, `undetermined` |
| `not_requested` | **Todas** a la vez: (a) el estado de análisis no tiene un criterio `output` de orden para el ámbito; (b) `previous_request_output` no tiene orden, o la pregunta no es una continuación que lo herede; (c) la pregunta no contiene ningún término de una lista cerrada de orden (`orden*`, `ascendente`, `descendente`, `primero(s)`, `últimos`, `mayor`, `menor`, `ranking`, `top`). Esa lista solo puede degradar a `undetermined`, nunca acreditar | `not_requested` solo si se cumplen todas; si no, `undetermined` |
| `undetermined` | — | `undetermined` |

**Efecto, con un nuevo `aspect` `ordering`** separado de `presentation`:

- **`not_requested` acreditado, `presentation_only=true` y sin cláusulas que
  seleccionen filas:** un `issue` `ordering` se resuelve y se registra con ambas
  pruebas.
- **`requested` o `undetermined`:** el `issue` bloquea, como hoy.
- **Una cláusula que selecciona filas** (`LIMIT`, `OFFSET`, `FETCH` o
  `DISTINCT ON`): nunca se resuelve.

**Riesgos:**

- la condición (a) depende del intérprete de estado, que es un LLM;
- la lista léxica es incompleta por naturaleza. Por eso solo puede degradar.

## Pruebas

**Suite nueva:** `verificar_contradicciones_operacion.py`, la hoja actual de la
cadena, con 20 pruebas.

| Grupo | Casos |
|---|---|
| Contradicciones falsas (resueltas y registradas) | `identity_merge` y `preserved=false` con la clave a través del CTE. `missing_data` con `missing_not_excluded` y su prueba (`branch_columns`, `not_proven`). Solo identidad, sin criterios documentales. Otra conjunción sobre la tabla izquierda no rompe la prueba. |
| Rechazos legítimos (siguen bloqueando) | **Ejecución real tipada:** se resuelve la identidad, pero bloquean `presentation` e `inconsistent_data`. **Los ocho aspectos restantes:** bloquean incluso con la identidad demostrada. **`identity_merge` sin prueba:** otra entidad, sin entidad, `GROUP BY` solo por nombre, `DISTINCT` principal o la entidad del check distinta. **Defectos sin tipar.** **`valid=false` sin defectos:** «Operación no validada». **`missing_data` con otro `claim`** (`treatment_differs`, `other`, `null`). **`missing_data` sin `branches` verificado.** **`missing_data` sin propagación demostrada:** `COALESCE` en el uso, `NOT`, `OR` o una columna usada en otra condición. **`inconsistent_data` con cualquier `claim`.** **Aplicabilidad documental rechazada.** |
| Hechos de Q4 | 4 formas verificadas y 13 `unknown` con su motivo; un residuo no nulo no es un contexto de filtro; columnas usadas en otra parte |
| Con datos (SQLite, segundos enteros) | **Candidato reparado:** excluye las tres fechas ausentes; exactamente 8 h no se cuenta. **Variante con `COALESCE` (`unknown`):** cuenta un caso sin fecha de cierre, así que `unknown` era necesario. **La prueba no cubre los inconsistentes:** el cierre futuro se cuenta. |
| Contrato | `issues`, sus aspectos y `claim` en el esquema; pautas en el prompt y en el mensaje `developer` |

**Ajuste de una prueba anterior**
(`verificar_hechos_operacion.py::test_reviewer_rejection_is_not_overridden`):

- **Qué cambia:** la revisión 11 esperaba el texto «Agrupación sin identidad
  preservada». Con Q2, autorizado expresamente, ese `preserved=false` queda
  refutado por la prueba de identidad, porque el `GROUP BY` contiene
  `oc.assigned_agent_id`, con FK a `support.agents`.
- **Qué no cambia:** el candidato registrado **se sigue rechazando**, por los
  errores sin tipar del revisor y por `missing_data` e `inconsistent_data`
  sin `claim`.
- **Qué comprueba ahora:** esos motivos, que ya no aparece el texto refutado y
  que se registró la contradicción.
- **Ningún otro resultado esperado cambia.**

## Resultados

| Estado | Resultado |
|---|---|
| Anterior (reconstruido con una copia de backend, scripts, suites, frontend y el registro de la revisión 10) | 1011 de 1011 (`estado_anterior.txt`) |
| Revisión 12 | **1031 de 1031**, en la cadena y en todas las clases; sin nombres de `TestCase` repetidos (`regresion.txt`) |

`REVISION_12.diff`: módulo de hechos, validador (modelos, pruebas, decisión y
pautas), ajuste de la suite anterior y la suite nueva.

## Qué cambia para la ejecución real

**Con la salida registrada** de `0c09a753accd`
(`../herramientas/reconstruccion_0c09a753accd.py`, ejecutada otra vez con este
código):

- solo queda refutado el `preserved=false`;
- **siguen bloqueando cuatro causas:** dos errores sin tipar (identidad y
  orden), y `missing_data` e `inconsistent_data` sin `claim`.

**Para que Q1, Q2 y Q4 tengan efecto, el LLM real tiene que:**

- tipar sus defectos en `issues`;
- clasificar como `identity_merge` solo la fusión de la partición;
- marcar `claim=missing_not_excluded`.

**Aun así, la consulta seguiría fallando** si el revisor repite estos rechazos:

- el orden (Q3, no implementado);
- `inconsistent_data`, que depende de una definición documental que no existe.

**Tampoco se resuelven** la copia de `code`, el modo coherente pero incorrecto,
P4 ni que hay 0 casos sin agente en la base activa.

## Límites

- **Revisores simulados:** las pruebas no demuestran cómo tipará el LLM real.
- **Clasificación incorrecta del revisor:**
  - si llama `identity_merge` a un problema de entidad pedida, la prueba de
    identidad lo resolvería. Lo mitiga que la prueba exige la misma entidad
    y que `requested_entity` es otro aspecto, pero no lo impide;
  - en la otra dirección, una mala clasificación solo produce un bloqueo.
- **Análisis léxico y conservador:**
  - `null_propagation` no reconoce formas equivalentes (`INTERVAL`,
    `date_part`, comparaciones con columnas);
  - `output_dedup` solo mira el nivel principal.
