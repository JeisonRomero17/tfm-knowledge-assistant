# Ejecuciones reales del 2026-10-28

Las ejecutó el asistente con autorización del usuario sobre una instancia
propia del backend (`127.0.0.1:8001`), con la configuración existente. El
uvicorn del usuario (puerto 8000) no se tocó.

- **Servicios:** OpenAI, Monday, Confluence y PostgreSQL reales.
- **Datos:** solo consultas de lectura sobre datos de negocio, más el guardado
  habitual del historial.
- **Sin cambios durante cada ronda:** ni seeds, ni migraciones, ni
  sincronizaciones, ni código.
- **Sin repeticiones:** cada caso se ejecutó una vez.

**Revisión de secretos.** Antes de copiarlos, se buscaron en los archivos
claves, tokens, contraseñas, cabeceras de autorización y cadenas de
conexión. Solo aparecen la etiqueta de la etapa "OpenAI responses.parse", un
aviso de HuggingFace que indica que no hay token configurado (sin valor) y la
URL local de la instancia.

## Ronda 1 (`ronda_1/`)

Código hasta `ORDEN_REPRESENTACION`.

| Caso | Trace | Resultado |
|---|---|---|
| 1. Las 3 facturas más recientes | `5175f692e855` | **Aprobado.** SQL estructurado `ORDER BY "issue_date" DESC LIMIT 3`, sin reparación. `[RESULT SIZE]` 3/3/false. Suficiencia `true` sin causas. |
| 2. Facturas con importe negativo | `c29fe4eb5988` | **Fallido.** El modelo declaró `0` como `literal`, y la reparación quitó el operando. `[SQL REPAIR REJECTED]` evitó ejecutar una consulta incorrecta. No se registró el candidato reparado. |
| 3. Todos los intentos de movimiento de Boreal | `8bc7a2dbfc4c` | **Fallido.** El intérprete propuso `entity="movement_attempts"` sin esquema, y no había validación contra el registro. |
| 4. "¿Y cuántos hay en total?" | — | **No probado:** el caso 3 no produjo el listado. |

## Correcciones entre rondas

Autorizadas por el usuario. Pruebas en `verificar_identidad_derivacion.py`.

**Caso 3: identidad de la entidad (`merge_analysis_change`).**

- Se valida `entity` contra las tablas autorizadas del dominio en
  `SCHEMA_REGISTRY`, antes de la revisión del estado.
- Se guarda el identificador canónico `esquema.tabla`.
- Un nombre sin esquema solo se resuelve si corresponde a una única tabla
  autorizada. Con ambigüedad, una tabla no autorizada o una de otro dominio,
  se produce un error con la lista de identificadores válidos, que pasa por
  el intento de corrección habitual.
- Un ámbito guardado con un nombre no canónico solo se acepta si resuelve a
  la misma tabla.
- No se elige la primera coincidencia ni se amplían permisos.

**Caso 2: constante acreditada.**

- **Revisión de las entradas reales del modelo.** La generación y la
  reparación ya recibían en el esquema `value_source` y `derivation`, y la
  regla general al final de un system de unas 18 000 posiciones. Lo que
  faltaba era un dato que vinculara el criterio concreto con la constante.
- **`accredited_derivation(statement)`.** El backend calcula la derivación
  con el léxico cerrado existente, solo si la statement tiene un único
  significado sin ambigüedad.
  `build_sql_request_payload` la incluye en `accredited_derivations` para los
  criterios `origin=user`, tanto en la generación como en la reparación.
- **Error de compilación.** Cuando las cifras no coinciden, el mensaje repite
  la derivación acreditada como única constante admitida.
- **Lo que no cambia.** El compilador sigue validando lo que devuelve el
  modelo. Una derivación afirmada pero no acreditada se rechaza, y también se
  rechazan los operandos eliminados y las constantes injustificadas.
- **Regla general nueva en el prompt** ("DERIVACIONES ACREDITADAS"), sin
  ejemplos de casos concretos.
