# E6, revisión 9: revisión previa de predicados con contrato por modo

Estado a 2026-10-29:

- **Validación real de la revisión 8: fallida** antes de generar SQL. No
  alcanzó ninguna de sus comprobaciones.
- **Corrección:** probada localmente.
- **E6:** sin validar en real. La consulta no se ha repetido.

## 1. Primer fallo real (conservado)

`falla_real_2026-10-29.log`. Conversación
`7bd2a8f3-7f33-4897-a9c4-431416757c67`, trace `7bce64a8f44d`.

- **Respuesta:** `status=success`, pero con `partial_tool_failure`. Solo
  contiene la regla documental; `step_2` falló con `tool_execution_error`
  genérico.
- **Etapa:** `sql.predicate_review` (`raised`), dentro de `sql.generate`.
- No hubo `[SQL GENERATION MODE]`, ni candidatos SQL, ni revisiones SQL, ni
  reparación, ni `[SQL DIAGNOSTICO]`.
- Ninguna línea registró el motivo.

## 2. Reproducción local (`reproduccion_antes.txt`)

Se usó el candidato exacto de `[SQL PREDICATE REVIEW CANDIDATE]`, la
evidencia documental del log y el `review_documentary_predicates` anterior,
reconstruido.

- **El formato anterior aceptaba el candidato.** El modo era una unión libre
  y las listas no tenían restricciones.
- **Las cuatro citas son literales en la evidencia** (lo comprueba
  `test_candidate_quotes_are_literal_so_only_the_mode_contract_fails`).
- **Excepción:** `ValueError: Una regla universal no puede declarar
  dependencias de selección.`
- **Condición exacta:** en `text_to_sql_service.review_documentary_predicates`,
  `item.mode == "universal" and (item.applicability_columns or
  item.selection_criterion_keys)`. El candidato declaraba cuatro columnas y
  `selection_criterion_keys=["priority"]`.
- **Sin diagnóstico:** la excepción salía de `generate()` sin registro y el
  orquestador la clasificaba como `tool_execution_error`.

**El rechazo es correcto.** Una regla universal no puede depender de la
selección.

## 3. Cómo representa el contrato las dos dependencias

| Dependencia | Dónde se representa | En este caso |
|---|---|---|
| Objetivo documental (8 horas) según la prioridad | Revisión previa: `mode` | El criterio vigente `priority` fija un único objetivo, así que corresponde `selection` con `selection_criterion_keys=["priority"]`. **No es `universal`**: el objetivo depende de la prioridad. |
| Fórmula de medición según el estado de cada registro (CLOSED → `closed_at`; OPEN/IN_PROGRESS → instante actual) | **No** en la revisión previa | La conservan el SQL (ramas explícitas), la barrera estructural (sin `ELSE` que extienda la fórmula) y las `formula_checks` de la revisión de operación (`branches`, `default_behavior`, `missing_data`, `inconsistent_data`). |

- **`created_at`, `closed_at` y `status` son columnas de medición**, no de
  aplicabilidad del objetivo.
- **Cambiar `universal` por `selection` no acredita la regla completa:** la
  fórmula por estado se sigue comprobando después. Las pruebas lo confirman:
  la barrera sigue rechazando el `ELSE` del candidato registrado de la
  revisión 6.

## 4. Causa general y corrección (`REVISION_9.diff`)

**Causa.** El formato estructurado de la revisión previa permitía expresar
combinaciones que el backend rechaza siempre, como `universal` con
dependencias, `row_dependent` con claves de selección o `unavailable` con
columnas. La revisión de operación ya restringía cada modo. La revisión
previa es una sola llamada sin corrección, así que una combinación
incoherente terminaba la consulta sin diagnóstico.

**Corrección (sin excepciones por proyecto, criterio, prioridad ni valor):**

1. **Contrato por modo** en `review_documentary_predicates`, el mismo que en la
   revisión de operación:
   - `universal` y `unavailable`: sin columnas ni claves de selección;
   - `selection`: al menos un criterio vigente elegible;
   - `row_dependent`: al menos una columna y ninguna clave de selección.

   Las comprobaciones deterministas siguientes se mantienen intactas.
