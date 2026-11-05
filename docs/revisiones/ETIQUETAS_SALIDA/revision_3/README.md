# E6, revisión 3: coherencia de la presentación entre generación, validación y reparación

E6 sigue **parcialmente resuelto**. Esta revisión no amplía la validación
general de las ramas explícitas.

## Qué acepta cada ruta

Situación después de esta revisión:

| Forma de presentación | Generación (prompt) | Validación (barrera, con criterio documental) | Reparación explícita (plantilla) |
|---|---|---|---|
| `COALESCE(col, '<texto>')`, elemento completo de la proyección principal, sin reutilizar | Recomendada | Aceptada (la barrera no revisa `COALESCE` sin `CASE`) | **Aceptada** (antes rechazada, I1) |
| `CASE WHEN col IS NULL THEN '<texto>' ELSE col END`, mismas condiciones | Recomendada | Aceptada (revisión 2) | **Aceptada** (antes rechazada, I1) |
| Las mismas formas con una etiqueta **numérica** | — | `CASE`: **rechazada** (antes aceptada); `COALESCE`: aceptada (sin `CASE`) | Rechazada, como ya exigía `verificar_reparacion_explicita.py` |
| `COALESCE(<expresión con CASE>, …, <valor no NULL>)` | — | **Rechazada** (antes aceptada, I2) | Rechazada |
| `CASE WHEN key IS NULL THEN '<texto>' ELSE name END` (pauta "clave nula" de la generación) | Recomendada | Rechazada | Rechazada |
| Etiquetas reutilizadas (alias o posición en `GROUP BY` u `ORDER BY`, `DISTINCT`) | Admitidas por la generación | `CASE`: rechazado; `COALESCE`: aceptado | Rechazadas |
| `COALESCE(col, '<texto>')` fuera de la proyección (por ejemplo, en `GROUP BY` o `WHERE`) | Admitida | Aceptada | Rechazada |

## Inconsistencias demostradas y corregidas

### I1: la reparación no conservaba la presentación

- **Defecto:** la reparación explícita rechazaba cualquier `CASE` o
  `COALESCE` de la plantilla, aunque la validación aceptara esa expresión.
  Una consulta válida que necesitaba reparar su fórmula documental solo podía
  ser rechazada o perder la etiqueta.
- **Corrección:** en la plantilla se conservan exactamente las dos formas de
  presentación que la barrera acepta: la etiqueta de texto con residuo
  identidad y `COALESCE(col, '<texto>')`, en la proyección principal y sin
  reutilizar. Se identifican con `presentation_expression_starts`, la misma
  lógica de la barrera.
- **Sin cambios:**
  - las ramas (`condition_sql`, `result_sql`) siguen sin admitir ningún
    `CASE` ni `COALESCE`;
  - los marcadores `__formula_N__` nunca cuentan como columna;
  - el SQL compilado vuelve a pasar la barrera.

### I2: un `COALESCE` como residuo de un `CASE`

- **Defecto:** la barrera rechazaba `CASE … ELSE 24`, pero aceptaba
  `COALESCE(CASE … END, 24)`, que asigna el mismo valor a las categorías
  residuales.
- **Corrección:** un `COALESCE` cuyo argumento contiene un `CASE` y va
  seguido de un valor que no es `NULL` se rechaza como alternativa residual.
  Los `COALESCE` sin `CASE` no cambian: no se amplía la validación general.

### Etiqueta numérica (endurecimiento)

- **Problema:** `verificar_reparacion_explicita.py` ya rechazaba
  `COALESCE(end_value, 100)` en la reparación. Un número sustituye el dato
  ausente y puede entrar en cálculos o fijar un valor por defecto no
  documentado.
- **Corrección:** las dos formas de presentación exigen ahora un literal de
  texto.
- **Efecto en la suite de E6:** la variante
  `CASE WHEN c.hours IS NULL THEN 0 ELSE c.hours END`, que la revisión 2
  aceptaba, pasa a rechazada (`etiqueta_numerica`).