- **Diagnóstico.** `[SQL REPAIR CANDIDATE]` registra `domain`, `answerable` y
  la consulta estructurada o el SQL reparado antes de cualquier rechazo.

**Pruebas.**

- 15 nuevas: nombres completos, nombres únicos sin esquema, ambiguos, no
  autorizados y de otro dominio, seguimiento con nombre guardado, decisión
  real del log hasta la generación, corrección de una entidad irresoluble,
  derivaciones acreditadas y no acreditadas, entradas reales de generación y
  reparación, reproducción del caso 2, candidato registrado antes del rechazo,
  y regla general.
- Resultado: 691 pruebas correctas en la cadena completa y en todas las
  clases.

## Ronda 2 (`ronda_2/`)

Código con las correcciones anteriores.

| Caso | Trace | Resultado |
|---|---|---|
| 2. Facturas con importe negativo | `d9c8591af90f` | **Aprobado.** |
| 3. Todos los intentos de movimiento de Boreal | `5e9b551c5fac` | **Aprobado en ejecución y suficiencia. Fallido en redacción.** |
| 4. "¿Y cuántos hay en total?" (conversación del caso 3) | `70ecfe2798b1` | **Aprobado.** |

**Caso 2:**

- La generación declaró `value_source=derived` con
  `{meaning: negative, expression_quote: negativo}` al primer intento.
- Compiló `WHERE ("total_amount" < '0')` por la vía estructurada, sin
  reparación. Es la primera validación real de las constantes del
  compilador estructurado.
- `[RESULT SIZE]` 0/0/false y suficiencia `true` sin causas.
- El estado de análisis usó su intento de corrección habitual para separar el
  filtro de `population`.

**Caso 3:**

- **Entidad:** el modelo volvió a proponer `movement_attempts`, y el backend
  la resolvió a `public.movement_attempts`
  (`[ANALYSIS STATE] Entidad canónica`).
- **SQL:** `SELECT "attempt_id" FROM public.movement_attempts;`.
- **`[RESULT SIZE]`:** 100/null/true, con el aviso del backend.
- **Suficiencia:** `false`, con las causas `unresolved_operation` y
  `retrieval_limit` y una operación con `requires_full_tool_result=true`.
- **Defecto de redacción:** la respuesta dice "no se confirma … si existen
  más registros", aunque `truncated=true` lo confirma. Es la misma confusión
  corregida en el prompt el mismo día, que el modelo repitió. Depende del
  modelo y no se corrigió en esta ronda.
