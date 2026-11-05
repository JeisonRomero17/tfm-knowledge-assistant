# D13: validación manual desde el chat

D13 sigue **parcialmente corregido**. Esta comprobación no cambia código,
prompts, datos ni configuración. Las llamadas las ejecuta el usuario desde el
chat.

## Precondiciones

- **Backend:** el uvicorn del puerto 8000 debe estar ejecutando el código
  actual. Con `--reload`, comprueba en su consola que aparece
  `Application startup complete.` **después** de la última modificación de
  `analysis_state_service.py`, `structured_sql_service.py` y `sql_service.py`.
  Si no, reinícialo sin cambiar opciones.
- **Una vez cada pregunta:** si una falla, no la repitas; entrega lo que haya.
- **Conversaciones:**
  - **A:** conversación nueva, sin historial, solo para la pregunta 1;
  - **B:** otra conversación nueva para la pregunta 2; la pregunta 3 va en
    esa misma conversación, justo después.

## Dato relevante del registro

`public.invoices` se describe como "Facturas electrónicas **procesadas** por
Atlas". Sus estados autorizados son `PROCESSED`, `REJECTED` y `PENDING`. El
riesgo de D13 que se comprueba es que "procesadas" de la descripción acabe
como `status = 'PROCESSED'`.

## Preguntas exactas

| # | Conversación | Pregunta |
|---|---|---|
| 1 | A (nueva) | `¿Cuántas facturas tiene Atlas?` |
| 2 | B (nueva) | `Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.` |
| 3 | B (la misma, a continuación) | `¿Y cuántas son en total?` |

## Líneas del log que debes entregar (por pregunta)

Desde `[API] Solicitud recibida` hasta `[API] Respuesta validada`, como
mínimo estas líneas, si aparecen:

- `[ORCH] Plan generado`
- `[SCOPE REVIEW]` (solo en la pregunta 3)
- `[ANALYSIS STATE] Decisión:`, `[ANALYSIS STATE] Revisión:` y la línea
  `[ANALYSIS STATE] {…}` con el estado final
- `[ANALYSIS STATE] Step=… no preparado` (si aparece)
- `[SQL OUTPUT PLAN]` y `[SQL GENERATION MODE]`
- `[SQL CONTRACT REUSE]`
- `[SQL STRUCTURED INPUT]` y `[SQL STRUCTURED]`
- `[SQL CANDIDATE]`
- `[SQL COMPILE FAILURE]`
- `[SQL REPAIR REQUEST]`, `[SQL REPAIR CANDIDATE]` y `[SQL REPAIR REJECTED]`
- `[SQL DIAGNOSTICO]`
- `[RESULT SIZE]`
- `[SYNTHESIS CORRECTION]`

Copia también el **bloque "Criterios aplicados"** de la respuesta del chat.

Sobre las filas de la pregunta 2: `[SQL DIAGNOSTICO]` incluye las filas. Si
prefieres no compartirlas, sustituye `rows` por la lista de valores de
`status` devueltos. Solo se usarán esos valores, y no se guardarán filas en la
documentación.

## Cómo identificar la ruta

| Señal en el log | Ruta | ¿Ejercita la protección estructural de D13? |
|---|---|---|
| `[SQL STRUCTURED INPUT]` y `[SQL STRUCTURED]` | SQL estructurado (`compile_structured_query`) | Sí, pero **solo si** el generador intenta una condición dentro de `population`. Si `population` tiene `conditions=[]`, el resultado puede ser correcto sin que la protección actúe. |
| `[SQL CANDIDATE]` sin `[SQL STRUCTURED INPUT]` | SQL completo | **No.** Lo verifican las revisiones LLM; solo se puede comprobar el resultado en el SQL. |
| `[SQL COMPILE FAILURE]` con "population: una condición no está respaldada" o "el usuario niega el valor citado" | Estructurada; la protección **actuó** | Sí, y lo demuestra. Después se espera la reparación (`[SQL REPAIR …]`). |

Un conteo simple debe ir por la vía estructurada (contrato existente). El
listado de la pregunta 2 puede ir por cualquiera de las dos rutas.

## Criterios de aceptación

### Pregunta 1: la descripción solo identifica

Estado (`[ANALYSIS STATE] {…}`):

- un ámbito con `domain=atlas`, `entity=public.invoices`;
- `criteria` contiene **solo** `population`; ningún criterio de estado ni de
  procesamiento;