2. **Descripciones de campo** (`mode`, `applicability_columns`,
   `selection_criterion_keys`). Separan objetivo de medición e indican que
   las ramas de la fórmula se revisan después.
   - **Defecto encontrado y corregido:** al redefinir los campos por modo con
     `create_model` se perdían sus descripciones. Les pasaba tanto a la
     revisión previa como a las variantes de la revisión de operación, cuyo
     esquema no mostraba la descripción de `applicability_columns`. Ahora
     se conservan; las pruebas lo comprueban en los dos esquemas estrictos.
3. **Diagnóstico interno:**
   - `[SQL PREDICATE REVIEW REJECTED]` registra el motivo, la key, el modo,
     las listas declaradas y la ubicación y el tipo de los errores de
     formato. Nunca incluye citas documentales ni datos de registros;
   - `[ORCH STEP ERROR]` registra la clase de la excepción y el tipo
     clasificado de cualquier paso fallido, sin su mensaje.

**Sin cambios:**

- la literalidad de las citas;
- el resto de validaciones;
- llamadas, reintentos y reparaciones;
- el mensaje público (`tool_execution_error`).

**Ajuste justificado de una prueba anterior:** en
`verificar_aplicabilidad_previa.py` (`generator(unavailable=True)`), el
fixture declaraba `unavailable` con
`applicability_columns=['ops.records.band']`, una combinación que la
revisión de operación ya prohibía. Ahora va con `[]`. La intención de la
prueba (una regla `unavailable` detiene la generación) y su resultado no
cambian.

## 5. Pruebas (`verificar_revision_predicados_sla.py`, nueva hoja; 9 pruebas)

- **Candidato registrado:**
  - sus citas son literales;
  - se rechaza con `[SQL PREDICATE REVIEW REJECTED]`, que señala los campos
    `applicability_columns` y `selection_criterion_keys` de la variante
    `universal`, sin texto documental;
  - el formato estricto no admite `universal` con dependencias, pero sí
    `selection` por la prioridad;
  - los dos esquemas conservan la descripción de las columnas.
- **Representación válida:**
  - `selection` con `["priority"]` y sin columnas, o solo con la de
    prioridad, se acepta;
  - `generate()` **continúa hasta la generación SQL** (tres llamadas
    simuladas) en modo `sql`, con la revisión previa en la carga útil;
  - la barrera sigue rechazando el `ELSE` de la fórmula.
- **Rechazos conservados (10 subcasos):**
  - `universal` con columnas o con selección;
  - `selection` sin criterio, con `population` o con la propia regla;
  - `row_dependent` sin columnas o con selección;
  - `unavailable` con columnas;
  - columna no autorizada;
  - cita no literal;
  - además, `unavailable` sin evidencia detiene la generación.
- **Orquestador:** el paso fallido registra la clase y el tipo sin el
  mensaje.

## 6. Resultados

| Estado | Resultado |
|---|---|
| Anterior a esta revisión (reconstruido; copia con backend, scripts, suites y frontend) | 977 de 977 (`estado_anterior.txt`) |
| Revisión 9 | **986 de 986**, en la cadena y en todas las clases; sin nombres de `TestCase` repetidos (`regresion.txt`) |

## Límites

- **Sin validación real.** El formato impide la combinación incoherente, pero
  el modelo puede elegir otra coherente e incorrecta. Por ejemplo,
  `universal` sin dependencias, aunque el objetivo dependa de la prioridad.
  El backend no lo detecta de forma determinista; queda la revisión de
  operación (LLM), que puede rechazar la revisión previa.
- **Dependencia del proveedor:** `minItems`/`maxItems` en el esquema estricto.
  La revisión de operación ya los usa en producción, pero la revisión previa
  con estas restricciones no se ha ejercitado en real.
- **Diferencias pendientes de la revisión 8**, en la sección 7 de su README:
  la copia de `code` por el revisor sigue sin ejercitarse en real.
- **E6 sigue parcialmente resuelto:** I4, ramas explícitas y validación real;
  0 casos sin agente.
