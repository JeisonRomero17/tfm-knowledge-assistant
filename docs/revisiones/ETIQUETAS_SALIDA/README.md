# E6: etiquetas de salida y barrera `CASE` documental

Estado: **parcialmente resuelto**, probado localmente (revisores LLM y
PostgreSQL simulados). Sin validación real.

**Revisión 3** (`revision_3/README.md`):

- coherencia con la reparación explícita, que ahora conserva las etiquetas
  de texto aceptadas;
- `COALESCE(<CASE>, valor)` se rechaza como residuo;
- las etiquetas deben ser de texto;
- quedan documentadas las inconsistencias I3 e I4.

## Defecto

Con un criterio documental vigente, `validate_sql_operation` (y la reparación
explícita) llaman a `assert_documentary_case_residuals`. La barrera exige que
la rama residual de **todo** `CASE` sea `NULL` o `FALSE`, o demostrablemente
inalcanzable. Por eso rechazaba también un `CASE` que solo sustituye un valor
ausente:
`CASE WHEN c.assignee IS NULL THEN 'Sin asignar' ELSE c.assignee END`.

## Revisión 1 (retirada)

Eximía cualquier `CASE` de la proyección con condiciones `IS [NOT] NULL` y
resultados literales o columnas. La revisión posterior mostró que reconocía
una forma, pero no demostraba que fuera solo presentación.

Ejecutada contra la suite actual (`revision_2/suite_contra_primera_exencion.txt`),
**aceptaba**:

- **6 reglas documentales basadas en nulidad:**
  - `IS NULL THEN 'Abierto' ELSE 'Cerrado'`;
  - la variante `IS NOT NULL`;
  - un objetivo 24/4 según la nulidad;
  - un residuo con otra columna;
  - un `CASE` de varias ramas;
  - una columna como etiqueta.
- **9 reutilizaciones del resultado:** alias o posición en `GROUP BY` u
  `ORDER BY`, `DISTINCT`, alias igual a una columna filtrada, alias entre
  comillas y alias en `HAVING`.

## Revisión 2 (vigente): residuo identidad

### Distinción que sí se puede justificar con la estructura disponible

La barrera protege la **rama residual**: que no se atribuya un valor o una
fórmula a categorías sin regla. Solo se exime la forma exacta
`CASE WHEN col IS NULL THEN <literal> ELSE col END`. Su residuo **devuelve la
misma columna evaluada, sin cambios**:

- equivale a `COALESCE(col, <literal>)`, que la barrera nunca ha revisado;
- no atribuye nada a las filas no nulas;
- no extiende ninguna rama a su complemento.

**Requisitos adicionales:**

1. Una sola rama `WHEN`, con condición `columna IS NULL`, sin `NOT`, `OR` ni
   comparaciones.
2. `THEN`: un literal de texto o número.
3. `ELSE`: exactamente la misma referencia de columna, sin cálculo, cast ni
   otra columna.
4. Elemento completo de la proyección principal: a profundidad 0, tras
   `SELECT` o una coma, terminado en coma, alias o `FROM`, fuera de
   funciones, agregados, aritmética, predicados y subconsultas. Sin
   `UNION`, `INTERSECT` ni `EXCEPT` en ese nivel.
5. **Sin reutilización del resultado:**
   - su alias no aparece en ningún otro lugar del SQL (`ORDER BY`,
     `GROUP BY`, `HAVING`, `WHERE` ni una columna homónima);
   - no hay posiciones numéricas en `GROUP BY` ni `ORDER BY` de nivel
     principal;
   - no hay `DISTINCT` en la proyección principal.

### Lo que no se acredita

**No se acredita que sea solo presentación.** Una regla documental basada en
nulidad puede escribirse con residuo identidad. Por ejemplo:
"sin responsable → cola general", escrito
`CASE WHEN owner IS NULL THEN 'Cola general' ELSE owner END`.

- **Qué hace la barrera:** acepta esa forma, porque su residuo no atribuye
  nada; el valor 'Cola general' queda en la **rama explícita**.
- **Qué no ha hecho nunca:** validar el contenido de las ramas explícitas.
  `CASE WHEN … THEN <valor documental> ELSE NULL END` ya pasaba antes de E6.
- **Consecuencia:** la exención no amplía lo que la barrera deja sin
  revisar, pero ese riesgo sigue existiendo y **no se considera resuelto**
  por la intervención del revisor LLM.
