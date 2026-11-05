# Dirección de ordenación y cambio de representación en SQL

Estado: implementado y probado con servicios simulados, incluida una
reproducción del fallo real. **Pendiente de validación real.**

## Fallo observado

Pregunta: `Muéstrame las 3 facturas de Atlas con la fecha de emisión más reciente.`
Ejecución real (trace `979e5cb41129`):

1. **Plan de salida:** declaró `unsupported_features=[]`. Por eso la generación
   eligió la vía estructurada, pero esta solo admitía orden ascendente.
2. **Primer intento:** `order_by=["issue_date"]`, compilado como
   `ORDER BY "issue_date" LIMIT 3`.
3. **Revisión de la operación (LLM):** rechazó con razón el orden ascendente.
4. **Reparación:** el formato de reparación era el genérico (`order_by:
   list[str]`), así que el modelo pudo devolver `"issue_date DESC"` como nombre
   de columna. El compilador lo rechazó ("Columna no autorizada"), y el paso
   falló.

**Causa.** El contrato estructurado no podía representar la dirección. Además,
la reparación no usaba el contrato restringido de la generación.

## Corrección

- **Dirección explícita.** `SQLStructuredQuery.order_by` es una lista de
  `SQLOrderItem` (`column`, `direction` en `asc` o `desc`).
  - Un nombre simple heredado se interpreta como `asc`, sin analizar su texto:
    `"issue_date DESC"` sigue siendo un nombre inválido.
  - El compilador emite `ORDER BY "col" DESC` y mantiene sin cambios el SQL
    ascendente anterior.
- **Autorización estricta.** En el formato que recibe el modelo, la columna de
  cada elemento es un enum de las columnas físicas de la entidad base. El
  compilador sigue autorizando el nombre tal cual. No se aceptan fragmentos
  SQL en nombres de columna ni de ordenación.
- **Selección de representación.**
  - Ordenar en cualquier dirección por columnas físicas cabe en la vía
    estructurada.
  - Las expresiones, `NULLS FIRST/LAST` y las columnas de otra tabla siguen
    exigiendo SQL completo.
  - El plan de salida ya no debe marcar `descending_order`. Si lo marca, la
    consulta va a SQL completo, que es compatible.
- **Reparación con el mismo contrato.** Con un ámbito de análisis y sin regla
  condicional, la reparación usa el formato de la generación: columnas
  autorizadas y dirección explícita. También puede devolver
  `structured_query=null` y cambiar a SQL completo.
- **Conservación al reparar** (`assert_repair_preserves_output`, en
  `SQLService.ask`):
  - **Estructurado a estructurado:** se conservan los campos, las columnas de
    orden y el límite. La dirección puede corregirse. Se mantiene además la
    comprobación previa de comparaciones y operandos.
  - **Estructurado a SQL completo:** comprobación de presencia en el texto.
    - Cada campo debe aparecer en el SELECT y cada columna de orden en el
      ORDER BY.
    - El `LIMIT` final debe ser el mismo.
    - Cada columna de filtro debe aparecer después de `WHERE`.
  - **Excepción en los filtros:** no se comprueban cuando el backend ya
    rechazó esos bindings como regla condicional, porque no representan la
    condición. Campos, orden y límite se comprueban siempre.
  - **Límite de la comprobación:** es de presencia, no prueba la
    equivalencia. La revisión semántica (LLM) sigue validando el SQL
    completo.

Las reglas de los prompts son generales. El caso de facturas solo aparece en
las pruebas.

## Archivos

- `backend/app/models/sql_models.py`: `SQLOrderItem` y `order_by` explícito.
- `backend/app/services/structured_sql_service.py`: `order_items`, `ORDER BY`
  con dirección y `assert_repair_preserves_output`.
- `backend/app/services/sql_service.py`: comprobación de conservación al
  reparar.
- `backend/app/services/text_to_sql_service.py`: formato de generación y de
  reparación, y reglas del prompt y del plan de salida.
- `verificar_join_directo.py`: una aserción pasa a la nueva representación
  (`{column, direction: asc}`). El SQL compilado no cambia.
- `verificar_orden_descendente.py`: nueva hoja de la cadena.

## Pruebas

Las pruebas usan respuestas del LLM simuladas, validadas con el formato real,
y un cursor simulado.

1. **Orden descendente:**
   - el formato estructurado acepta `{issue_date, desc}` y compila
     `ORDER BY "issue_date" DESC LIMIT 3`;
   - con `explicit_null_order` solo se admite SQL completo.
2. **Plan sin `unsupported_features` (reproducción del log):**
   - la generación sale ascendente y la revisión la rechaza;
   - la reparación con dirección explícita se ejecuta, devuelve las filas 30,
     29 y 28 y usa el formato restringido;
   - la reparación del log (`"issue_date DESC"`) no supera el formato real;
   - la reparación a SQL completo se ejecuta.
3. **Ascendente:** un nombre simple, `asc` explícito y la asignación directa
   heredada producen el mismo SQL anterior.
4. **Conservación al cambiar de representación:**
   - se rechazan la falta de límite, un límite distinto, un campo omitido, un
     orden omitido, un filtro omitido y la pérdida de límite en una
     reparación estructurada;
   - se acepta conservarlo todo cambiando solo la dirección.
5. **SQL en nombres:** se rechazan `issue_date DESC`, `; DROP TABLE` y
   `"issue_date" DESC` en orden o columnas, y una dirección fuera de
   `asc`/`desc`.
6. **Recorrido completo hasta la síntesis:**
   - la respuesta usa identificadores y fechas declarados en `value_claims`;
   - resultado: `evidence_sufficient=true`, `[RESULT SIZE]` 3/3/false, sin
     aviso de límite, y un único `SELECT` ejecutado con `DESC`;
   - "Factura 30" con el id sin declarar se rechaza, y declarado se acepta.

**Esquemas estrictos.** Se comprobó localmente, sin red, que
`SynthesisGeneration`, `SQLGenerationResult`, `AnalysisChange` y
`EntitySQLGenerationResult` se convierten con `to_strict_json_schema` del SDK.
Todos los objetos tienen `required` completo y
`additionalProperties=false`.

Último resultado: 676 pruebas correctas en la cadena completa y en todas las
clases.

## Qué depende del modelo

- **Elegir bien la dirección.** Si genera `asc` para "más reciente", la
  revisión semántica (LLM) debe detectarlo y la reparación corregirlo, como
  en el log.
- **La equivalencia del SQL completo** frente al estructurado. El backend
  solo comprueba la presencia de campos, orden, límite y filtros.
