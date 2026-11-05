# Revisión del diseño de la revisión documental SQL (propuesta, NO implementada)

Estado a 2026-10-30. Sin cambios de código en esta etapa. E6 pendiente. Esta
propuesta no elimina ni implementa nada: describe qué exigencias son
imprescindibles, cuáles son redundantes o frágiles y qué alternativas simplifican
el contrato sin perder autorización, procedencia ni fidelidad a la documentación.

## 1. Evidencia: por qué falló cada ejecución real

| Ejecución | Etapa del fallo | Causa observada | Tipo |
|---|---|---|---|
| 0c09a753accd (rev. 11) | Revisión de operación | Falsos rechazos del revisor | Juicio |
| c7e2c0b7f2df (rev. 13) | Revisión de operación | Errores de copia de citas; falso positivo en inconsistent_data | Estructura y juicio |
| d05d7ef08825 (rev. 14) | Estado | Cita de salida concatenada | Estructura |
| 0d0961024c71 (rev. 15) | Revisión de operación (×2) | Referencia 16-22 (falta línea 23); 15 unidades sin clasificar; aspectos rechazados con todas sus condiciones implementadas; falsos rechazos (CURRENT_TIMESTAMP) | Estructura y juicio |
| Piloto `ejecucion_1` | Revisión de operación | 18 unidades sin clasificar; default_behavior rechazado sin condición incumplida y apoyado en unidades marcadas no condición | Estructura y juicio |
| Piloto `ejecucion_2` | Revisión de criterios | Referencia 9-10 para un código de 8-12 | Estructura |
| Piloto `ejecucion_3` | Revisión de operación | 41 unidades `condition` sin desglose (5 condiciones, una por aspecto); issue «sin defecto»; orden no pedido tipado `other` | Estructura y juicio |
| Piloto `ejecucion_4` | Revisión de operación | missing_data e inconsistent_data `not_implemented` siendo falsos (el SQL los implementa: 30/30 y 7/7 en la referencia); 27 unidades `condition` sin desglose; default_behavior verificado sin condiciones | Juicio y estructura |

Lectura:

- Los componentes deterministas no han producido ningún falso rechazo del SQL
  correcto: autorización de tablas, barrera CASE, resolución de referencias y
  referencia independiente.
- **Todos** los rechazos del SQL correcto proceden de la salida del revisor LLM.
- Hay dos familias:
  - **Estructurales.** La salida contradice el propio contrato:
    representaciones duplicadas que no cuadran, rangos mal citados, tipos mal
    puestos. Son la mayoría y se repiten en cada cambio de esquema: al
    corregir una forma, aparece otra.
  - **De juicio.** El revisor afirma que el SQL no implementa algo que sí
    implementa. Ninguna estructura las elimina. Solo se pueden hacer más
    concretas y auditables.
- El último cambio, reordenar el esquema, se registró como hipótesis. En
  `ejecucion_4` la incoherencia bajó de 41 a 27 unidades y desapareció el issue
  sin defecto, pero aparecieron falsos `not_implemented`. **Con dos ejecuciones
  no se puede atribuir la mejora ni el empeoramiento al cambio.**

## 2. Qué pide hoy una sola revisión de operación

Una llamada devuelve, a la vez:

1. `issues` tipados y `errors`;
2. identidad de agrupación con referencias SQL;
3. por criterio documental:
   - **aplicabilidad:** `mode`, `document_refs`, `sql_lines`,
     `applicability_columns`, `selection_criterion_keys`;
   - **`conditions`:** aspecto, estado, `document_ref` por rangos, `sql_lines`,
     motivo;
   - **`unit_classification`:** 117 valores obligatorios;
   - **cuatro `formula_checks`:** evaluación, `document_refs`, `sql_lines`,
     `claim`.

Antes, otra llamada (revisión de criterios) vuelve a juzgar el criterio
documental (`sla_rule`) con sus propias referencias. Y antes de generar el SQL,
la revisión de predicados ya decidió el modo de aplicabilidad.

La misma información se declara varias veces:

| Hecho | Dónde se declara |
|---|---|
| Qué unidades son condiciones | `conditions[].document_ref` (rangos) **y** `unit_classification` |
| Si un aspecto se cumple | estados de `conditions` **y** `formula_checks[].assessment` |
| Con qué texto | `conditions` **y** `formula_checks[].document_refs` **y** `document_refs` de aplicabilidad |
| Si el SQL implementa el criterio documental | revisión de criterios (`sla_rule`) **y** revisión de operación |
| Modo de aplicabilidad | revisión de predicados **y** revisión de operación |

Cada duplicado crea una forma de que la salida se contradiga a sí misma. Se
añadieron controles para detectar esas contradicciones:

- contradicción aspecto/condición (rev. 15);
- coherencia unidad/condición y apoyo en no condición (rev. 16).

Son correctos, pero cada uno es otra forma de fallar para el revisor.

## 3. Clasificación de las exigencias

### Imprescindibles (se conservan)

| Exigencia | Por qué |
|---|---|
| Autorización de tablas (`validate_sql`) | Seguridad; determinista |
| Barrera CASE y reparación explícita | Evita fórmulas atribuidas a categorías residuales; determinista |
| Procedencia SQL: referencias resueltas sobre el candidato exacto (estricta + normalización por coincidencia única) | Ninguna afirmación sobre código inexistente |
| Procedencia documental: referencias a unidades del fragmento exacto (hash) | Ningún texto parafraseado o ajeno |
| **Fidelidad:** cada unidad del texto recibido tiene una decisión explícita, y una condición no implementada o indeterminada bloquea, citando su texto exacto | Núcleo de E6; sin reglas de SLA en código |
| Una sola reparación; sin reintentos del revisor | Coste y transparencia |
| Separar defectos del SQL de defectos de la revisión en el mensaje | Evita que la reparación rompa código correcto |
| Identidad de agrupación (hecho + prueba exacta) | Detecta fusión de entidades, que la matriz no ve |

### Redundantes (fuente de contradicciones)

| Exigencia | Problema | Lo que ya la cubre |
|---|---|---|
| `formula_checks` (4 evaluaciones por aspecto) | Duplica el estado de las condiciones; genera rechazos sin condición incumplida y aspectos verificados sin condiciones | El estado de cada condición |
| `conditions[].document_ref` por rangos **y** `unit_classification` | Dos particiones del mismo texto que el modelo no mantiene coherentes (18, 41, 27 unidades) | Una sola representación por unidad |
| `sla_rule` en la revisión de criterios | Juzga dos veces el criterio documental, con otras referencias (`ejecucion_2`) | La revisión documental |
| Aplicabilidad redeclarada en la revisión de operación | Repite la decisión ya validada de la revisión de predicados | Revisión de predicados + comprobación determinista de columnas y claves en el SQL |

### Frágiles pero útiles (se simplifican, no se eliminan)

| Exigencia | Fragilidad | Simplificación |
|---|---|---|
| Taxonomía de aspectos (`branches`, `default_behavior`, `missing_data`, `inconsistent_data`, `calculation`) | El modelo la aplica de forma inestable (una condición por aspecto, aspectos cruzados) | Atributo informativo opcional, no criterio de validez |
| Clasificación de los 6 fragmentos (117 unidades) | Coste y ruido. Las páginas ajenas casi nunca condicionan, pero a veces sí (98518:12) | Se mantiene por unidad: no hay forma determinista de excluir páginas sin arriesgar fidelidad |
| `issues` de texto libre con tipos | Issues sin defecto, tipos mal puestos | Se mantienen para lo no documental (identidad, campos, orden); lo documental sale de la lista de unidades |

## 4. Alternativas

### A. Lista de comprobación por unidad (recomendada)

Sustituye `conditions`, `unit_classification`, `formula_checks` y los
`document_refs` de aplicabilidad por **una sola representación**:

```
evidence: [{evidence_id, sql_lines}]          # referencias SQL, resueltas igual que hoy
units:    { fragment_<n>: { u<k>: {status, evidence_ids, reason} } }
status ∈ {non_condition, implemented, not_implemented, not_applicable, undetermined}
```

**Qué se mantiene:**

