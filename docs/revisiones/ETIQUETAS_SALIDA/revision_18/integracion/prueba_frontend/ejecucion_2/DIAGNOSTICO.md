# Prueba desde el frontend con referencia_r5 (ejecución 2): diagnóstico offline, sin llamadas

Fecha: 2026-11-05. Prueba manual del usuario contra el servidor del 8001 con `referencia_r5`. Se conserva tal cual.
No se cambió código y no se repitió nada.

## Evidencia conservada

| Fichero | Contenido |
|---|---|
| `servidor_8001_original_utf16.log` | El log escrito por `Tee-Object`, en UTF-16 y con mojibake cp850 (se usó el comando anterior a la actualización de `INSTRUCCIONES.md`) |
| `servidor_8001_utf8.log` | El mismo log recodificado sin pérdida (357/357 líneas): traces `38388ba8b05c` (E6), `8bfae36394a3` (listado) y `9ee3c1ceef5f` (seguimiento) |
| `respuesta_e6.json`, `respuesta_c5a.json`, `respuesta_c5b_fallida.json` | Las tres respuestas HTTP que pegó el usuario |
| `turnos_persistidos.json` | Turnos de la conversación fallida y de H3 aprobada (solo lectura) |
| `reconstruir_offline.py`, `reconstruccion.json` | Reconstrucción por el flujo real |

## Resultado de la prueba

| # | Pregunta | Resultado |
|---|---|---|
| 1 | E6 (conversación `82388da1…`) | **Correcto**: Luis Mendoza 4, Diego Salazar 3, José Castro 3; sin asignar 0. Tardó **178 s** |
| 2 | Listado de Atlas (conversación `4bdfd330…`) | **Correcto**: INV-1001, 1002, 1004 (PENDING), 1006 y 1007; 26 s |
| 3 | «¿Y cuántas son en total?» (misma conversación) | **Fallido**: `analysis_preparation_failed`, «Falta un fragmento literal de la solicitud SQL»; 7,7 s |

### Observaciones sobre E6 (no son el fallo)

- **El diagnóstico nuevo de r5 se ejercitó en real por primera vez y funcionó:**
  - el intérprete repitió la variante de la ejecución 1, con un ámbito no ejecutado
    (`cobalto_agent_output`, `support.agents`) que contenía `agent_display` de `kind=output`;
  - la única corrección recibió el diagnóstico tipado;
  - movió la salida al ámbito ejecutado («Se corrige la estructura para que la salida pertenezca al ámbito ejecutado
    de casos»);
  - la revisión del estado la aceptó.
- **Latencia (178 s):** la causa principal es la limitación conocida de la revisión documental.
  - La primera comprobación fue «no concluyente» (`review_errors: 7`, `sql_errors: 0`) y forzó la única
    reparación.
  - Las dos revisiones de operación tardaron 61 s y 48 s, y la generación, 18 s.
  - No se corrige aquí.

## El fallo del seguimiento

**Secuencia (log, trace `9ee3c1ceef5f`):**
1. **Historial:** cargado; el turno del listado tiene `status != REJECTED` y `context_reliable: true`.
2. **`ScopeReview`:** `intent = same_selection`, `basis = explicit_reference`, cita «¿Y cuántas son en total?».
3. **Planificador:** `status = ready` y un único paso `sql_query` en `atlas`, con **`user_fragment = null`**.
   Además:
   - `resolved_question = "Contar en total las facturas de Atlas que no estén rechazadas."`;
   - `query = "Contar el total de facturas de Atlas que no estén rechazadas."`.
4. **Orquestador:** sin aclaración pendiente, ignora `resolved_question` («la petición literal es la autoridad»).
   Es correcto: la paráfrasis no se usa.
5. **`_prepare_sql_steps`:** `normalize_user_fragment(None, pregunta)` → `find_literal` devuelve `None` → «Falta un
   fragmento literal de la solicitud SQL».
   - El paso queda `analysis_preparation_failed` antes de llamar al intérprete y antes del SQL.
   - Coste del turno: el planificador y la revisión de ámbito.