- **Diagnóstico incompleto:** la síntesis necesitó un intento de corrección,
  pero el log no registra los defectos que la provocaron (solo "Referencias o
  contrato inválidos").

**Caso 4:**

- La revisión de alcance devolvió `same_selection`, y el Planner recibió el
  análisis activo aunque el turno anterior terminó con
  `evidence_sufficient=false`. Esto valida en real la continuidad separada de
  la suficiencia.
- `SELECT COUNT(*) AS count FROM public.movement_attempts;` → 101.
- `[RESULT SIZE]` 1/1/false, suficiencia `true` y respuesta "Hay **101** en
  total."

## Ronda 3 (`ronda_3/`): opción A de hechos de recuperación

Código con `REDACCION_RECUPERACION` (opción A). Una sola petición; el
seguimiento no se ejecutó.

**Petición 1:** "Lista todos los intentos de movimiento de Boreal.", en una
conversación nueva (`8ac49b1e-f3ac-4511-a587-7ddf9cf44147`), trace
`e02b1ac0d6f6`. **Resultado: fallida en la síntesis**, con
`synthesis_validation_error`.

**Ejecución: correcta.**

- Entidad canónica `public.movement_attempts`.
- `SELECT "attempt_id" FROM public.movement_attempts;`.
- `[RESULT SIZE]` 100/null/true y `metadata_consistent=true`.

**Síntesis:**

- **Intento 1:** `evidence_sufficient=false`. El revisor encontró
  `sufficiency`, `more_unknown` y `retrieved_count`.
- **Corrección:** se pidió con tres defectos `retrieval_assertion_in_body`.
- **Intento 2:** el revisor encontró `sufficiency`, `partial`,
  `retrieved_count` y `more_unknown`. El resultado fue `rejected`.
- **Lo que funcionó:** no se publicó el cuerpo y se respetó el presupuesto.

**Llamadas y tiempos:**

- 2 llamadas de síntesis, 2 de revisión y 1 corrección. Coincide con el
  máximo previsto.
- Tiempo total: 24,19 s. De ellos, la preparación del estado tardó 2,77 s, el
  plan de salida 1,90 s, la generación SQL 5,54 s y la base de datos 0,09 s.
  El resto se reparte entre catálogo, planner, síntesis y revisión.

**Seguimiento "¿Y cuántos hay en total?": no ejecutado.** La respuesta del
listado falló y el turno no es un antecedente fiable.

**Causa, confirmada por lectura de código.** El prompt de síntesis conserva
dos reglas anteriores que contradicen la opción A y que no se retiraron al
implementarla:

- `synthesis_service.py:73-74`: "Si la evidencia no permite responder
  completamente la pregunta, indícalo claramente."
- `synthesis_service.py:178-179`: "Cuando evidence_sufficient sea false,
  indícalo claramente en la respuesta y no inventes información."

El modelo siguió esas reglas en ambos intentos, lo que explica la clase
`sufficiency` en los dos. Las clases `more_unknown`, `partial` y
`retrieved_count` indican que además redactó la recuperación pese a la regla
nueva. El texto de los cuerpos no se conserva, porque el diagnóstico solo
registra clases.

**Observación aparte (no corregida).** El intérprete de estado redactó
`population` como "Intentos de procesamiento o sincronización de los
movimientos con el WMS en Boreal.", tomando la descripción del catálogo en
lugar de la pregunta. No afectó al SQL.

**Límites del diagnóstico.**

- No se conocen las frases exactas del modelo.
- Sin la contradicción del prompt no se ha comprobado si el modelo cumpliría
  la opción A.
- Que el revisor clasifique como `retrieved_count` frases de contenido como
  "identificadores recuperados" sigue siendo un riesgo de falsos positivos.

## Ronda 4 (`ronda_4/`): contrato coherente

Código con la corrección de coherencia (`REDACCION_RECUPERACION/COHERENCIA.diff`).
Una sola petición; el seguimiento no se ejecutó.

**Petición 1:** "Lista todos los intentos de movimiento de Boreal.", en una
conversación nueva (`c08f6568-4793-4c2b-9620-ef23dfe5a6c3`), trace
`2efde92df5e6`. **Resultado: fallida en la síntesis**, con
`synthesis_validation_error`.

**Ejecución: correcta.**

- Entidad canónica `public.movement_attempts`.
- `SELECT "attempt_id" FROM public.movement_attempts;`.
- `[RESULT SIZE]` 100/null/true y `metadata_consistent=true`.

**Revisor y correcciones:**

- **Intento 1:** `retrieval_insufficiency`, `retrieved_count`,
  `result_total` y `partial`. Se pidió una corrección con 4 defectos.
- **Intento 2:** solo `retrieval_insufficiency`. El resultado fue `rejected`.
  Mejora frente a la ronda 3 (de 4 clases a 1), pero no basta.
- **`[SYNTHESIS SUFFICIENCY]`:** no se emitió, porque la síntesis se rechazó
  antes de evaluarla. `evidence_sufficient` del modelo: `false` en ambos
  intentos.

**Llamadas y tiempos:**

- 2 llamadas de síntesis, 2 de revisión y 1 corrección. Coincide con el
  máximo previsto.
- Tiempo total: 23,17 s. De ellos, el estado tardó 2,30 s, el plan de salida
  1,84 s, la generación SQL 5,05 s y la base de datos 0,08 s.

**Seguimiento:** no ejecutado, porque no hubo una respuesta válida.

**Qué no se puede determinar con el diagnóstico actual.** El registro solo
guarda clases, no frases. No se sabe si la afirmación que queda en el intento
2:

- **(a)** es una frase real del modelo que atribuye la imposibilidad de listar
  todos a los límites, pese a la regla; o
- **(b)** es una frase de contenido que el revisor clasificó por error como
  `retrieval_insufficiency`.

**Observación aparte (no corregida).** El intérprete de estado volvió a
redactar `population` con la descripción del catálogo ("intentos de
procesamiento o sincronización de movimientos de inventario"), y esa frase
aparece en "Criterios aplicados".

**Consecuencia funcional.** Con el diseño actual, que rechaza la respuesta si
la afirmación persiste, una petición de "listar todos" sobre un resultado
truncado puede acabar en error en lugar de una respuesta parcial con avisos.
Antes de la opción A, esa misma petición respondía con el aviso del backend,
aunque el cuerpo podía contradecirlo.

## Ronda 5 (`ronda_5/`): diagnóstico local de las frases

Diagnóstico activado solo para esta ronda con la variable de entorno
`SYNTHESIS_DEBUG_DIR`, puesta únicamente en el comando de la instancia de
prueba y nunca en `.env`. Se desactivó al detener la instancia.

- **Qué guarda:** por intento, el cuerpo candidato y las citas y clases del
  revisor.
- **Qué no guarda:** prompts, evidencia, filas adicionales, credenciales ni
  cabeceras.
- **Ubicación** (fuera del repositorio y del control de versiones; carpeta
  temporal de la sesión, que puede borrarse):
  `C:\Users\User\AppData\Local\Temp\claude\C--Users-User-Desktop-UNIR-2DO-CICLO-Trabajo-de-fin-de-master-Benchmark-LLM-Models-llm-benchmark-prototype\7d69bcc2-631a-4984-8073-5312cafe1868\scratchpad\diagnostico_ronda5\synthesis_debug.jsonl`

**Petición:** "Lista todos los intentos de movimiento de Boreal.", una vez,
en la conversación `c89ed041-29e3-4a26-9c8e-dd0c873f596a`, trace
`e5b523c36960`.

- **Ejecución:** correcta, con `[RESULT SIZE]` 100/null/true.
- **Revisor:** en el intento 1 encontró `retrieval_insufficiency`, `partial`
  y `retrieved_count`; en el intento 2, `retrieval_insufficiency`, `partial`
  y `more_unknown`. El resultado fue `rejected`.
- **Llamadas y tiempo:** 2 de síntesis, 2 de revisión y 1 corrección;
  24,72 s en total.

**Contraste de frases: incumplimiento del generador, sin falsos positivos
del revisor.**

- **Intento 1:** "No puedo listar todos … porque el resultado recuperado está
  truncado y solo muestra los intentos 1 al 100." Afirma los límites de
  recuperación y su efecto, de forma explícita.
- **Intento 2:** "… porque falta el listado completo de registros" y "no
  acredita que sea exhaustiva".
  - Disfraza el límite de recuperación como falta de información.
  - La segunda frase contradice `truncated=true`: se sabe que existen más
    filas.
- **Clasificaciones del revisor:** correctas en ambos intentos.
- **Contenido de negocio:** ninguno de los dos cuerpos lo tiene. El generador
  trata "listar todos" como no respondible y solo explica por qué.

**Consecuencia.** El problema está en el generador, no en el revisor. Se
propone una salida parcial verificada; ver
`docs/revisiones/REDACCION_RECUPERACION/PROPUESTA_SALIDA_PARCIAL.md`.

## Ronda 6 (`ronda_6/`): salida parcial verificada

Código con `REDACCION_RECUPERACION/SALIDA_PARCIAL.diff`. Diagnóstico local
desactivado. Cada petición se ejecutó una vez, en la conversación
`8f1eec10-5103-44a0-a477-96cb2dcd2c28`.

### Petición 1: "Lista todos los intentos de movimiento de Boreal."

Trace `3d7aac9fa07a`. **Aprobada, con la contingencia activada.**

| Comprobación | Resultado |
|---|---|
| `[RESULT SIZE]` | 100/null/true, `metadata_consistent=true` |
| Revisor, intento 1 | `retrieved_count`, `partial`, `more_unknown` → corrección |
| Revisor, intento 2 | `retrieval_insufficiency`, `retrieved_count`, `more_unknown` → `partial_synthesis` |
| `partial_synthesis` explícito | `status=success`, `error.type=partial_synthesis`, `details=[{code: retrieval_assertion_in_body}]` |
| `evidence_sufficient` | `false`; causas `retrieval_limit` y `synthesis_withheld` |
| Fuentes | `postgresql · public.movement_attempts` (`source_steps=["step_1"]`) |
| Cuerpo rechazado | ausente: `answer` contiene solo la apertura fija, el bloque de límites, la frase de causa verificada y los criterios |
| Hechos de recuperación | una sola vez, al principio tras la apertura |
| Continuidad | ámbito `boreal_movement_attempts` preparado, paso con éxito y fuentes verificadas |
| Llamadas | 2 de síntesis, 2 de revisión y 1 corrección |
| Tiempo total | 28,41 s (síntesis 8,16 s) |

### Petición 2: "¿Y cuántos hay en total?"

Trace `ee9cb73ae9c3`. **Aprobada.**

| Comprobación | Resultado |
|---|---|
| Población | `same_selection`; decisión `follow_up` sin cambios sobre `public.movement_attempts` |
| Conteo propio | `SELECT COUNT(*) AS count FROM public.movement_attempts;` → 101 |
| `[RESULT SIZE]` | 1/1/false: filas del resultado, no la población |
| Respuesta | "**101** en total."; no usa las 100 filas del listado |
| `[SYNTHESIS SUFFICIENCY]` | `true`, sin causas |
| Llamadas | 1 de síntesis, 0 de revisión (resultado completo) |
| Tiempo total | 15,98 s |

### Observaciones

- **Aclaración no emitida:** la revisión de alcance del seguimiento propuso
  una aclaración en `message`/`options`, pero clasificó `same_selection` y no
  se emitió. Comportamiento existente, sin cambios.
- **Población redactada desde el catálogo:** sigue abierta la observación de
  `population` redactada con la descripción del catálogo, que aparece en
  "Criterios aplicados" ("Registros de Boreal: sin filtros adicionales") y en
  las explicaciones del SQL.
- **Cuerpo rechazado no visible:** con el diagnóstico desactivado no se conoce
  el texto concreto del cuerpo rechazado en esta ronda, solo sus clases.

## Estado de validación

- **Validados en real:**
  - caso 2 completo;
  - caso 4 completo;
  - del caso 3, solo la ejecución (entidad canónica, SQL, `[RESULT SIZE]`) y la suficiencia.
- **No validada:** la redacción del caso 3.
- **Ronda 6, validado en real:**
  - la salida parcial verificada para el listado truncado;
  - el seguimiento con su propio `COUNT` y continuidad tras una salida parcial.
- **Ronda 6, no validado:** la redacción de un cuerpo válido por el modelo para
  ese listado. En las rondas 3 a 6 el modelo nunca cumplió el contrato en
  este caso.

## Diagnóstico de correcciones de síntesis (posterior a la ronda 2)

`[SYNTHESIS CORRECTION]` registra en cada intento:

- el número de intento;
- el resultado (`retry`, `corrected`, `accepted_with_defects` o `rejected`);
- los defectos como `{code, refs}`.

Las referencias son posiciones, `evidence_id`, `step_id` y nombres de campo.
No incluyen valores de la respuesta ni de las filas, ni credenciales.
Las pruebas están en `verificar_diagnostico_sintesis.py` (6) y comprueban
que el diagnóstico coincide con los defectos detectados. La corrección de
síntesis del caso 3 de la ronda 2 se produjo antes de existir este registro,
así que su motivo sigue sin conocerse.

## Pendiente

- **Redacción del truncado (caso 3):** el modelo confunde de nuevo "truncado"
  con "indeterminado".
- **Comprobación C original:** el conteo de facturas rechazadas. Tampoco se ha
  validado en real el truncado de Monday (A).
