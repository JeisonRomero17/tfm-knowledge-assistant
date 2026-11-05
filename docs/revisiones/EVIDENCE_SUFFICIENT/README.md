# Contrato de `evidence_sufficient`

Estado: implementado y probado con servicios simulados. Validación real
parcial (2026-10-28, `docs/revisiones/EJECUCION_REAL_2026-10-28/`):

- **Listado truncado de "todos":** `evidence_sufficient=false` con
  `retrieval_limit`.
- **Seguimiento elíptico:** conservó el análisis activo y respondió el
  conteo con `true`.

Pendiente: la existencia sobre un truncado y la redacción del truncado.

## Decisiones del usuario

1. `evidence_sufficient` significa que la evidencia permite responder
   **íntegramente la operación solicitada**.
2. La continuidad conversacional usa una condición interna propia, separada
   de `evidence_sufficient` y sin cambiar la API pública.
3. El frontend debe distinguir una respuesta parcial por límites de
   recuperación de una evidencia insuficiente, con causas verificadas. Si el
   contrato no lo permite, hay que indicarlo antes de añadir campos (ver al
   final).

## Origen

El mismo listado truncado de "todos" dio `false` en una ejecución y `true` en
otra (traces `27c2861eeea5` y `fa896709e3e3`). Ninguna regla relacionaba un
resultado parcial con la operación pedida. Además, el campo se usaba también
como condición de foco conversacional en el Planner.

## Diseño implementado

### Una evaluación por operación (`SynthesisGeneration.operations`)

El modelo declara una entrada por cada operación que pide la pregunta:

- `request_quote`: el fragmento literal de la pregunta.
- `evidence_ids`: las evidencias necesarias para resolverla.
- `requires_full_tool_result`: si exige todas las filas o elementos que
  produjo la herramienta, como enumerarlos todos o deducir en la respuesta un
  total, un extremo o una ausencia a partir de las filas devueltas.
- `resolved`: si la respuesta la resuelve íntegramente.

Dos distinciones importantes:

- **Resultado completo del SQL no es población completa.** Un `COUNT`, un
  `LIMIT` solicitado o una agregación devuelven un resultado completo
  (`truncated=false`) y resuelven su operación sin recuperar todos los
  registros base.
- **Un máximo o un mínimo no exigen siempre el listado completo.** Calculados
  por la herramienta (agregación, u orden y límite), no lo necesitan. Solo
  exigen el resultado completo si se deducen de filas devueltas.

### Consecuencias deterministas (`SynthesisService._assess_sufficiency`)

El backend solo reduce el valor, nunca lo eleva, y registra causas
verificadas:

| Causa | Condición |
|---|---|
| `retrieval_limit` | una operación con `requires_full_tool_result=true` usa un resultado con `truncated=true` |
| `completeness_unconfirmed` | lo mismo con `truncated=null` o metadatos incoherentes |
| `unresolved_operation` | el modelo declara una operación no resuelta |
| `unlinked_result` | una consulta que produjo evidencia no está vinculada a ninguna operación, tras un intento de corrección |
| `unanswerable_part` | un paso SQL devolvió `not_answerable` |
| `failed_step` | un paso falló o se omitió (también lo añade el orquestador) |
| `model_judgment` | el modelo declaró `false` sin otra causa verificada |

Además:

- Un truncado solo afecta a las operaciones que lo necesitan completo. En una
  petición compuesta, "dame ejemplos y cuántos hay" sigue siendo suficiente
  aunque el listado esté truncado.
- **No basta con las evidencias citadas.** La cobertura se comprueba sobre
  todas las consultas que produjeron evidencia. Omitir una no oculta la parte
  que quedó sin responder.
- **Sin operaciones declaradas (modo conservador):** se exige el resultado
  completo de todas las consultas.

### Validaciones del contrato (`_generation_issues`)

Todas tienen un único intento de corrección:

- `request_quote` debe ser literal en la pregunta.
- Los `evidence_ids` de cada operación deben existir.
- **Valores afirmados (`value_claims`).** Es una comprobación **limitada**
  (ver la sección siguiente).
- **Si los defectos persisten tras la corrección,** la síntesis falla con
  `SynthesisEvidenceError`, igual que con referencias inválidas.

### Valores afirmados: comprobación limitada

La primera versión aceptaba cualquier cifra presente en la evidencia citada,
en su resumen o en la pregunta. Una revisión encontró que eso no acredita su
uso correcto, y que además:

- aceptaba números del SQL generado o de las explicaciones (`LIMIT 100`);
- partía fechas e identificadores en sus dígitos (el día de una fecha
  respaldaba cualquier "30");
- perdía el signo (`-5` coincidía con `5`);
- aceptaba una cantidad de la pregunta como si se hubiera recuperado.

**Contrato actual.** Cada cifra, fecha o identificador distinto de `answer`
debe declararse en `value_claims` con su procedencia:

- **`evidence_value`:** una referencia a un campo concreto de una evidencia
  **citada**. Puede ser una columna de las filas SQL (con `row` opcional), un
  campo del elemento Monday, `result_summary.<campo>` o `text` de un fragmento
  documental. Nunca el SQL generado ni las explicaciones.
- **`derivation`:** `sum`, `difference` o `percentage` sobre operandos de la
  evidencia. El backend recalcula y acepta el redondeo a los decimales que se
  muestran. Una suma sobre una columna exige un resultado completo; si no, el
  cálculo corresponde a la herramienta. `difference` y `percentage` exigen
  valores únicos.
- **`question_parameter`:** un valor que aparece en la pregunta, para
  repetir lo que pidió el usuario.

El tokenizador tiene tipos y no confunde fechas (ISO o `d/m/a`), horas,
identificadores (por ejemplo `INV-1030`) y números con signo y separadores.
La comparación con la evidencia también es tipada. Un valor de la respuesta
sin declarar se rechaza aunque aparezca en la evidencia.

**Lo que acredita.** Que el valor coincide con el campo, el cálculo o el
parámetro **declarados**.

**Lo que no acredita (respaldo semántico, depende del modelo):**

- **Atribución:** que la frase atribuya el valor a la entidad o métrica
  correcta. Un identificador declarado como tal se acepta aunque la frase lo
  presente como conteo.
- **Parámetros de la pregunta:** que `question_parameter` se use solo para
  repetir lo pedido y no como cantidad recuperada. El prompt lo prohíbe, pero
  el backend no puede detectarlo.
- **Afirmaciones que no son valores:** nombres, estados y relaciones.

### Continuidad conversacional (`context_reliable`, interna)

- **Cómo se calcula:** el orquestador la marca `true` si el turno terminó con
  éxito y sin pasos fallidos. Con confirmación de Monday, tampoco puede haber
  pasos omitidos. Los fallos de preparación y validación se registran como
  pasos fallidos, así que la ponen en `false`.
- **Dónde se guarda:** en el payload JSONB del turno, sin DDL nueva.
- **Quién la usa:** el Planner (`build_recent_successful_focus` y
  `prepare_planner_context`) la usa en lugar de `evidence_sufficient`. Un
  listado truncado sin fallos sigue siendo antecedente y conserva la
  población y sus filtros.
- **Turnos anteriores sin la clave:** mantienen el criterio previo
  (`evidence_sufficient=true`).
- **Filas recuperadas frente a población:** cada población del foco incluye
  `retrieved_rows_complete`. El prompt del Planner indica que una población
  se define por sus criterios y que unas filas parciales no son toda la
  población.

### API pública sin cambios

`insufficiency_causes` y `context_reliable` viajan en el resultado interno del
orquestador. `QueryResponse.model_validate` los ignora, y una prueba lo
comprueba.

## Qué determina el backend y qué depende del modelo

**Determinado por el backend:**

- No elevar nunca la suficiencia.
- Reducirla a `false` cuando:
  - una operación que exige el resultado completo usa un truncado o un
    indeterminado;
  - queda una consulta sin vincular;
  - hay una parte no respondible;
  - falló un paso.
- Rechazar citas no literales e identificadores inexistentes.
- Rechazar valores sin procedencia declarada, valores que no coinciden con su
  campo, operandos no citados, cálculos que no cuadran y sumas sobre
  resultados incompletos.
- Separar la continuidad de la suficiencia y marcar la completitud de las
  filas en el foco.
- No exponer campos nuevos en la API.

**Depende del modelo:**

- Descomponer bien la pregunta en operaciones y no omitir ninguna. La
  cobertura obliga a vincular cada consulta, pero no garantiza que la
  descomposición sea correcta.
- Declarar con acierto `requires_full_tool_result`. Si declara `false` para
  "listar todos", el backend no puede detectarlo, porque no infiere la
  operación a partir de palabras de la pregunta.
- Declarar `resolved` con honestidad.
- Atribuir cada valor a la entidad y la métrica correctas, y usar
  `question_parameter` solo para repetir lo pedido.
- Respaldar las afirmaciones que no son valores: nombres, estados y
  relaciones.
- La interpretación de `retrieved_rows_complete` por parte del Planner.

## Frontend: limitación del contrato actual

**El contrato público actual no permite distinguir** una respuesta parcial por
límites de recuperación de una evidencia insuficiente:

- `QueryResponse` solo expone `evidence_sufficient` (booleano), `answer` y
  `error`, que es `null` en las respuestas con éxito.
- El bloque "Resultados limitados o no confirmados" forma parte del texto de
  `answer`. Analizarlo no sería una causa verificada.

Las causas ya existen internamente (`insufficiency_causes`). Para que el
frontend las use **haría falta añadir un campo público**, por ejemplo una
lista de causas o un estado de completitud. Por ejemplo, una respuesta parcial
por recuperación sería aquella cuyas causas son solo `retrieval_limit` y
`completeness_unconfirmed`.

