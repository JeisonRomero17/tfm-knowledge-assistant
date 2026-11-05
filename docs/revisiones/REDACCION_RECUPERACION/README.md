# Hechos de recuperación redactados por el backend (opción A)

Estado: implementado y probado con servicios simulados. **La validación real
falló** (ronda 3, trace `e02b1ac0d6f6`). El prompt de síntesis conserva dos
reglas anteriores que piden indicar la insuficiencia en la respuesta
(`synthesis_service.py:73-74` y `178-179`) y contradicen la opción A. Detalle
en `docs/revisiones/EJECUCION_REAL_2026-10-28/`. La propuesta aprobada está
en `PROPUESTA.md`.

## Capas

| Capa | Quién la redacta | Fuente |
|---|---|---|
| Hechos de recuperación (parcial, más filas, total conocido o desconocido, filas recuperadas) | backend, una sola vez, al principio | `result_size` → `result_limit_notes` |
| Contenido de negocio | modelo (`answer`) | evidencia citada (`value_claims`) |
| Suficiencia | backend: `evidence_sufficient` y frases fijas | `_assess_sufficiency` (sin cambios) |

## Implementación

**Composición** (`execution_scope_service.append_scope`). La respuesta se
monta en este orden:

1. el bloque "Resultados limitados o no confirmados", al inicio y solo si hay
   resultados no completos;
2. el cuerpo del modelo, sin modificar;
3. "Respuesta incompleta", con frases fijas solo para causas verificadas;
4. "Criterios aplicados".

**Frases fijas** (`VERIFIED_CAUSE_NOTES`). Solo existen para
`retrieval_limit`, `completeness_unconfirmed`, `unlinked_result` y
`unanswerable_part`. Quedan sin frase:

- `unresolved_operation` y `model_judgment`, que proceden del juicio del
  modelo; son casos de causa desconocida y se conserva solo
  `evidence_sufficient=false`;
- `failed_step`, que ya informa el bloque "Información pendiente".

**Prompt de síntesis.** Las reglas que pedían al modelo redactar el truncado,
la indeterminación o las filas recuperadas se sustituyen por una regla general:

- el backend redacta los hechos de recuperación y la suficiencia;
- el cuerpo no los repite ni los interpreta;
- las cantidades de negocio de la evidencia sí pertenecen al cuerpo (por
  ejemplo, el valor de un conteo calculado dentro de la fila).

**Revisor** (`SynthesisService._review_retrieval_assertions`):

- **Qué hace:** una llamada LLM con salida estructurada cerrada
  (`RetrievalAssertionReview`). Extrae `{quote, kind}` con `kind` en
  `partial`, `complete`, `more_exist`, `more_unknown`, `no_more`,
  `result_total`, `retrieved_count` o `sufficiency`. Tiene instrucción de no
  extraer cantidades de negocio ni enumeraciones.
- **Qué comprueba el backend:** que cada cita sea literal en el cuerpo. Eso
  solo acredita su procedencia.
- **Decisión (opción A):** cualquier afirmación de esas clases en el cuerpo es
  un defecto (`retrieval_assertion_in_body`) que se corrige.
- **Cuándo se invoca:** solo si algún resultado de Monday o SQL con éxito
  tiene `truncated` distinto de `False`, es decir, truncado, indeterminado o
  incoherente.
- **Si falla:** una excepción, una estructura inválida o una cita vacía o no
  literal provocan `SynthesisEvidenceError`, sin reintentos. El cuerpo no se
  publica como validado. Los errores del proveedor (`APIError`) se propagan
  sin enmascarar.

**Flujo y presupuesto.**

- **Revisión inicial** del cuerpo.
- **Corrección:** si hay defectos de cualquier tipo (referencias, operaciones,
  valores o afirmaciones de recuperación), una única corrección de síntesis,
  como antes.
- **Verificación del cuerpo corregido:** una única revisión.
- **Persistencia:** si las afirmaciones persisten, `SynthesisEvidenceError`.
- **Sin ciclos adicionales.**

**Diagnóstico.**