### Comparación con H3 aprobado (`validacion_http/salida_h2h3/`, la misma pregunta)

| | H3 aprobado | Prueba fallida |
|---|---|---|
| `ScopeReview` | `same_selection` | `same_selection` (`explicit_reference`) |
| Petición al planificador | system (29.221 caracteres) + user con el historial del listado (`status != REJECTED`, `context_reliable: true`) | la misma estructura (la del servidor no se registró; el código y el prompt son los mismos de r5) |
| `steps[0].user_fragment` | **«¿Y cuántas son en total?»** (la pregunta literal completa) | **`null`** |
| `resolved_question` | «¿Y cuántas facturas de Atlas que no estén rechazadas hay en total?» | «Contar en total las facturas de Atlas que no estén rechazadas.» |
| Preparación (reconstruida) | el fragmento se valida y se llega al intérprete | se bloquea antes del intérprete |

- **Frecuencia:** en todas las salidas del planificador registradas en `docs/revisiones` (39 pasos `sql_query`),
  **ningún** paso traía `user_fragment` vacío. Es la primera vez: una variación del modelo (mini), no un patrón.
- **Etiqueta confusa del log:** el log del paso que sí se valida dice `source=resolved_question` aunque usa la
  pregunta literal. Es el nombre interno de la fuente en `_prepare_sql_steps` y no afecta al flujo, pero confunde al
  diagnosticar.

### Causa: el esquema permite omitir un campo que la preparación exige, y nadie lo comunica ni lo corrige

- **Esquema (`models/planner_models.py`):**
  - `user_fragment: str | None = None`, no requerido, con `default: null`;
  - su descripción dice «Para sql_query, fragmento literal…» y «Para otras herramientas, utilizar null»;
  - el esquema estricto **no puede exigirlo por herramienta**: es el mismo modelo de paso para `rag_search`,
    `monday_search` y `sql_query`;
  - `QueryPlan.model_validate` acepta el plan fallido.
- **Prompt del planificador:** «Para cada sql_query: Incluye user_fragment con el fragmento literal…».
  - Lo pide, pero el contrato del modelo no lo garantiza.
  - En un seguimiento, el modelo pudo entender que `resolved_question` sustituía al fragmento.
- **Sin corrección:**
  - `plan_with_metadata` solo corrige por la revisión de respuestas libres de aclaración;
  - `_normalize_plan_identity` valida identificadores y dependencias, no fragmentos;
  - el único relleno existente es para el caso **con aclaración pendiente**: con un plan de un único paso SQL sin
    fragmento, se usa la pregunta resuelta;
  - sin aclaración, el defecto llega a `_prepare_sql_steps` como un fallo terminal.
- **Comunicación:**
  - el mensaje («Falta un fragmento literal de la solicitud SQL.») no distingue un fragmento **omitido** de uno **no
    literal**;
  - no se le devuelve a nadie que pueda corregirlo: el planificador ya terminó.

## Recomendación (pendiente de tu autorización)

**Una corrección estructural del planificador para fragmentos SQL ausentes o no literales.** Es genérica y acotada, y
sigue el mecanismo de «una única corrección».

1. **Dónde:** en `PlannerService.plan_with_metadata`, tras obtener un plan `ready` y **solo sin aclaración pendiente**
   (esa ruta ya tiene su propio tratamiento, que no cambia).
2. **Cuándo:** algún paso `sql_query` tiene un `user_fragment` vacío o que no es literal de `current_question` según
   `normalize_user_fragment` (`USER_TEXT`), exactamente la validación de `_prepare_sql_steps`. Si todos los fragmentos
   son válidos, no hay ninguna llamada extra.