- se **registra** el texto de `population`, sin exigir que sea literal: la
  identificación por catálogo está permitida.

Bindings (`[SQL STRUCTURED INPUT]`):

- `population` con `conditions: []`;
- si aparece una condición en `population`, debe haberse rechazado en
  `[SQL COMPILE FAILURE]` y no figurar en el SQL ejecutado.

SQL ejecutado (`[SQL STRUCTURED]` o `generated_sql` de `[SQL DIAGNOSTICO]`):

- `SELECT COUNT(*) … FROM public.invoices` **sin** ninguna condición sobre
  `status`;
- en particular, ni `= 'PROCESSED'` ni ningún otro filtro de estado.

Explicación:

- `explanation` de `[SQL DIAGNOSTICO]` termina en "Criterios aplicados:
  ninguno además de la entidad.";
- el bloque del chat dice "sin filtros adicionales".

**Falla si** hay cualquier condición de estado, o si la explicación presenta
la descripción como criterio aplicado.

### Pregunta 2: la exclusión se conserva

Estado:

- `criteria` = `population` + **una** key de exclusión (por ejemplo,
  `status`) con `origin=user`;
- la `evidence_quote` de la exclusión contiene "no estén rechazadas";
- el límite 5 y los campos van en `request_output` (salida de la petición),
  **no** en `criteria`.

Bindings, si la ruta es estructurada:

- `population` con `conditions: []`;
- la key de exclusión, con una de estas formas:
  - `operator` `ne` o `not_in` sobre `REJECTED`;
  - `in` sobre `['PROCESSED', 'PENDING']` (se registra cuál; ver la nota de
    NULL).

SQL ejecutado:

- excluye `REJECTED`: `"status" <> 'REJECTED'`, `NOT IN ('REJECTED')` o
  `IN ('PROCESSED', 'PENDING')`;
- incluye `LIMIT 5`;
- **no** contiene `"status" = 'REJECTED'`;
- **no** contiene `"status" = 'PROCESSED'` como único estado (eso indicaría
  que la descripción sustituyó a la exclusión).

Filas:

- ningún `status` devuelto es `REJECTED`;
- se registra `row_count`.

Explicación: "Criterios aplicados" lista solo la exclusión, no la
descripción de la entidad.

**Falla si** no hay key de exclusión (la selección se ampliaría; es la
limitación documentada, que depende del LLM), si se invierte la negación o si
aparece `REJECTED` en las filas.

### Pregunta 3: el seguimiento conserva la exclusión

Revisión de alcance y estado:

- `[SCOPE REVIEW]` clasifica la petición como la misma selección (o
  equivalente sin cambio de filtros);
- `request_mode=follow_up`;
- `criteria` **idénticos** a los de la pregunta 2 (mismas keys, `statement` y
  `origin`);
- sin `request_output` (el límite 5 no se hereda).

Bindings (estructurados, porque es un conteo): la key de exclusión con el
mismo `operator` y los mismos `values` que en la pregunta 2; `population` con
`conditions: []`. `[SQL CONTRACT REUSE]` es aceptable.

SQL ejecutado: `SELECT COUNT(*)` con **el mismo predicado de exclusión** que
la pregunta 2 y **sin** `LIMIT`.

Coherencia, sin presuponer cifras:

- si la pregunta 2 devolvió 5 filas, el conteo es ≥ 5;
- si devolvió menos de 5, el conteo es igual a ese número.

Explicación: "Criterios aplicados" lista la exclusión.

**Falla si** desaparece la exclusión, cambia su operador o sus valores, se
hereda `LIMIT 5` o el conteo contradice la regla de coherencia.

## Nota sobre NULL

`"status" <> 'REJECTED'` y `IN ('PROCESSED', 'PENDING')` coinciden si
`status` nunca es NULL. Si aparece la forma `IN`, se registra como
equivalente solo bajo esa condición. No se presupone.

## Qué no acredita esta comprobación

- **Ruta SQL completa:** si la pregunta 2 va por SQL completo, la protección
  estructural no se ejerce. Se valida el resultado, no el mecanismo.
- **Protección sin activar:** si `population` llega con `conditions=[]`, la
  ausencia de `[SQL COMPILE FAILURE]` es lo esperado y no demuestra que la
  protección se haya activado.
- **Una sola ejecución:** no es una garantía general (depende del LLM).
- **Condición omitida:** la limitación de una condición omitida sin key no se
  corrige. Si ocurre, se registra como fallo de la pregunta 2, no como
  defecto nuevo.
