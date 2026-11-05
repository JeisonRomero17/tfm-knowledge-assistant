# E6, revisión 12 · contrato Q3 (orden) y opciones para `inconsistent_data`

Estado a 2026-10-29: **solo diseño**.

- No hay cambios de producción, llamadas de pago ni ejecuciones reales.
- **Sustituye** al contrato Q3 de `../implementacion/README.md`, que
  presentaba comprobaciones de ausencia como si fueran pruebas independientes.

## Parte 1. Contrato Q3: solicitud de orden

### Principios

1. **La ausencia no prueba.** Que no haya palabras de ordenación, un criterio
   de orden en el estado o una salida heredada con orden **no demuestra**
   `not_requested`. Esas comprobaciones solo pueden **degradar** una
   declaración a `undetermined`. Nunca la acreditan, ni juntas ni por separado.
2. **Cuatro clases**, cada una con su procedencia:

   | Clase | Significado | Base posible |
   |---|---|---|
   | `explicit` | El usuario pide un orden de presentación | cita literal del usuario, actual o heredada con referencia literal |
   | `implicit_selection` | El orden es necesario para **elegir** registros («las últimas cinco», «el más reciente», «los tres mayores») | cita literal del usuario |
   | `none_by_interpretation` | Según la interpretación del LLM, no se pidió orden | **siempre** `llm_interpretation` |
   | `undetermined` | No se puede decidir | — |

3. **Una interpretación se identifica como tal**, aunque supere las
   comprobaciones léxicas. Nunca se registra como prueba.
4. **`ordering` es un aspecto separado de `presentation`.** Q3 solo trata
   `issues` con `aspect=ordering`. Los problemas de campos, etiquetas,
   selección o cardinalidad (`output_fields`, `presentation`, `selection`,
   `cardinality`) siguen bloqueando y Q3 no los toca nunca.

### 1.1 Declaración en el plan de salida (`plan_requested_output`, LLM)

```
ordering: {
  kind: "explicit" | "implicit_selection" | "none_by_interpretation" | "undetermined",
  evidence: [{
    source: "current_question" | "previous_request_output",
    quote: str,                  # literal en su fuente
    output_key: str | null       # clave de previous_request_output, si procede
  }],
  spec: {columns: [str], direction: "asc" | "desc" | null} | null,
  rationale: str
}
```

### 1.2 Decisión del backend (`ordering_decision`, determinista y registrada)

```
ordering_decision: {
  declared: <kind>,
  effective: <kind>,
  basis: "user_literal" | "inherited_literal_reference" | "llm_interpretation" | null,
  evidence: [{source, quote, verified: bool, span: [inicio, fin] | null}],
  consistency_checks: {            # solo pueden degradar; nunca acreditan
    ordering_terms_in_question: [str],
    state_output_mentions_order: bool,
    previous_output_has_order: bool,
    follow_up: bool                # request_mode del estado distinto de "new"
  },
  demoted_reason: str | null
}
```

| Declarado | Requisito | Efectivo y base |
|---|---|---|
| `explicit` desde `current_question` | Cita literal (`USER_TEXT`) en la pregunta actual | `explicit`, `user_literal` |
| `explicit` heredado | La pregunta actual contiene una cita literal que remite al orden anterior («en el mismo orden») **y** `previous_request_output[output_key]` existe y su `evidence_quote` es literal en esa salida | `explicit`, `inherited_literal_reference` |
| `implicit_selection` | Cita literal de la expresión que selecciona | `implicit_selection`, `user_literal` |
| `none_by_interpretation` | Las comprobaciones de coherencia no encuentran nada que la contradiga | `none_by_interpretation`, **`llm_interpretation`** |
| Cualquiera de las anteriores | Falla su requisito o alguna comprobación de coherencia | `undetermined`, con `demoted_reason` |

**Comprobaciones de coherencia de `none_by_interpretation`** (degradan a
`undetermined`):

- la pregunta contiene un término de la lista cerrada (`orden*`, `ascendente`,
  `descendente`, `primer*`, `últim*`, `mayor*`, `menor*`, `más`/`menos` en
  superlativo, `top`, `ranking`, `reciente*`, `antigu*`);