## Inconsistencias que se mantienen (documentadas, sin corregir)

- **I3:** la pauta de generación "determina la ausencia con su clave nula"
  produce `CASE WHEN key IS NULL THEN 'Sin asignar' ELSE name END`. Con un
  criterio documental, la barrera la rechaza.
  - **Por qué no se corrige:** hacerlo exigiría ampliar la exención a
    residuos con otra columna, lo que reabre el caso adversario
    `residuo_otra_columna`, o cambiar la pauta de generación, que pertenece a
    otro hallazgo.
  - **Consecuencia:** con criterio documental, esa etiqueta hace fallar la
    consulta (y su reparación) en lugar de ejecutarse.
- **I4:** fuera de la presentación exacta, la validación acepta
  `COALESCE(col, '<texto>')` en `GROUP BY` o `WHERE`, y `COALESCE` numéricos
  sin `CASE`; la reparación los rechaza.
  - **Por qué no se corrige:** alinearlas exigiría relajar la protección de
    la reparación o ampliar la validación general de `COALESCE`.
- **Ramas explícitas:** su contenido no lo acredita la barrera (limitación de
  la revisión 2).

## Pruebas (`verificar_presentacion_reparacion.py`, nueva hoja; 8 pruebas)

**Simulado:**

- respuestas LLM: generación inicial, reparación y los dos revisores;
- `validate_sql` estructural;
- PostgreSQL.

**Real:**

- `SQLService.ask`;
- `TextToSQLService.repair`;
- `compile_explicit_case_repair`;
- la barrera;
- `validate_sql_semantics`;
- `validate_sql_operation`.

**Grupos de pruebas:**

- **Recorrido completo de reparación:** la generación inicial tiene una
  fórmula documental con `ELSE 24` y una etiqueta.
  - La barrera la rechaza.
  - La reparación explícita real compila la fórmula con `ELSE NULL`.
  - Las revisiones coherentes citan el SQL compilado.
  - Se ejecuta **conservando la etiqueta**, con la variante `CASE` y con
    `COALESCE`.
  - `sql_repaired=true`, sin `ELSE 24`.
- **La reparación sigue restringida.** Se rechazan:
  - `COALESCE` sobre un marcador;
  - un `CASE` libre en `WHERE`;
  - una etiqueta reutilizada;
  - una etiqueta de regla;
  - `COALESCE` con un marcador como columna;
  - `COALESCE` con tres argumentos;
  - `COALESCE` dentro de una función;
  - una etiqueta con marcador;
  - `CASE` o `COALESCE` en las ramas.
  - Una plantilla rechazada no llega a la base.
- **I2:** tres formas de `COALESCE` como residuo de un `CASE`, rechazadas.
  `COALESCE` sin `CASE` o con respaldo `NULL`, sin cambios.

**Resultados:**

- antes de la corrección: 5 fallos y 1 error (`reproduccion_antes.txt`);
- después: 8 de 8 (`resultado_despues.txt`).
- La primera regresión completa detectó que la versión inicial de esta
  revisión aceptaba `COALESCE(end_value, 100)` en la reparación. Se corrigió
  exigiendo una etiqueta de texto; no se modificó esa prueba.
- **Regresión:** 841 de 841 al cerrar esta revisión.

**Ajustes de fixtures (justificados):**

- `coherent_reviews` admite el fragmento citado: tras la reparación, los
  revisores coherentes deben citar la fórmula compilada.
- El resultado simulado de la base incluye `tables_used`, como el ejecutor
  real.

## Archivos

- `backend/app/services/sql_semantic_validator_service.py`
- `backend/app/services/explicit_case_repair_service.py`
- `verificar_etiquetas_salida.py`
- `verificar_presentacion_reparacion.py`

Diff: `REVISION_3.diff` (498 líneas).
