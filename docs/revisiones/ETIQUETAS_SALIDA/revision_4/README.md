# E6, revisión 4: etiqueta de clave nula con columna relacionada (I3)

Estado a 2026-10-29: I3 **corregido; probado localmente**. Sin validación real.
E6 sigue **parcialmente resuelto** (ver "Lo que sigue pendiente").

## Defecto (I3)

- **Pauta de generación** (`text_to_sql_service.SYSTEM_PROMPT`): "Determina
  la ausencia de asignación con su clave nula, no con un nombre nulo". Produce
  `CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar' ELSE a.agent_name END`
  con `LEFT JOIN support.agents a ON c.assigned_agent_id = a.agent_id`.
  Es la forma registrada en `verificar_salida_derivada.GROUP_SQL`.
- **Barrera** (`assert_documentary_case_residuals`, activa con un criterio
  documental): solo eximía el residuo identidad, con `ELSE` igual a la columna
  evaluada. La pauta se rechazaba en la validación y también en la reparación
  explícita, que conserva solo lo que la barrera acepta.
- **Consecuencia:** con un criterio documental, un listado o un conteo con
  "Sin asignar" fallaba con `sql_compilation_error` en lugar de ejecutarse.

Además, la forma registrada usa `AS agent_name` y agrupa por `a.agent_name`.
La detección de reutilización comparaba lexemas, así que `a.agent_name`
contaba como reutilización del alias: era un segundo motivo de rechazo.

## Reproducción (`reproduccion_antes.txt`)

Suite nueva contra el código anterior:

- se rechazaban la forma registrada, las 9 variantes de listado, la
  validación completa (`_execute_checked`) y la reparación;
- los 19 casos adversarios nuevos ya se rechazaban.

## Corrección

### Barrera (`sql_semantic_validator_service.py`)

`_is_residual_identity_label` admite, además del residuo identidad, un
residuo `alias.col` cuando se cumple todo esto:

- la clave evaluada (`WHEN t.clave IS NULL`) está cualificada por **otra**
  relación;
- `alias` se declara una sola vez, en un **LEFT [OUTER] JOIN** de la consulta
  principal, sobre una relación con nombre (no una subconsulta);
- su `ON` es **exactamente** una igualdad `alias.x = t.clave` (o al revés),
  sin `AND`, `OR` ni otras condiciones;
- se mantienen los demás requisitos: una sola rama `IS NULL`, etiqueta de
  texto, elemento completo de la proyección principal y sin reutilización.

La comprobación está en `_left_join_key` y `_is_related_column_residual`.

**Equivalencia acreditada:**

- Si la clave es NULL, `alias.x = NULL` nunca se cumple, así que todas las
  columnas de `alias` son NULL.
- El CASE solo difiere de proyectar `alias.col` en las filas con **clave
  NULL**, donde pone la etiqueta.
- En las demás filas devuelve sin cambios `alias.col`: el dato relacionado, o
  NULL si ese dato es nulo o si la clave no tiene fila relacionada.
- **Clave NULL no equivale a ausencia de fila relacionada.** Una clave no
  nula sin fila relacionada da NULL, no la etiqueta. Que ese caso no pueda
  darse depende de una restricción del esquema (FK validada), no del JOIN.
  Semántica comprobada con datos en `SEMANTICA.md`.
- La rama residual no atribuye ningún valor ni fórmula. Es la misma garantía
  que el residuo identidad, aplicada a la columna relacionada.

### Reutilización (`_result_reused`)

Un identificador precedido de `.` (`a.agent_name`) es una columna de una
relación y nunca el alias de salida (PostgreSQL no admite alias de salida
cualificados), así que no cuenta como reutilización.

- Un uso del alias **sin cualificar** fuera del elemento sigue anulando la
  exención; `alias_igual_a_columna` sigue rechazado.
- Se aplica también al residuo identidad original.

### Generación (`text_to_sql_service.SYSTEM_PROMPT`)

La pauta "clave nula" describe ahora la forma exacta que acepta la barrera:

- `ELSE <alias>.<columna>`;
- `<clave>` cualificada por la tabla base;
- `ON` con una sola igualdad;
- elemento completo del SELECT, sin reutilizar alias, posición ni expresión,
  y agrupando por la clave y la columna relacionada.

### Reparación

No cambia su código. `presentation_expression_starts` usa la misma función,
así que la plantilla conserva la etiqueta solo si la barrera la acepta.

## Lo que no cambia

Siguen rechazados `residuo_otra_columna` y todos los casos adversarios de las
revisiones 2 y 3: 29 de reglas de nulidad y reutilización, numéricas y
`COALESCE(<CASE>, …)`. Ninguna prueba anterior se ha ajustado.

## Pruebas (`verificar_ausencia_relacion.py`, nueva hoja; 16 pruebas)

Las 4 pruebas de semántica con datos se describen en `SEMANTICA.md`.

**Real:** barrera, `presentation_expression_starts`, reparación explícita,
`SQLService._execute_checked` y `SQLService.ask`. **Simulado:** revisores LLM,
`validate_sql` y PostgreSQL.

- **Aceptadas:**
  - la forma registrada (`GROUP_SQL`);
  - 9 variantes de listado: ON invertido, `LEFT OUTER`, `AS`, paréntesis,
    otra unión posterior, `WHERE`/`ORDER BY`/`LIMIT`, tras `WITH`;
  - el inicio de presentación reconocido.
- **Rechazadas (19):**
  - otra columna de la misma relación;
  - `JOIN` e `INNER JOIN`;
  - `ON` con `AND` u `OR`, sobre otra clave, con desigualdad o dentro de la
    misma relación;
  - residuo de otro alias;
  - subconsulta unida;
  - unión dentro de un CTE;
  - clave sin cualificar o del propio alias;
  - residuo calculado;
  - etiqueta numérica;
  - `IS NOT NULL`;
  - varias ramas;
  - `UNION`.
- **Reutilización (7), rechazada:** alias en `ORDER BY` o `GROUP BY`,
  expresión en `GROUP BY`, posición, `DISTINCT`, alias sin cualificar en
  `ORDER BY` y predicado.
- **Ajuste de reutilización:** la columna cualificada homónima del alias se
  acepta, y el uso sin cualificar se sigue rechazando.
- **Recorridos:**
  - la validación completa ejecuta la consulta con la etiqueta;
  - el mismo recorrido bloquea una regla de nulidad antes de la base;
  - la reparación explícita conserva la etiqueta y compila la fórmula con
    `ELSE NULL`;
  - sin `LEFT JOIN` exacto, la reparación rechaza la plantilla.
- **Prompt:** la pauta describe la forma aceptada.

**Resultados (`regresion.txt`):** 939 de 939, en la cadena y en todas las
clases.

Diff aislado: `REVISION_4.diff` (barrera, prompt y suite).

## Límites

- **Ramas explícitas:** su contenido sigue sin acreditarse. Una regla
  documental basada en la clave nula ("sin agente → cola general") puede escribirse con esta forma, igual que con el residuo
  identidad.
- **Cardinalidad:** la barrera no comprueba que `alias.x` sea única. Un
  `LEFT JOIN` uno a muchos multiplica filas, igual que con una proyección
  directa de `alias.col`; ese riesgo es del JOIN, no del CASE.
- **Exención sintáctica y conservadora:** se siguen rechazando formas
  legítimas (`ON` con condiciones adicionales, subconsultas unidas, clave del
  propio alias, varias ramas).
- **Sin validación real:** depende de que el generador produzca la forma y
  de que haya una consulta con criterio documental y etiqueta de clave nula.
  Plan: `VALIDACION_MANUAL.md`.

## Lo que sigue pendiente en E6

- I4: `COALESCE` fuera de la presentación exacta, distinto en la validación
  y en la reparación.
- Contenido de las ramas explícitas.
- Etiquetas legítimas de varias ramas o reutilizadas.
- Validación real.