- el estado de análisis tiene un criterio `output` del ámbito cuyo
  `evidence_quote` contiene uno de esos términos;
- es una continuación (`follow_up`) y `previous_request_output` tiene un orden.

La lista léxica tiene falsos positivos («órdenes de compra») y falsos
negativos. Por eso solo degrada. Un falso positivo solo produce un bloqueo.

### 1.3 Issue de orden del revisor de operación

`OperationIssue` admite `aspect="ordering"`, con dos campos propios:

```
ordering_claim: "order_not_respected" | "selection_order" | "unrequested_order" | "other",
request_evidence: {source, quote, output_key} | null   # el orden que el revisor cree pedido
```

`presentation` queda para formato y legibilidad de etiquetas, sin el orden.

### 1.4 Regla de decisión para `issues` con `aspect=ordering`

| Situación | Resultado |
|---|---|
| `row_selecting_clauses` no vacío (`LIMIT`, `OFFSET`, `FETCH`, `DISTINCT ON`) | **Bloquea siempre** |
| `effective` es `explicit`, `implicit_selection` o `undetermined` | **Bloquea**: el revisor juzga frente a la petición |
| El revisor aporta `request_evidence` literal verificado y el plan dice `none_by_interpretation` | El plan pasa a `undetermined` (una cita literal prevalece sobre una interpretación) y **bloquea** |
| `none_by_interpretation`, `presentation_only=true`, `ordering_claim` `order_not_respected` o `unrequested_order`, y `request_evidence=null` | **Decisión pendiente (A o B, abajo)** |
| `ordering_claim` `selection_order` u `other` | **Bloquea** |

**El último caso no es una prueba**, sino un desacuerdo entre dos
interpretaciones del LLM (el plan de salida y el revisor) sobre un orden que
no altera filas.

- **Opción A, estricta (recomendada por coherencia con «solo una decisión
  acreditada»).**
  - Bloquea y se registra como `ordering_interpretation_conflict`, con ambas
    interpretaciones y el hecho `presentation_only`.
  - Q3 aporta tipado, separación y trazabilidad, pero **no desbloquea** la
    pregunta de agrupación sin orden si el revisor insiste.
- **Opción B, resolución basada en interpretación, rotulada como tal.**
  - Se resuelve y se registra con `basis: "llm_interpretation +
    presentation_only"`, nunca como `proof`.
  - Se añade una causa interna `ordering_by_interpretation`.
  - Es más útil, pero acepta un resultado sobre una interpretación no
    acreditada.

Elegir entre A y B te corresponde a ti. No implemento ninguna hasta tu
decisión.

### 1.5 Pruebas propuestas

**Revisores y planes simulados.** Cada caso comprueba la decisión registrada
(`declared`, `effective`, `basis`, `evidence.verified`, `demoted_reason`) y si
el `issue` bloquea.