**No se ha añadido.** Queda pendiente de tu aprobación del campo y su forma.

## Pruebas

`verificar_suficiencia_operaciones.py` (46 pruebas, servicios simulados):

- **Operaciones simples:**
  - listado completo sobre un truncado, y sobre un indeterminado;
  - existencia sobre un truncado;
  - `COUNT` sin filas base;
  - `LIMIT` solicitado como resultado SQL completo;
  - extremo resuelto por orden y límite, frente a deducido de filas truncadas;
  - vacío completo;
  - el backend no eleva el juicio del modelo;
  - operación no resuelta y parte `not_answerable`.
- **Operaciones compuestas:**
  - solo la operación que exige el listado completo queda afectada;
  - subconjunto más conteo sigue siendo suficiente;
  - omitir la evidencia truncada no oculta la parte sin responder
    (corrección y después `unlinked_result`);
  - la cobertura se basa en las operaciones, no solo en las citas;
  - modo conservador sin operaciones declaradas.
- **Atribución:**
  - un valor presente en la evidencia pero no declarado se rechaza;
  - un valor ligado a otra métrica se rechaza;
  - una evidencia no citada no respalda nada;
  - el SQL generado y las explicaciones no son campos de evidencia;
  - una prueba documenta el límite: la atribución semántica depende del
    modelo.
- **Cantidad pedida y no recuperada:**
  - un "3" de la pregunta no respalda que se recuperaran 3;
  - ligado a `returned_count=2`, se rechaza;
  - `question_parameter` exige que el valor esté en la pregunta;
  - una prueba documenta el límite de repetir lo pedido.
- **Derivaciones:**
  - suma sobre una columna completa;
  - una suma incorrecta se rechaza, y un redondeo válido se acepta;
  - una suma sobre un resultado truncado se delega a la herramienta;
  - porcentaje y diferencia con su redondeo y su signo;
  - `difference` exige valores únicos.
- **Tipos:**
  - el tokenizador separa fechas, horas, identificadores y números;
  - una fecha no respalda un número;
  - un identificador no respalda su sufijo;
  - se conserva el signo;
  - los decimales con separadores se comparan correctamente;
  - una afirmación debe contener un único valor.
- **Flujo:**
  - un valor inválido se rechaza tras una corrección, y la corrección puede
    arreglarlo;
  - los marcadores de lista no cuentan como valores;
  - se validan las citas y los ids de las operaciones;
  - se conserva la validación de referencias existente.
- **Continuidad:**
  - un turno truncado y fiable sigue siendo antecedente, con
    `retrieved_rows_complete=false`;
  - un turno con fallos no lo es, aunque estuviera marcado como suficiente;
  - se respeta el criterio previo en turnos anteriores sin la clave;
  - las filas completas se marcan como completas.
- **Orquestador:**
  - el listado truncado da `evidence_sufficient=false`, causa
    `retrieval_limit` y `context_reliable=true`, sin campos nuevos en
    `QueryResponse`;
  - un fallo parcial añade `failed_step` y rompe la continuidad;
  - el payload del turno guarda `context_reliable`.
- **Reglas:** los prompts no contienen casos de negocio.

**Fixtures corregidos.** Afirmaban valores sin respaldo o sin procedencia
declarada:

- `verificar_evidencia_sintesis.py`:
  - el helper `generation` pasa de "5 tareas." (sin respaldo en la mayoría de
    sus pruebas) a "Tareas encontradas.";
  - acepta `claims`, y hay un nuevo helper `claim`;
  - las pruebas con cifras las declaran.
- `verificar_trazabilidad_fragmentos_rag.py`: el fragmento contiene
  "8 horas" y la respuesta declara esa cifra con `field=text`.
- `verificar_resultado_sql_vacio.py`: "0 casos." se declara ligado a la
  columna `count`.
- `verificar_conteo_sla_documentado.py` (archivo con cambios previos del
  usuario): en una prueba, la respuesta simulada es "1 tarea.", declarada
  con `result_summary.total_count`.

Último resultado: 663 pruebas correctas en la cadena completa y en todas las
clases.

## Comprobación real propuesta

1. **Listado truncado:** en una conversación nueva, "Lista todos los intentos
   de movimiento de Boreal.".
   - Esperado: `evidence_sufficient=false` y
     `[SYNTHESIS SUFFICIENCY]` con `causes=["retrieval_limit"]`.
   - La operación debe declarar `requires_full_tool_result=true`.
2. **Seguimiento elíptico:** en la misma conversación, "¿Y cuántos hay en
   total?". El Planner recibe el análisis activo (turno fiable) y responde el
   `COUNT` con `evidence_sufficient=true`.
3. **Existencia sobre el mismo resultado truncado:** por ejemplo, "¿Hay algún
   intento de movimiento en Boreal?". Debe dar `true` aunque el resultado esté
   truncado.
