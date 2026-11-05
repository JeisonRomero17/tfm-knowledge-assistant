# E5/R1 — Comprobaciones con datos reales

Ninguna de estas comprobaciones modifica datos. Las consultas de referencia
son `SELECT` de solo lectura.

**Estado:** E5/R1 tiene validación real parcial. Siguen pendientes C y A.

- E está validada en el ejecutor, `[RESULT SIZE]`, el aviso y la redacción
  corregida.
- El contrato de `evidence_sufficient` ante resultados truncados está
  pendiente de definir (`docs/revisiones/EVIDENCE_SUFFICIENT/`).

- **E: truncado del backend validado en ejecución real, en el ejecutor,
  `[RESULT SIZE]` y el aviso** (trace `27c2861eeea5`, pregunta "Lista todos
  los intentos de movimiento de Boreal.").
  - **SQL:** ruta estructurada,
    `SELECT "attempt_id" FROM public.movement_attempts;`, sin `LIMIT`.
    Es válida para E.
  - **Filas:** 100 (`attempt_id` 1 a 100).
  - **`[RESULT SIZE]`:** `measures=result_rows`, `returned_count=100`,
    `total_count=null`, `total_known=false`, `truncated=true` y
    `metadata_consistent=true`.
  - **Aviso determinista:** "**PostgreSQL · boreal:** la herramienta recuperó
    solo las primeras 100 filas del resultado; el total no se calculó."
  - **Sin conteo adicional:** no se ejecutó otro `COUNT`, y la respuesta no
    afirma ningún total.
  - **`evidence_sufficient=false`:** lo decidió el modelo ante una evidencia
    parcial para una petición de "todos". Se registra, pero no se evalúa como
    defecto.
  - **Truncado real:** `truncated=true` significa que el ejecutor obtuvo una
    fila más del límite (`fetchmany(max_rows + 1)`), así que existen más filas.
    El total de la base no forma parte de la evidencia de esta petición y no
    debe usarse para validarla.
  - **Defectos de redacción detectados en la respuesta del modelo:**
    1. Confundió truncado con indeterminado: escribió "no puede confirmarse si
       existen más intentos", cuando `truncated=true` lo confirma. Lo
       desconocido es solo el total.
    2. Confundió filas recuperadas con elementos enumerados: escribió "Se
       listaron **100** intentos", pero solo resumió el rango de
       identificadores, sin enumerarlos.

    Se corrigieron las reglas generales de síntesis
    (`SYNTHESIS_SYSTEM_PROMPT`, "TAMAÑO DE LOS RESULTADOS"), con pruebas
    simuladas en `verificar_sintesis_truncado.py`.
  - **Repetición con las reglas corregidas: redacción validada en ejecución
    real** (trace `fa896709e3e3`, conversación nueva `bc42051b-…`).
    - Mismo SQL, mismas 100 filas y el mismo `[RESULT SIZE]` 100/null/true, y
      el aviso determinista es idéntico.
    - Respuesta: "Se recuperaron **100 intentos de movimiento** … La lista
      está truncada, por lo que existen más registros además de los
      recuperados y no se conoce el total completo."
      - Afirma que hay más registros y que el total es desconocido. Ya no
        dice "no puede confirmarse si existen más".
      - Atribuye 100 a lo recuperado ("Se recuperaron"), no a lo listado.
      - No afirma ningún total.
    - `evidence_sufficient=true`. En la ejecución anterior equivalente fue
      `false`; esta discrepancia se analiza por separado en
      `docs/revisiones/EVIDENCE_SUFFICIENT/`.
- **Conteo agregado sin filtro, seguimiento de E: validado en ejecución
  real** (trace `b2f9e46b611a`, misma conversación).
  - **Pregunta:** "¿Cuántos intentos de movimiento hay en total en Boreal?".
  - **Estado de análisis:** la revisión de alcance devolvió `same_selection`
    y la decisión fue `follow_up` con `changes=[]`.
  - **SQL:** ruta estructurada,
    `SELECT COUNT(*) AS count FROM public.movement_attempts;`, con filas
    `[{"count": 101}]`.
  - **`[RESULT SIZE]`:** `returned_count=1`, `total_count=1`,
    `truncated=false` y `metadata_consistent=true`. Ese 1 son filas del
    resultado.
  - **Respuesta:** "**101** intentos de movimiento en total en Boreal", sin el
    bloque de límite.
    - El 101 es válido porque procede de la evidencia de esta misma petición
      (el valor calculado dentro de la fila).
    - El listado anterior no podía afirmarlo, y no lo hizo.
    - El conteo confirma a posteriori que el truncado del listado era real:
      101 es más que 100.

- **B: validada en ejecución real** (trace `9dc7ebf9b95a`). El primer intento
  había fallado en la preparación del estado de análisis; la causa se corrigió
  en `docs/revisiones/SALIDA_PETICION/`. Contraste de la repetición:
  - **Estado de análisis:** `[ANALYSIS STATE] Decisión` registró `mode=new`,
    `population` como `kind=membership` y el orden con el límite en una sola
    clave `order_and_limit` con `kind=output`. Los criterios guardados se
    limitan a `population`; la salida quedó en `request_output` y no aparece
    en el JSON de criterios enviado a SQL.
  - **SQL:** ruta libre, porque el plan de salida declaró
    `unsupported_features=["descending_order"]`:
    `SELECT i.invoice_id, i.issue_date FROM public.invoices AS i ORDER BY i.issue_date DESC LIMIT 3;`.
    Es válida para B porque contiene `LIMIT 3`.
  - **Filas:** 3 (`invoice_id` 30, 29 y 28).
  - **`[RESULT SIZE]`:** `measures=result_rows`, `returned_count=3`,
    `total_count=3`, `total_known=true`, `truncated=false` y
    `metadata_consistent=true`. Coincide con el número de filas.
  - **Respuesta:** enumera las tres facturas sin afirmar un total de la
    población y sin el bloque de límite. La evidencia no contenía un conteo de
    la población, así que tampoco debía afirmarlo.
  - **Discriminación:** la prueba distingue porque la población tiene 30
    facturas (dato del conteo siguiente), más de 3.
- **Conteo agregado sin filtro, seguimiento de B: validado en ejecución
  real** (trace `2454c131c1e0`). No es la comprobación C, que filtra por
  estado rechazado y sigue pendiente.
  - **Pregunta:** "¿Cuántas facturas hay en total en esa misma población, sin
    limitar el resultado a las 3 mostradas?".
  - **Estado de análisis:** la revisión de alcance devolvió `same_selection`
    y la decisión fue `follow_up` con `changes=[]`. El estado resultante solo
    contiene `population` y no incluye `request_output`, así que no heredó el
    límite del listado anterior.
  - **SQL:** ruta estructurada,
    `SELECT COUNT(*) AS count FROM public.invoices;`, con filas
    `[{"count": 30}]`.
  - **`[RESULT SIZE]`:** `returned_count=1`, `total_count=1`,
    `total_known=true`, `truncated=false` y `metadata_consistent=true`. Ese 1
    son filas del resultado, no facturas.
  - **Respuesta:** según el informe del usuario, indica 30 facturas y no 1.
    El JSON de esta respuesta no se adjuntó, pero el log es coherente:
    `[SYNTHESIS DIAG]` usó `step_1_sql`.
  - **Contexto:** las ejecuciones de B, del conteo y la repetición de D se
    hicieron en la misma conversación (`152b1cce-…`).
- **D: validada en ejecución real** (pregunta: "Muéstrame las facturas de
  Atlas cuyo importe total sea negativo.").
  - El SQL ejecutado fue
    `SELECT i.invoice_id, i.total_amount FROM public.invoices AS i WHERE i.total_amount < 0;`.
  - `[SQL DIAGNOSTICO].rows=[]`.
  - `[RESULT SIZE]` mostró `measures=result_rows`, `returned_count=0`,
    `total_count=0`, `total_known=true`, `truncated=false` y
    `metadata_consistent=true`.
  - `[SYNTHESIS DIAG]` mostró `empty_result=true` y
    `evidence_sufficient=true`.
  - La respuesta indica que no hay facturas y no contiene el bloque de límite.

  Alcance de lo validado:
  - **Ruta usada:** SQL libre (`[SQL GENERATION MODE] sql`), elegida por el
    plan de salida (`derivation: "expression"`), no la ruta estructurada.
  - **Pendiente en real:** las constantes semánticas del compilador
    estructurado (`docs/revisiones/VALORES_SEMANTICOS/`). Solo están cubiertas
    por pruebas automatizadas con servicios simulados.
  - **Conversación reutilizada:** se usó la misma conversación que el intento
    fallido anterior. El estado guardado ya contenía `amount_total_negative`
    y la decisión fue `follow_up` sin cambios. Como la pregunta era idéntica,
    no altera la selección.

## Preparación común

1. **Estado de la base:** el repositorio no contiene el DDL de
   `assistant_config.conversation_turns`, pero eso no indica si la tabla
   existe en la base activa. Compruébalo antes de interpretar los avisos:

   ```powershell
   docker exec tfm_postgres psql -U tfm_user -d tfm_prototype -c "SELECT to_regclass('assistant_config.conversation_turns');"
   ```

   - Si devuelve el nombre de la tabla, no debe aparecer el aviso
     "No fue posible guardar el contexto…". Si aparece, anótalo como
     incidencia aparte de E5/R1.
   - Si devuelve vacío, ese aviso es esperable y tampoco forma parte de E5/R1.
2. **Dependencias externas:** cada consulta construye el catálogo consultando
   Confluence y Monday, también las de solo SQL (hallazgo E1). Si alguno de
   los dos falla, la consulta falla antes de llegar a la herramienta y la
   comprobación no es válida.
3. **API con log capturado:** desde `prototype/`, en una terminal aparte:

   ```powershell
   ..\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 2>&1 | Tee-Object -FilePath "$env:TEMP\e5r1_uvicorn.log"
   ```

   En PowerShell 5.1 las líneas de `logger.warning` se muestran como errores
   rojos porque se escriben en stderr; es solo la presentación. Espera a ver
   `[STARTUP] Backend listo`.
4. **Envío de cada pregunta:** usa una conversación nueva cada vez (sin
   `conversation_id`):

   ```powershell
   $body = @{ question = "<PREGUNTA>" } | ConvertTo-Json
   Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/query" -Method POST `
     -ContentType "application/json; charset=utf-8" `
     -Body ([Text.Encoding]::UTF8.GetBytes($body)) | ConvertTo-Json -Depth 8
   ```

5. **Consultas de referencia:**
   `docker exec tfm_postgres psql -U tfm_user -d tfm_prototype -c "<SQL>"`

### Qué revisar en el log

- `[ORCH] Plan generado`: herramienta, `domain`, `query` y `filters` de cada
  paso.
- `[SQL DIAGNOSTICO]`: `generated_sql`, `columns` y `rows` del paso SQL.
- `[RESULT SIZE]`: una línea por resultado de Monday o SQL, con `measures`,
  `returned_count`, `total_count`, `total_known`, `truncated` y
  `metadata_consistent`. Es exactamente el resumen que recibe la síntesis.
- `[SYNTHESIS DIAG]`: identificadores de evidencia y `evidence_sufficient`.

### Qué revisar en la respuesta

- `status`, `evidence_sufficient` y `error`.
- `answer`: si aparece o no el bloque
  **"Resultados limitados o no confirmados"**.

**Regla general:** una cantidad presentada como total solo es válida si la
evidencia de esa misma petición la contiene, ya sea `total_count` en
`[RESULT SIZE]` con `measures=population_matches`, o un valor calculado dentro
de las filas de `[SQL DIAGNOSTICO]`. Las consultas de referencia sirven para
detectar números inventados. Que la respuesta coincida con una referencia
ejecutada aparte no valida un total que no estaba en la evidencia.

---

## A. Monday: búsqueda textual con más coincidencias que `top_k`

**Disponibilidad:** el orquestador usa `top_k=5`. En la exportación local
(`data/monday/monday_export.json`) ningún tablero tiene más de 5 elementos.
Solo es posible si el tablero real tiene más de 5 elementos cuyo nombre o
descripción contengan la misma palabra completa.

1. **Antes de lanzarla:** en el tablero real, cuenta esos elementos. Ese
   recuento es N, y la prueba solo sirve si N es mayor que 5.
2. **Pregunta:** `¿Qué tareas de <proyecto> mencionan <palabra>?`
3. **Validez:** `[ORCH] Plan generado` debe tener `tool=monday_search`,
   `query` con la palabra y `filters=[]`. Con filtros, la consulta va por
   `search_by_column_filters`, que no trunca, y la prueba no vale.
4. **Comportamiento esperado:**
   - `[RESULT SIZE]` muestra `measures=population_matches`, `returned_count=5`,
     `total_count=N`, `truncated=true` y `metadata_consistent=true`.
   - `answer` contiene "**Monday · <proyecto>:** la herramienta recuperó 5 de
     N elementos." y presenta el listado como parcial.

## B. SQL: listado limitado explícitamente

1. **Referencia:** `SELECT COUNT(*) FROM public.invoices;`. La prueba solo
   discrimina si el resultado es mayor que 3.
2. **Pregunta:** `Muéstrame las 3 facturas de Atlas con la fecha de emisión más reciente.`
3. **Validez:**
   - `[SQL DIAGNOSTICO].generated_sql` contiene un `LIMIT 3` o equivalente.
   - En `[ANALYSIS STATE] Decisión`, el orden y el límite aparecen con
     `"kind":"output"`, y los criterios de selección se limitan a la
     población.
   - Si la preparación falla (`[ANALYSIS STATE] Step=… no preparado`), la
     prueba no alcanzó la herramienta y no valida E5/R1.
4. **Comportamiento esperado:**
   - `[RESULT SIZE]` muestra `measures=result_rows`, `returned_count` igual al
     número de filas de `[SQL DIAGNOSTICO].rows`, `total_count` igual a
     `returned_count`, `truncated=false` y `metadata_consistent=true`.
   - No aparece el bloque "Resultados limitados o no confirmados", porque el
     resultado del SQL llegó completo.
   - **Total de facturas:** si `generated_sql` y `columns` no incluyen un
     conteo de la población (por ejemplo una columna `COUNT(...) OVER ()`),
     la evidencia no contiene ese total y la respuesta no debe afirmar
     ninguno. Un total en la respuesta es un fallo aunque coincida con la
     referencia. Si la evidencia sí incluye esa columna, el total afirmado
     debe ser el valor de esa columna.
   - La respuesta no debe decir que Atlas tiene 3 facturas.

## C. SQL: conteo agregado

1. **Referencia:** `SELECT COUNT(*) FROM public.invoices WHERE status = 'REJECTED';`
2. **Pregunta:** `¿Cuántas facturas de Atlas están en estado rechazado?`
3. **Validez:** `generated_sql` filtra por `status = 'REJECTED'` y agrega con
   `COUNT`.
4. **Comportamiento esperado:**
   - `[SQL DIAGNOSTICO].rows` trae una fila con el valor calculado.
   - `[RESULT SIZE]` muestra `returned_count=1`, `total_count=1` y
     `measures=result_rows`. Ese 1 son las filas del resultado, no facturas.
   - El número de la respuesta es el valor calculado dentro de la fila, que
     debe coincidir con la referencia, y nunca el 1 de `returned_count`.
   - No aparece el bloque de límite.

## D. Resultado vacío

1. **Referencia:** `SELECT COUNT(*) FROM public.invoices WHERE total_amount < 0;`.
   La restricción `chk_invoice_amount` impide importes negativos, y la
   referencia confirma el vacío.
2. **Pregunta:** `¿Qué facturas de Atlas tienen un importe total negativo?`
3. **Validez:** el primer intento real (con la variante "Muéstrame las
   facturas de Atlas cuyo importe total sea negativo.") falló en la
   compilación sin llegar a SQL. La causa se corrigió en
   `docs/revisiones/VALORES_SEMANTICOS/`. Repite D con el backend reiniciado.
   Comprueba en `[SQL STRUCTURED INPUT]` que la condición sobre
   `total_amount` lleve `value_source=derived` o una cifra literal que figure
   en el criterio. Si aparece `[SQL REPAIR REJECTED]` o
   `[SQL COMPILE FAILURE]` sin una reparación válida, la prueba no alcanzó la
   herramienta.
4. **Comportamiento esperado:**
   - `[SQL DIAGNOSTICO].rows` es `[]`.
   - `[RESULT SIZE]` muestra `returned_count=0`, `total_count=0`,
     `truncated=false` y `metadata_consistent=true`.
   - La respuesta indica que no se encontraron facturas y
     `evidence_sufficient=true`.
   - No aparece el bloque. Si aparece "no se pudo confirmar", el productor no
     declaró su contrato.

## E. (Opcional) Truncamiento del backend a 100 filas

**Disponibilidad con los datos actuales:**

- **Con facturas no es posible.** `public.invoices` tiene 30 filas (conteo
  real anterior), y el ejecutor solo trunca a partir de 101.
- **Candidata por lectura de código:** `public.movement_attempts` (Boreal).
  Según `scripts/seed_operational_data.py`, cada uno de los 50 movimientos
  genera entre 1 y 3 intentos (`(index % 3) + 1`), lo que da 101 filas.
  - Ninguna otra tabla autorizada supera 100 filas en el seed:
    `invoice_items` ≈ 90, `case_events` ≈ 88, `processing_attempts` ≈ 75,
    `inventory` 60, `movements` 50, `support.cases` 40.
  - **Supuesto pendiente:** el seed no prueba el contenido actual de la base.
    Antes de lanzarla, confirma la referencia de solo lectura
    `SELECT COUNT(*) FROM public.movement_attempts;`. La prueba solo es válida
    si devuelve más de 100.
  - **Pregunta candidata:** `Lista todos los intentos de movimiento de Boreal.`
    Aplican los mismos criterios de validez de abajo: sin un `LIMIT` que
    impida pasar de 100. El resultado esperado tiene `returned_count=100`,
    `total_count=null` y `truncated=true`, y el aviso dice "filas del
    resultado" en `**PostgreSQL · boreal:**`.

Planteamiento original, no disponible con los datos actuales:

1. **Referencia:** el `COUNT` de B debe ser mayor que 100.
2. **Pregunta:** `Lista todas las facturas de Atlas.`
3. **Validez:** revisa `[SQL DIAGNOSTICO].generated_sql`. Si contiene un
   `LIMIT` que impida superar 100 filas, la prueba **no es válida** para el
   truncamiento del backend, porque el límite del SQL actuó antes. En ese caso
   el resultado esperado es el de B.
4. **Comportamiento esperado (SQL válido):**
   - `[RESULT SIZE]` muestra `returned_count=100`, `total_count=null`,
     `total_known=false` y `truncated=true`.
   - `answer` contiene "**PostgreSQL · atlas:** la herramienta recuperó solo
     las primeras 100 filas del resultado; el total no se calculó."
   - La respuesta no afirma ningún total.