| # | Caso | Declaración / SQL | Resultado esperado |
|---|---|---|---|
| T1 | «Muestra **las últimas cinco** facturas de Atlas» | `implicit_selection`, cita «las últimas cinco»; `ORDER BY fecha DESC LIMIT 5` | `user_literal`; `row_selecting_clauses=[limit]`; un `issue` de orden **bloquea** |
| T1b | Igual, sin `LIMIT` | — | Bloquea (el revisor juzga; Q3 no interviene) |
| T1c | Igual, pero el plan declara `none_by_interpretation` | — | `undetermined` por el término «últimas» |
| T1d | `implicit_selection` con cita «últimas 5» (no literal) | — | `undetermined` («cita no literal») |
| T2a | **Orden heredado:** turno 1 «Lista los casos HIGH ordenados por fecha de creación»; turno 2 «Solo los abiertos, **en el mismo orden**» | `explicit` heredado con la cita y `output_key` | `inherited_literal_reference`; el revisor juzga el `ORDER BY` |
| T2b | Turno 2 «¿Y solo los abiertos?» | `none_by_interpretation` | `undetermined` (continuación y la salida previa tiene orden); bloquea |
| T2c | Turno 2 sin cita de referencia, declarado `explicit` heredado | — | `undetermined` |
| T3a | **Cambio de presentación:** turno 2 «Muéstralos con el nombre del agente en vez del identificador», con una salida previa sin orden | `presentation`/`output_fields` del revisor | Bloquean siempre; Q3 no los toca |
| T3b | Igual, con un `issue` `ordering` (`unrequested_order`, sin evidencia) y `presentation_only` | `none_by_interpretation` | A: bloquea, `ordering_interpretation_conflict`. B: se resuelve, `basis=llm_interpretation` |
| T3c | Igual, pero la salida previa sí tenía orden | — | `undetermined`; bloquea |
| T4a | **Agrupación sin orden:** la pregunta de E6 («por cada agente asignado…») con `ORDER BY a.agent_name` | `none_by_interpretation` | Comprobaciones sin hallazgos; base `llm_interpretation` (no prueba). A: bloquea. B: se resuelve y se rotula |
| T4b | Igual, con `LIMIT 10` | — | Bloquea siempre |
| T4c | Igual; además el revisor da un `issue` `presentation` sobre la etiqueta «Sin asignar» | — | Ese `issue` **bloquea** en A y en B |
| T5 | «de mayor a menor» con `ORDER BY … ASC` | `explicit` | Bloquea |
| T6 | El revisor aporta `request_evidence` literal y el plan dice `none_by_interpretation` | — | `undetermined`; bloquea |
| T7 | «¿Cuántas **órdenes** de compra…?» sin orden | `none_by_interpretation` | `undetermined` por falso positivo léxico; bloquea (el coste se documenta) |
| T8 | `ordering_claim=selection_order` u `other` | — | Bloquea |
| T9 | Un `issue` `selection` o `cardinality` acompaña a uno `ordering` resoluble (solo B) | — | El de `selection`/`cardinality` bloquea |

## Parte 2. `inconsistent_data`: opciones para cerrarlo

### 2.1 Qué exige la documentación (citas literales de «Cobalto - Gestión de SLA»)

| Cita | Exigencia |
|---|---|
| «El SLA mide el tiempo transcurrido desde la creación del caso hasta su cierre, en horas corridas.» | La medida es un tiempo transcurrido entre dos instantes |
| «Para casos abiertos ( OPEN o IN_PROGRESS ), el tiempo transcurrido se calcula desde la fecha de creación hasta la fecha y hora actual de la consulta.» | Abiertos: creación → momento de la consulta |
| «Para casos cerrados ( CLOSED ), se calcula desde la fecha de creación hasta la fecha de cierre.» | Cerrados: creación → cierre |
| «Un caso incumple el SLA cuando el tiempo transcurrido es estrictamente mayor al SLA objetivo de su prioridad. Si ambos tiempos son iguales, todavía no existe incumplimiento.» | Umbral estricto |
| «La fecha de última actualización … no debe utilizarse como sustituto de la fecha de cierre ni del momento actual.» | Prohíbe sustituir con `updated_at` |
| «Si faltan las fechas necesarias o son inconsistentes, no puede determinarse el cumplimiento del SLA de ese caso.» | Con fechas ausentes o inconsistentes, el caso es **indeterminado**: ni incumple ni cumple |

**Lo que se deduce sin añadir reglas:**

- las «fechas necesarias» de cada estado son las de su fórmula (creación;
  creación y cierre);
- un caso indeterminado no puede contarse como incumplido **ni como
  cumplido**.

### 2.2 Qué queda ambiguo

La documentación no define «inconsistentes». Situaciones posibles, ninguna
resuelta por el texto:

| Situación | ¿Inconsistente según el texto? |
|---|---|
| Tiempo transcurrido negativo (cierre anterior a la creación; creación posterior al momento de la consulta) | No lo dice. Que un «tiempo transcurrido» negativo no sea una medida válida es una **lectura**, no una cita |
| Cierre posterior al momento de la consulta | No lo dice |
| Caso abierto (OPEN/IN_PROGRESS) con fecha de cierre | No lo dice. Esa fecha no es «necesaria» para un abierto |
| Caso CLOSED con creación futura y cierre aún más tarde (duración positiva) | No lo dice |
| Estado RESOLVED | No es inconsistencia: el texto no le asigna fórmula (`branches`/`default_behavior`) |
| Zona horaria, precisión o redondeo | No lo dice |