- **Fidelidad:** el esquema obliga a decidir cada unidad (como hoy). Un
  `not_implemented` o `undetermined` bloquea con el texto exacto de la unidad.
- **Procedencia:** `implemented` exige `evidence_ids` que resuelvan en el
  candidato. El texto es el de la unidad: no hay rangos que puedan
  descuadrarse.
- **Coherencia por construcción:** no hay dos particiones ni veredictos
  derivados que puedan contradecirse.
- **Veredicto de aspecto, si se quiere en registros:** se **deriva** de forma
  determinista.

**Qué se pierde o se reformula:**

- **La prueba Q4 de `missing_data`:** hoy refuta un rechazo tipado. Habría que
  reformularla sobre unidades o retirarla. Retirarla es más conservador,
  porque Q4 solo ayuda a aceptar.
- **Los mensajes por aspecto:** pasan a ser por unidad, más concretos.

**Qué no resuelve:**

- **Los falsos `not_implemented` de juicio** (ejecucion_4). Los hace más
  concretos y auditables: una unidad, su texto y su motivo. Su detección sigue
  dependiendo del modelo.

**Coste:**

- **Migración:** contrato del revisor, `_condition_errors`, mensajes y
  fixtures de las suites que construyen revisiones documentales, unas 15. Las
  respuestas grabadas antiguas se migran con una regla explícita como M16.

### B. Simplificaciones independientes (compatibles con A)

1. **Revisión de criterios:**
   - **Qué cambia:** solo los criterios `origin=user`, y `sla_rule` sale.
   - **Qué se conserva:** el criterio documental se juzga una vez, en la
     revisión documental.
   - **Qué elimina:** el fallo de `ejecucion_2`.
2. **Aplicabilidad:**
   - **Qué cambia:** se toma de la revisión de predicados ya validada, y el
     backend comprueba de forma determinista que las columnas o claves de
     selección declaradas aparecen en el SQL.
   - **Qué se conserva:** la misma garantía.
   - **Qué elimina:** una decisión duplicada del LLM.
3. **Aspectos:** pasan a ser informativos.

### C. Separar la revisión de operación en dos llamadas

- **Qué cambia:**
  - una llamada para lo documental (lista de unidades);
  - otra para lo no documental (identidad, campos, orden).
- **Ventaja:** menos carga por llamada.
- **Coste:** una llamada más por candidato, unos 0,03 USD.
- **Recomendación:** solo si A no basta, porque aumenta las llamadas.

### D. Modelo más capaz solo para el revisor documental

- **Qué cambia:** el modelo está fijado en el código (`gpt-5.4-mini`). Usar
  otro solo en esa llamada es un cambio de configuración, no de contrato.
- **Para qué sirve:** ataca los errores de juicio, que A no resuelve.
- **Qué exige:** tarifa verificada y una decisión explícita de coste.

### No recomendadas

- **Relajar la coherencia o la clasificación por unidad:** ocultaría
  omisiones.
- **Que el backend decida unidades o estados:** reglas de SLA en código, o
  clasificación automática de lo omitido.
- **Comparar resultados de dos SQL generados:** coincidir en los datos
  actuales no prueba nada; los nueve SQL dieron 10.

## 5. Propuesta

1. **Implementar A + B1 + B2** como una revisión de contrato. Es la única
   alternativa que **reduce** la superficie de error estructural en lugar de
   añadir controles. Conserva todos los imprescindibles de la sección 3.
2. **Validarla primero sin LLM:**
   - las salidas grabadas de las 4 ejecuciones del piloto y de 0d0961024c71,
     migradas con una regla explícita;
   - las pruebas adversarias actuales;
   - la referencia independiente.
3. **Pedir autorización solo después** para una única fase 1.
4. **Si los falsos `not_implemented` persisten** con la lista por unidad,
   decidir entre C y D con los datos de esa ejecución.

## 6. Lo que esta propuesta no cambia

- autorización;
- barrera;
- procedencia SQL y documental;
- la regla de que una condición no implementada o indeterminada bloquea;
- una sola reparación;
- la referencia independiente;
- la separación entre defectos del SQL y defectos de la revisión;
- la prohibición de reglas de SLA en el código.