- **Pendiente:** acreditar el contenido de las ramas explícitas frente a la
  evidencia documental.

### Por qué E6 queda parcialmente resuelto

- **Resuelto:** la etiqueta de un valor ausente con residuo identidad, sin
  reutilización, pasa la barrera y la consulta válida se ejecuta.
- **Siguen rechazados**, aunque podrían ser presentación legítima:
  - etiquetas con varias ramas;
  - `IS NOT NULL` con un residuo distinto de `NULL`;
  - etiquetas ordenadas o agrupadas por su alias o posición;
  - etiquetas con `DISTINCT`.
  - El generador debe usar `COALESCE`, el residuo identidad sin
    reutilización, o dejar la etiqueta fuera del SQL.
- **Pendiente** (descrito arriba): el contenido de las ramas explícitas no
  lo acredita la barrera.

## Pruebas (`verificar_etiquetas_salida.py`, 10 pruebas con subcasos)

**Simulado:**

- respuestas LLM del revisor de criterios y del de operación;
- `validate_sql` estructural;
- `execute_read_only_sql`.

**Real:**

- la barrera;
- `validate_sql_semantics`;
- `validate_sql_operation`;
- `SQLService._execute_checked`.

**Grupos de pruebas:**

- **Aceptadas:**
  - el caso registrado (etiqueta y fórmula documental con `ELSE NULL`);
  - variantes con alias, sin alias, entre paréntesis, con etiqueta numérica,
    tras un `WITH` y con `ORDER BY` por otra columna;
  - `IS NOT NULL … ELSE NULL`, por la regla general.
- **Reglas de nulidad adversarias** (9), todas rechazadas:
  - complemento literal;
  - `IS NOT NULL`;
  - objetivo según la nulidad;
  - residuo con otra columna;
  - residuo calculado;
  - varias ramas;
  - nulidad junto con un valor;
  - `CASE` simple;
  - columna como etiqueta.
  - Además, una etiqueta válida no ampara otro `CASE` con regla de nulidad.
- **Reutilización adversaria** (20), todas rechazadas:
  - alias o posición en `ORDER BY` o `GROUP BY`;
  - posición sin alias;
  - `DISTINCT`;
  - alias igual a una columna filtrada;
  - alias entre comillas;
  - `HAVING`;
  - subconsulta y CTE filtradas;
  - `UNION`;
  - predicado;
  - agregado;
  - aritmética;
  - concatenación;
  - función;
  - `GROUP BY` u `ORDER BY` por la expresión;
  - `JOIN … ON`.
- **Garantías anteriores:** las fórmulas residuales y las clasificaciones
  por umbral siguen rechazadas.
- **Recorrido completo** por `_execute_checked`, con un criterio documental
  (objetivo por banda), evidencia documental en el contrato y respuestas
  coherentes de los dos revisores (citas literales del SQL y del documento):
  - la consulta con la etiqueta se **acepta y se ejecuta**: una llamada a la
    base, con el SQL exacto y las filas devueltas;
  - la evidencia llega a la revisión de operación;
  - el mismo recorrido bloquea antes de la base una regla de nulidad y la
    reutilización por alias.

**Comparación entre versiones** (`revision_2/`):

| Versión de la barrera | Resultado de la suite |
|---|---|
| Original, antes de E6 | Falla en 7 formas válidas, el caso registrado y el recorrido completo |
| Revisión 1 | Falla en 15 casos adversarios y en los 2 bloqueos del recorrido completo |
| Revisión 2 | 10 de 10 |

**Regresión:** 833 de 833, en la cadena y en todas las clases.

## Archivos

- `backend/app/services/sql_semantic_validator_service.py`
- `verificar_etiquetas_salida.py`

`ETIQUETAS_SALIDA.diff`: diff final de E6 frente a la barrera original
(380 líneas). Sustituye al diff de la revisión 1.

## Límites

- **Ramas explícitas:** su contenido no lo acredita la barrera (ni antes ni
  después de E6). Una regla documental basada en nulidad, con residuo
  identidad, pasa esta barrera.
- **Exención sintáctica y conservadora:** puede rechazar presentaciones
  legítimas (varias ramas, orden por etiqueta).
- **Alias:** la detección compara tokens; un alias que coincida con
  cualquier identificador del SQL anula la exención (falso rechazo, no falsa
  aceptación).
- **Sin validación real.**