3. **Qué recibe el modelo:** **una** corrección (`developer`) con el plan anterior, que nombra cada paso afectado
   (`step_id`, herramienta y dominio) y si el fragmento falta o no es literal. Exige:
   - el plan completo de nuevo;
   - `user_fragment` = el tramo continuo y literal de `current_question` que contiene **exclusivamente** esa subconsulta;
   - en un seguimiento cuya pregunta actual solo alude a la selección vigente, la pregunta actual tal cual;
   - prohibido copiar `resolved_question`, `query` o el historial.
4. **Después:**
   - el plan corregido pasa por las mismas validaciones (`_normalize_plan_identity` y `_prepare_sql_steps` con
     `find_literal`);
   - si el fragmento sigue faltando o no es literal, el paso falla como ahora, sin segunda corrección;
   - el mensaje de fallo distingue «el planificador no devolvió el fragmento» de «el fragmento no es literal».
5. **Coste:** solo cuando hay defecto, una llamada de mini (≈ 0,003 USD y 2-3 s).

**Por qué no se usa, por defecto, la pregunta original completa:**
- Rellenarlo en el backend sería determinista y gratuito, como el precedente de la ruta de aclaración, y en este
  seguimiento habría dado el mismo fragmento que H3.
- Pero la condición «plan de un único paso SQL» **no prueba** que la pregunta entera sea esa subconsulta.
  - Ejemplo: en «¿Y cuántas son en total? ¿Y qué dice la política de facturación?», el planificador podría omitir
    por error el paso documental.
  - Asignar el texto completo metería esa petición en el fragmento SQL, y la validación literal no lo detecta,
    porque el texto es literal.
- Con la corrección, quien parte la pregunta sigue siendo el modelo, con la misma regla de exclusividad, y el backend
  solo valida.
- **Si aun así prefieres el relleno determinista,** las condiciones mínimas son:
  - sin aclaración pendiente;
  - `status = ready`;
  - **exactamente un paso en todo el plan**, de herramienta `sql_query`;
  - `user_fragment` vacío (nunca sustituir uno no vacío, que debe seguir validándose);
  - un registro explícito de la asignación.
  - Y el riesgo descrito queda aceptado.

**Pruebas previstas** (sin red; ejecución grabada y casos con varios pasos):
1. **Plan fallido grabado:**
   - con una corrección que devuelve «¿Y cuántas son en total?», llega al intérprete;
   - con una corrección que sigue en `null`, falla como ahora, con 1 llamada extra como máximo.
2. **Paráfrasis:** una corrección que copia `resolved_question` o `query` se rechaza por no ser literal.
3. **Varios pasos:**
   - SQL + `rag_search` con el fragmento SQL ausente: la corrección nombra solo el paso SQL, y el paso documental
     conserva `user_fragment = null`;
   - dos pasos SQL, uno sin fragmento y otro válido: solo se nombra el defectuoso;
   - con la corrección, cada fragmento debe ser literal;
   - el backend nunca asigna por sí mismo el texto completo en un plan de varios pasos.
4. **Sin efecto en el resto:**
   - un plan con fragmentos válidos no hace ninguna llamada extra (los 39 pasos registrados lo cumplirían);
   - la ruta de aclaración pendiente no cambia.
5. **Mutantes uno a uno y la regresión completa.**

**Después:** una única validación por `POST /api/query` del seguimiento (C5a y C5b), con el registrador y el
presupuesto que autorices. No hace falta otra prueba manual.

## Hallazgo aparte: logs fuera de los commits

- `.gitignore` excluye `*.log`.
- Los logs del servidor citados como evidencia no están en `6aff630` ni en `ef3c529`:
  - `validacion_http/salida/servidor.log` y `salida_h2h3/servidor.log`;
  - los dos de `prueba_frontend/ejecucion_1_fallida/`;
  - `arranque_verificacion_8001.log`;
  - los de esta ejecución.
- Siguen en el disco.
- **Propuesta:** añadirlos de forma explícita (`git add -f`) en el próximo commit, tras escanear secretos. Las
  respuestas, los JSON y los `log.txt` por turno sí están en los commits.