**Consecuencia:** ningún SQL puede demostrar que trata «las inconsistentes»
según la documentación, porque el conjunto no está definido. El rechazo del
revisor sobre `inconsistent_data` no es refutable, y aceptarlo por defecto
tampoco sería correcto.

### 2.3 Opciones

| Opción | Qué hace | Ventaja | Coste o riesgo |
|---|---|---|---|
| **I1. Situación actual** | El rechazo bloquea | Seguro | La pregunta nunca se responde mientras el revisor rechace |
| **I2. Precisar la documentación** (fuente de autoridad) | El responsable de Confluence define qué es inconsistente (p. ej. qué relaciones entre creación, cierre y consulta invalidan la medida); se sincroniza con `POST /api/confluence/sync` | El revisor y el SQL tienen una cita; `inconsistent_data` pasa a ser comprobable | Es un cambio de contenido, decisión de negocio; no del sistema |
| **I3. Indeterminación declarada según los datos** | (a) El revisor tipa `inconsistent_data` con `claim="undefined_in_documentation"` (o con un contraejemplo concreto). (b) Una consulta de solo lectura, determinista, cuenta los registros de la selección en cada situación de 2.2, sin calificarlos de inconsistentes. (c) Si **ninguno** cae en una situación ambigua, la ambigüedad no afecta al resultado y se registra como tal. (d) Si alguno cae, la respuesta se publica **incompleta** (`evidence_sufficient=false`, causa `documentation_ambiguity`) con el número de casos afectados y la frase fija «La documentación no define si estas situaciones son inconsistentes». No se elige por el usuario | No inventa reglas ni descarta el rechazo: lo convierte en una limitación declarada y cuantificada | Una consulta adicional por paso. Contradice «no se emite un COUNT adicional» (`CLAUDE.md`), pensado para el tamaño del resultado: requiere decisión expresa. Hay que mantener la lista cerrada de situaciones. Un `claim` distinto (un contraejemplo) sigue bloqueando |
| **I4. Aclaración al usuario** | Con casos afectados, se pregunta cómo tratarlos (excluir, contar aparte) | El usuario decide su análisis | El usuario no es la autoridad de la regla de negocio; puede introducir un criterio no documentado (debe guardarse como `origin=user`, nunca como documental) |

**Recomendación:**

- **I2 como solución de fondo:** la documentación es la autoridad y hoy es
  incompleta.
- **I3 mientras tanto,** porque responde con la parte determinable y declara la
  ambigüedad solo cuando los datos la tocan, sin aceptar ni rechazar casos por
  una regla inventada.
- **I4 solo si quieres que el usuario fije el criterio,** y siempre como
  criterio `origin=user`.

**Con cualquier opción:**

- no se añaden restricciones temporales al SQL;
- la falta de un contraejemplo del revisor no acepta la consulta;
- un indeterminado nunca se cuenta como cumplido ni como incumplido.

### 2.4 Pruebas propuestas para I3 (si se elige)

| Caso | Resultado esperado |
|---|---|
| Selección sin registros en situaciones ambiguas | El resultado se publica y se registra «ambigüedad sin efecto (0 casos)» |
| Un caso con cierre posterior a la consulta | Respuesta incompleta, `documentation_ambiguity`, 1 caso afectado; la frase fija; ningún número presentado como completo |
| Un caso con tiempo negativo | Igual que el anterior; no se rotula «inconsistente» |
| `inconsistent_data` con un contraejemplo concreto | Sigue bloqueando |
| `inconsistent_data` sin `claim` o con `other` | Sigue bloqueando |
| Fallo de la consulta de situaciones | El paso falla de forma controlada; nunca se publica como completo |
| Conteo de cumplidos (`<= 8`) con un tiempo negativo | El caso se declara afectado y la respuesta queda incompleta; no se publica como cumplido aunque `<= 8` dé TRUE (protege el conteo inverso sin decidir que sea inconsistente) |

## Decisiones pendientes

1. **Q3:** opción A (estricta) o B (rotulada como interpretación).
2. **`inconsistent_data`:** I2, I3 o I4, o una combinación. I3 requiere
   autorizar la consulta adicional de solo lectura.
3. Hasta entonces, el orden y `inconsistent_data` siguen bloqueando la
   pregunta de E6 si el revisor real los rechaza.