- `[SYNTHESIS RETRIEVAL REVIEW]` registra `{attempt, outcome, kinds}`.
- `[SYNTHESIS CORRECTION]` añade
  `retrieval_assertion_in_body` con referencias `retrieval_assertions[i]:kind`.
- Ninguno incluye texto citado, valores de filas ni secretos.

## Llamadas adicionales al LLM

- **Máximo por respuesta: 2 llamadas** al revisor (inicial y del cuerpo
  corregido). Solo ocurren cuando hay resultados no completos.
- **Con resultados completos o solo RAG: 0.**
- La corrección de síntesis ya existía (máximo 1) y no cambia de límite. Ahora
  también puede activarla una afirmación de recuperación.
- **Total por síntesis con resultados no completos: hasta 4 llamadas** (2 de
  síntesis y 2 de revisión). Antes eran hasta 2.

## Límites de la garantía

- **Detección semántica:** la detección depende del LLM revisor, que puede
  omitir afirmaciones. La cita literal solo acredita que el fragmento existe
  en el cuerpo, no que se hayan extraído todas.
- **Clasificación:** el revisor puede clasificar como recuperación una
  cantidad de negocio, lo que provocaría una corrección innecesaria, o al
  revés. La instrucción lo restringe, pero no lo garantiza.
- **Resultados completos:** no hay revisión. Una afirmación de recuperación en
  el cuerpo de una respuesta con resultados completos no se detecta. Riesgo
  aceptado por el presupuesto.
- **Lo que sí es determinista:**
  - los hechos se redactan desde metadatos verificados;
  - aparecen una sola vez;
  - la decisión de la opción A la toma el código;
  - no se reescribe el cuerpo;
  - no se publica un cuerpo cuya revisión falló.

## Pruebas

`verificar_hechos_recuperacion.py` (16 pruebas, servicios simulados):

1. **Hechos por estado:** truncado con total desconocido y conocido,
   indeterminado, incoherente y completo (sin bloque); en una consulta
   compuesta solo aparece la parcial.
2. **Orden:** hechos, cuerpo, respuesta incompleta y criterios; el bloque de
   hechos aparece una sola vez.
3. **Separación:** cambiar el cuerpo no altera los hechos ni la suficiencia.
4. **Contradicción real** (cuerpo del caso 3 de la ronda 2): se detecta, se
   corrige y se publica el cuerpo limpio; si persiste, se rechaza dentro del
   presupuesto (2 revisiones y 2 síntesis).
5. **Revisor:**
   - las citas no literales o vacías, una estructura inválida y una excepción
     no publican el cuerpo, con una sola llamada;
   - `APIError` se propaga;
   - no se invoca con resultados completos ni solo RAG.
6. **Opción A:** una afirmación coherente también se corrige.
7. **Cantidades de negocio:** "Hay 101 registros" de un `COUNT` se publica; el
   prompt del revisor excluye las cantidades de negocio.
8. **Frases de suficiencia:** solo para causas verificadas; `model_judgment`
   conserva `false` sin inventar una causa.
9. **Diagnóstico:** solo tipos, sin citas.
10. **Reglas generales:** sin casos de negocio y sin reescritura del cuerpo.

**Pruebas anteriores adaptadas** al contrato nuevo, sin retirar validaciones:

- Las simulaciones de síntesis atienden la llamada del revisor y leen la
  llamada de síntesis, no la última.
- `verificar_sintesis_truncado.py` comprueba ahora que el backend redacta los
  hechos y que el prompt ya no pide al modelo redactarlos.
- El fixture SQL de `verificar_evidencia_sintesis.py` declara su tamaño.

**Esquemas estrictos:** `RetrievalAssertionReview` y `SynthesisGeneration` se
convierten localmente con el SDK, sin red.

Último resultado: 713 pruebas correctas en la cadena completa y en todas las
clases.

## Coherencia del contrato (posterior a la ronda real 3)

**Causa del fallo real.** Se revisó el prompt completo ya ensamblado, con todos
sus bloques `+=`, el prompt del revisor y el mensaje de corrección. Además de
las dos reglas detectadas, había otras contradicciones con la opción A:

- **Línea 73** ("indícalo claramente"): obligaba a declarar cualquier
  insuficiencia.
- **Línea 178** ("Cuando evidence_sufficient sea false, indícalo
  claramente"): ídem.
- **Regla de tamaño:** atribuía al backend toda "la suficiencia", lo que
  también impedía al modelo explicar la falta de información documental.
- **Revisor:** extraía cualquier afirmación de suficiencia, incluidas las
  explicaciones útiles de qué falta.
- **Mensaje de corrección:** prohibía "suficiencia" en general.

**Contrato coherente.**

| Situación | Quién redacta | Revisor | Corrección |
|---|---|---|---|
| Resultado incompleto de una herramienta (parcial, más filas, totales, filas recuperadas y su efecto en la operación) | backend: bloque inicial y frase de causa verificada | lo busca (`retrieval_insufficiency` y demás clases) | retira solo esas afirmaciones |
| Falta de información (dato, documento o regla ausente, parte no respondible, fuente que falló) | modelo: explicación breve de qué falta | no la extrae | exige conservarla |
| Petición mixta | ambos, en capas separadas | solo límites de recuperación | retira límites y conserva contenido y explicación |

- La clase `sufficiency` se sustituye por `retrieval_insufficiency`, que cubre
  solo la insuficiencia atribuida a límites de recuperación.
- No se eliminó ninguna validación. La explicación útil de la falta de
  información se mantiene en el prompt (REGLAS, SUFICIENCIA e IDIOMA).
- No se añadieron ejemplos de negocio.

**Diagnóstico sin datos de negocio.**

- Los registros siguen sin guardar cuerpos ni filas: el revisor solo registra
  clases, y la corrección solo códigos y referencias.
- `[SYNTHESIS SUFFICIENCY]` registra `request_quote`, que es un fragmento de la
  pregunta del usuario (ya registrada por `[API]`), no el cuerpo.
- Para inspeccionar frases se usan muestras sintéticas generadas en local
  (`MUESTRAS_SINTETICAS.md`).

**Límites.**

- En ejecución real no se conoce la frase exacta que motiva una corrección,
  solo su clase. Para verla habría que activar de forma explícita un registro
  de depuración, que no existe por defecto.
- La frontera entre "límite de recuperación" y "falta de información" la
  aplica el LLM revisor. Una explicación de falta de información puede
  clasificarse por error como límite (provocaría una corrección que debe
  conservarla) o al revés (pasaría sin detectarse).
- Sigue sin comprobarse en real que el modelo cumpla el contrato corregido.

**Pruebas** (`verificar_coherencia_suficiencia.py`, 10):

- coherencia del prompt ensamblado, del revisor y del esquema;
- las tres situaciones;
- corrección que retira límites y conserva la explicación;
- cantidad de negocio en una petición mixta;
- presupuesto y rechazo;
- registros sin cuerpo.

Además, se ajustaron 3 pruebas existentes al texto y la clase nuevos.

**Resultado:** 723 pruebas correctas en la cadena completa y en todas las
clases.

**Diff aislado:** `COHERENCIA.diff`, frente a una instantánea previa a la
edición.

## Validación real tras la coherencia (ronda 4)

**Fallida** (trace `2efde92df5e6`). Tras la corrección quedó una afirmación
`retrieval_insufficiency` y la síntesis se rechazó. No se puede distinguir si
la frase la escribió el modelo o el revisor la clasificó por error. Detalle en
`docs/revisiones/EJECUCION_REAL_2026-10-28/`.

## Salida parcial verificada

Implementada con autorización. Probada con servicios simulados, **sin
validación real**.

**Activación** (`SynthesisService.synthesize`). Solo si, tras la corrección,
todos los defectos restantes son `retrieval_assertion_in_body`. Siguen dando
`synthesis_validation_error` con `status=failed`:

- referencias inválidas o ausentes;
- operaciones mal declaradas;
- valores sin respaldo;
- pasos sin vincular;
- fallos del revisor.

Los errores del proveedor se propagan. No añade llamadas al modelo: es el
mismo presupuesto de 2 síntesis y 2 revisiones.

**Contenido** (`execution_scope_service.partial_answer`). Solo texto del
backend:

1. la apertura fija `PARTIAL_SYNTHESIS_OPENING`;
2. "Resultados limitados o no confirmados";
3. "Respuesta incompleta", con las causas verificadas;
4. "Criterios aplicados";
5. "Información pendiente", si hubo fallos (lo añade el orquestador).

No incluye el cuerpo rechazado, sus citas, sus operaciones ni ningún listado.

**Causas.** Se evalúan en modo conservador desde los metadatos, sin las
operaciones del cuerpo rechazado, y se añade `synthesis_withheld`.
`evidence_sufficient` es siempre `false`.

**Fuentes.** Son las evidencias de los pasos cuyos hechos se publican
(`published_fact_step_ids`): los que aparecen en el bloque de límites o en
"Criterios aplicados".

**Respuesta pública.** Sin campos nuevos.

- `status=success` y `error={"type": "partial_synthesis", "message": ...,
  "details": [{"code": "retrieval_assertion_in_body"}]}`.
- Si hubo fallos de herramienta, se conserva `partial_tool_failure` con sus
  detalles y se añade el detalle `partial_synthesis`.

**Continuidad.** En una salida parcial, `context_reliable` exige:

- que no haya pasos fallidos;
- que cada paso SQL tenga un `analysis_scope_id` preparado, sin
  `preparation_error`;
- que haya fuentes publicadas, que proceden de hechos verificados.

El cuerpo rechazado no se guarda en el turno: `answer` es el texto del
backend. El foco conserva la selección y sus criterios, con
`retrieved_rows_complete=false`.

**Diagnóstico.**

- `[SYNTHESIS CORRECTION]` registra el resultado `partial_synthesis`.
- `[SYNTHESIS FALLBACK]` registra códigos, causas y pasos de las fuentes,
  sin el cuerpo.

**Frontend** (verificación estática, sin cambios):

- muestra `answer`, que empieza con la apertura fija;
- muestra el aviso "La evidencia disponible podría ser insuficiente" por
  `evidence_sufficient=false`;
- no muestra `error.message` en respuestas `success`, así que el aviso de
  `partial_synthesis` solo se ve a través del texto de la respuesta.

**Límites.**

- La salida parcial no entrega el contenido de negocio que el modelo podría
  haber dado (por ejemplo, el rango de identificadores recuperados): solo
  hechos del backend.
- En el camino normal (no parcial), `context_reliable` sigue usando solo
  "sin pasos fallidos". La exigencia adicional de ámbito y fuentes se aplica
  únicamente a la salida parcial.
- El frontend no distingue visualmente `partial_synthesis` de otros casos con
  `evidence_sufficient=false`, más allá del texto de apertura.

**Pruebas.**

- `verificar_salida_parcial.py` (13 nuevas). Usa como datos de prueba los
  cuerpos reales rechazados en la ronda 5.
- Se actualizaron 2 pruebas que esperaban un error en ese mismo caso.
- Resultado: 739 pruebas correctas en la cadena completa y en todas las
  clases.
- Diff aislado: `SALIDA_PARCIAL.diff`.

## Validación real de la salida parcial (ronda 6)

**Aprobada** (traces `3d7aac9fa07a` y `ee9cb73ae9c3`).

- **Listado:** se activó la contingencia tras 2 síntesis y 2 revisiones. La
  respuesta fue `partial_synthesis` con `evidence_sufficient=false`, la fuente
  `public.movement_attempts` y solo texto del backend.
- **Seguimiento:** conservó la población y respondió 101 con su propio
  `COUNT`.
- **Límite:** el generador no produjo un cuerpo válido para "listar todos"
  sobre un resultado truncado en ninguna de las rondas 3 a 6.

Detalle en `docs/revisiones/EJECUCION_REAL_2026-10-28/`.
