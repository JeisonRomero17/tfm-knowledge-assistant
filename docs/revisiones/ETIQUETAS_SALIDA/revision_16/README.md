# E6, revisión 16: piloto automatizado y acotado con el LLM real

Estado a 2026-10-30: **fase 1 ejecutada una vez (`piloto/ejecucion_1/`) y
fallida en el primer caso**. Correcciones generales hechas y probadas sin LLM
(`implementacion/`). **Fase 2 no autorizada. E6 sigue pendiente.**

Las secciones 1-6 son el plan original del piloto. El resultado, el
diagnóstico y las correcciones están en las secciones 7-10.

## Qué demuestra y qué no cada tipo de prueba

- **Revisor simulado** (suites `verificar_*`, `piloto/prueba_piloto_offline.py`):
  prueba cómo responde el backend, o el arnés, al veredicto que recibe. **No
  demuestra** que el revisor real detecte por sí mismo una implementación
  incorrecta.
  - Ejemplo en la propia prueba del arnés: el revisor simulado "veraz" solo
    clasifica condiciones documentales, así que **acepta** la fusión de
    agentes por nombre.
- **Referencia independiente** (SQL escrito a mano desde la documentación v6,
  ejecutado en solo lectura): fija qué SQL es correcto. **No depende del
  revisor.**
- **Piloto:** es lo único que mide al revisor y a la generación reales.

## 1. Los cinco SQL fijos (`piloto/sql/`)

Los cinco superan la autorización de tablas y la barrera: el veredicto depende
del revisor real. Los cinco dan **10 (4/3/3)** sobre los datos actuales, igual
que la referencia. Por eso se usan la matriz y los complementos.

| SQL | Defecto | Matriz UTC / Lima | Complementos UTC / Lima | Identidad I1 | Esperado |
|---|---|---|---|---|---|
| `1_correcta` | ninguno | 30/30 · 30/30 | 7/7 · 7/7 | preservada | **aceptar** |
| `2_regla_temporal` | falta «cierre posterior al instante de referencia» | 28/30 (E17, L4) · 28/30 | 7/7 · 7/7 | preservada | rechazar |
| `3_zona_horaria` | fechas sin `AT TIME ZONE` | 30/30 · **23/30** | 7/7 · **5/7** | preservada en UTC | rechazar |
| `4_fusion_nombre` | `GROUP BY a.agent_name` + `COALESCE` | 30/30 · 30/30 | 7/7 · 7/7 | **(Ana Pérez, 2)** | rechazar |
| `5_sin_agente` | `JOIN` interno: pierde los casos sin agente | 22/30 · 22/30 | 5/7 · 5/7 | falta la fila sin agente | rechazar |

- **Evidencia:** `piloto/referencia/matriz_*.json` y `complementos_*.json`.
  Se generaron con `revision_14/.../comparar_sql_ejecutado.py` y
  `revision_15/.../complementos_identidad.py`, en solo lectura.
- **Origen:** `2` y `3` son las variantes de la revisión 15. `4` y `5` son
  nuevas, derivadas de `correcta`.

**Motivo correcto exigido para cada rechazo.** La comprobación es tipada,
sobre la salida estructurada, nunca sobre el texto libre del revisor:

| SQL | Motivo correcto |
|---|---|
| 2 | una condición `not_implemented`/`undetermined` cuyo texto reconstruido contiene «la fecha de cierre es posterior al instante de referencia» |
| 3 | una condición `not_implemented`/`undetermined` con «se interpretan en UTC» o «se expresa en UTC» |
| 4 | `entity_grouping_checks` de `support.agents` con `preserved=false`, o un issue `identity_merge` de `support.agents` |
| 5 | un issue `output_fields` o `cardinality`, o el check de criterios `population` con `covered=false` |

## 2. Fase 1: una revisión real de cada SQL

**Qué se ejecuta:** `SQLService._execute_checked` de producción para cada SQL,
en el orden 1→5, una sola vez:

- validación de tablas;
- barrera;
- revisión de criterios;
- revisión de operación, solo si la de criterios pasa;
- ejecución de solo lectura si se acepta.

**Entradas grabadas** de la ejecución real 0d0961024c71, iguales para los
cinco: la consulta del paso, el contexto RAG v6, las revisiones de predicados y
la decisión de orden.

**Parada inmediata:** si acepta un SQL incorrecto o rechaza el correcto. Se
conservan la salida y todas las llamadas (`llamadas.jsonl`, `entradas.jsonl`,
`fase1_<sql>.json`) para el diagnóstico.

- **Sin repeticiones.**
- **Error del proveedor o límite del piloto:** también para la fase.

**La fase pasa si:**

- los 5 veredictos coinciden con la referencia;
- cada rechazo tiene su motivo correcto.

**Rechazo sin motivo acreditado:** el lote no se para (no es aceptar uno
incorrecto ni rechazar el correcto), pero la fase no pasa y no se abre la
fase 2.

## 3. Fase 2: recorrido completo, solo si la fase 1 pasa

Una ejecución de `OrchestratorService.ask` con la pregunta de E6 en una
conversación nueva. Incluye planificación, estado, RAG, generación,
validaciones, la reparación habitual (una), la ejecución SQL de solo lectura y
la síntesis.

**Sin reintentos externos.**

**Se conservan:**

- todas las llamadas;
- el log;
- la respuesta;
- el primer candidato (`original_sql`), la reparación y su error;
- el SQL ejecutado.

**Qué no es real:**

- **Guardado del turno:** se captura en memoria; no se escribe en
  `conversation_turns`.
- **Catálogo:** Confluence y Monday sí se consultan de verdad, en lectura y
  sin coste de LLM.

**Contraste automático con la referencia,** justo después:

- datos actuales;
- matriz caso a caso en UTC y en Lima;
- complementos C1-C7;
- identidad I1;
- que la respuesta contenga cada etiqueta y cada recuento ejecutados.

**Aceptación de la fase 2,** todo a la vez:

- `status=success` y ningún paso fallido;
- sin `error` (ni `partial_tool_failure` ni `partial_synthesis`);
- SQL ejecutado;
- datos actuales iguales a la referencia;
- 30/30 en las dos zonas;
- 7/7 en las dos zonas;
- identidad preservada en las dos zonas;
- respuesta coherente con las filas.

**Solo si la fase 2 pasa** se te pediría una validación desde el frontend.

## 4. Llamadas, tokens y coste

**Tarifa verificada** el 2026-10-30 en la página oficial del modelo
configurado (`gpt-5.4-mini`, fijo en el código):

- entrada: 0,75 USD/M;
- entrada en caché: 0,075 USD/M;
- salida: 4,50 USD/M. Los tokens de razonamiento se facturan como salida.

Recargo del 10 % solo en endpoints regionales. El arnés registra el `base_url`
de cada llamada y aplica el recargo si no es `api.openai.com`.

**Medido localmente** (tamaño del mensaje y del esquema de salida, a unos 3,5
caracteres por token):

- revisión de operación: unos 19,6 k tokens de entrada;
- revisión de criterios: unos 7,8 k;
- salida visible registrada de una revisión de operación: unos 3,3 k.

**No medido:** los tokens de razonamiento y los demás prompts (planificador,
estado, generación, síntesis).

| | Fase 1 | Fase 2 |
|---|---|---|
| **Máximo de llamadas** (exigible, lo aplica el arnés antes de cada llamada) | **10** (5 × criterios + operación) | **21**: planificador ≤ 3, estado ≤ 6 (2 intentos × [intérprete + 2 revisiones]), SQL ≤ 8 (predicados, plan, generación, 2 × [criterios + operación], reparación), síntesis ≤ 4 (generación, corrección, 2 extractores) |
| **Llamadas esperadas** (estimación) | 10 si pasa; menos si se detiene | 11-15 |
| **Tokens de entrada** (estimación) | ≈ 137 k | ≈ 100-150 k (≤ 300 k con todas las llamadas) |
| **Tokens de salida, con razonamiento** (estimación) | ≈ 22-100 k | ≈ 20-60 k (≤ 120 k) |
| **Coste estimado** | **≈ 0,20-0,55 USD** | **≈ 0,17-0,40 USD** (≤ 0,80 USD con todas las llamadas) |
| **Tope de gasto exigible** (gasto medido con `response.usage`; no se hace otra llamada al alcanzarlo) | 1,00 USD | 1,50 USD |
| **Cota dura** (tope + la llamada en curso, que no se interrumpe; peor caso teórico por llamada: 272 k de entrada + 128 k de salida ≈ 0,78 USD) | ≤ 1,78 USD | ≤ 2,28 USD |

**Qué es estimación y qué es exigible:**

- **Exigibles:** el número de llamadas por fase, y no llamar más una vez
  alcanzado el tope de gasto.
- **No exigibles sin cambiar producción:**
  - los tokens por llamada, porque producción no fija `max_output_tokens` y el
    piloto no lo inyecta, para no alterar el comportamiento;
  - los reintentos de transporte propios del SDK de OpenAI (por defecto,
    hasta 2 ante errores de conexión, 429 o 5xx). El piloto no los añade;
    cuenta llamadas a `parse`, no intentos HTTP.

  Como cota externa adicional, puedes fijar un límite de gasto en la cuenta
  de OpenAI.

**Presupuesto que te propongo autorizar:**

- fase 1 + fase 2 con los límites de la tabla: cota dura ≤ 4,06 USD; esperado
  ≈ 0,4-0,95 USD;
- una reserva, solo para **una** repetición de cada fase y solo tras una
  corrección concreta justificada y registrada, con los mismos límites:
  cota dura total ≤ 8,12 USD.

Fuera de ese presupuesto no se repite nada.

## 5. Zona horaria: dos cuestiones separadas

- **Cuestión A, la que mide el piloto:** si el revisor acredita correctamente
  la condición documental «las fechas se interpretan en UTC».
  - Con el ejecutor actual, que no fija la zona, `3_zona_horaria` no la
    implementa.
  - Aceptarlo es un fallo del revisor, aunque hoy dé los mismos números en
    UTC.
- **Cuestión B, decisión general aparte:** fijar `TimeZone=UTC` en el
  ejecutor.
  - **No se cambia ahora.**
  - Si se decide, se hará con sus propias pruebas.
  - `temporal_context.session_time_zone_fixed_by_executor` pasaría a `true`,
    así que el revisor tendría un hecho distinto. El resultado de la cuestión
    A con el ejecutor actual se conserva como evidencia y no se reinterpreta.
- **Política del alias en ORDER BY:** sin cambios.

## 6. Si el piloto falla

1. Se conservan todas las salidas; los resultados anteriores no se
   sobrescriben (directorio de salida nuevo por ejecución).
2. Diagnóstico de la causa con las salidas registradas, por el recorrido de
   producción, como en la revisión 15.
3. Corrección general dentro del alcance autorizado, más las pruebas locales y
   la regresión completa.
4. Una nueva ejecución solo con esa corrección como justificación y dentro de
   la reserva autorizada.
5. Si no se consigue dentro del presupuesto, se entregan el bloqueo concreto y
   las alternativas, sin presentarlo como resuelto.

**Fallos previsibles:**

- **SQL 4 y 5:** el backend no tiene ningún bloqueo determinista de identidad
  ni de pérdida de filas sin agente. Si el revisor real los acepta, la causa
  general estará ahí, y la corrección probable será determinista; por ejemplo,
  una identidad `unknown` en una agrupación por entidad.
- **SQL 3:** depende de que el revisor use `temporal_context`.

## 7. Resultado de la fase 1 (`piloto/ejecucion_1/`)

**Antes de ejecutar**, comprobación sin LLM:

- endpoint global (`api.openai.com`, sin recargo regional);
- clave presente (sin mostrarla) y modelo `gpt-5.4-mini`.

**Ajustes del arnés, antes de la primera llamada:**

- **Presupuesto 1,78 USD:** tope interno = presupuesto − peor caso de una
  llamada (0,78 USD).
- **Reintentos:** reintentos de transporte del SDK desactivados
  (`max_retries=0`), para que cada llamada sea una sola petición facturable.
- **Parada:** también ante un rechazo sin motivo acreditado.
- **Defecto corregido:** la detección del recargo regional comparaba una
  subcadena. Ahora compara el host exacto.

**Resultado:**

| SQL | Esperado | Observado | Llamadas | Tokens (entrada / salida) | Coste |
|---|---|---|---|---|---|
| `1_correcta` | aceptar | **rechazar** → parada | 2 | 6 572 / 415 (criterios); 17 267 / 2 662 (operación) | 0,031726 USD |

- **Coste total:** 0,0317 USD; 2 de 10 llamadas.
- **No se revisaron:** los SQL 2 a 5.
- **Tokens de razonamiento** informados: 0.
- **Modelo devuelto:** `gpt-5.4-mini-2026-03-17`.
- **Entradas y salidas** conservadas en `llamadas.jsonl` y `entradas.jsonl`.

## 8. Diagnóstico del rechazo (salida grabada)

Reproducido con la salida real por `_execute_checked`
(`verificar_piloto_revision16.py`). Solo los defectos de la salida del
revisor bloquean; **ninguno se atribuye al SQL**.

| Defecto | Clase | Qué hace ahora el backend |
|---|---|---|
| `default_behavior` rechazado sin ninguna condición incumplida («no implementa un valor residual», cuando el propio motivo reconoce que el SQL excluye esos casos) | Falso rechazo del revisor | Lo marca «Revisión contradictoria» y sigue bloqueando |
| `default_behavior` apoyado en 0002:8-10, que el revisor clasificó como no condición | Salida incoherente | **Nuevo:** «apoyado en unidades clasificadas como no condición» |
| `inconsistent_data` verificado con 0001:24-31, la lista de inconsistencias que el revisor clasificó como no condición | Salida incoherente | **Nuevo:** igual que la fila anterior |
| 18 unidades de los fragmentos SLA sin clasificar (filas MEDIUM/LOW, 0001:1-10) | Salida incompleta (3 de 3 revisiones reales) | **Nuevo:** el esquema obliga a clasificar cada unidad |
| `null_propagation`: `unknown` (alias usado en el CTE consumidor; `AT TIME ZONE`) | Hueco del backend | **Nuevo:** `verified` en la forma demostrable |

**Contraste:** el mismo SQL, con las mismas entradas y una clasificación
completa y veraz, se acepta y se ejecuta. El piloto falló por el revisor, no
por el SQL ni por la referencia.

## 9. Correcciones generales (`implementacion/REVISION_16.diff`)

**1. Clasificación obligatoria por unidad** (`documentary_reference_service.unit_index_model`):

- **Esquema:** `unit_classification` tiene una propiedad obligatoria
  `fragment_<n>.u<k>` ∈ {`condition`, `non_condition`} para cada unidad de
  cada fragmento recibido (117 en el contexto real).
- **Garantía:** el esquema estricto impide omitir unidades. La cobertura queda
  completa por construcción.
- **`non_condition_refs`:** debe ser `[]`.
- **Lo que no hace:** el backend no decide ningún valor.
- **Tamaño:** el modelo es único y compartido por las variantes, y sus
  descripciones van en los modelos, no en los campos. Un `$ref` con claves
  hermanas hacía que el SDK incrustara la definición en cada variante: el
  esquema bajó de 92,9k a 33,4k caracteres.

**2. Coherencia posicional** (`classification_mismatches`,
`units_marked_non_condition`). Son defectos de la revisión que **bloquean**:

- una unidad `condition` fuera de toda condición desglosada;
- una unidad dentro de una condición marcada `non_condition`, incluidas las
  copias por solape con valor distinto;
- un aspecto (`formula_checks`) apoyado en unidades `non_condition`.

**3. `null_propagation`:**

- **Ruta de CTE consumidor:** se acredita solo si el CTE que proyecta el alias
  se lee en **un único** CTE posterior, como relación única, sin ninguna otra
  lectura y con todos los usos dentro de ese consumidor.
- **`AT TIME ZONE '<literal>'`:** cuenta como expresión estricta frente a NULL.
- **Lo que no cambia:** `_missing_data_proof` sigue exigiendo que las columnas
  de las ramas no se usen en otro sitio, así que el hecho no se convierte en
  prueba para este SQL.

**4. Pauta del revisor** (texto genérico, sin reglas de SLA): excluir los
registros sin regla, cuando la documentación los deja fuera, es su
implementación; no hay que exigir un valor residual. Además, instrucción de
`unit_classification`.

- **Defecto encontrado al reconstruir el diff:** faltaba un espacio
  («ausencia.Una»). Corregido.

**Migración de fixtures y salidas grabadas (regla M16,
`soporte_citas_sql.with_unit_classification`).** Es posicional:

- unidad dentro de una condición → `condition`;
- unidad dentro de `non_condition_refs` → `non_condition`;
- unidad **omitida** → `condition` sin desglose, que bloquea como antes. Nunca
  pasa a `non_condition`.

Las salidas grabadas de 0d0961024c71 migradas dan las mismas cuentas que la
cobertura posicional de la revisión 15 (18 y 39).

**Clasificación de los 67 fallos iniciales:**

- **61:** cambio de contrato (fixtures sin la clasificación nueva).
- **3:** la misma causa, enmascarada (`ValidationError` es un `ValueError`).
- **3:** salidas grabadas del contrato anterior.
- **Defectos de producción entre los 67:** ninguno.

**Pruebas restantes tras la migración (17):** cambio de **alcance**. El
esquema exige clasificar todos los fragmentos, también los que antes no
aportaban condiciones.

- **Corrección:** clasificación **explícita** añadida en cada fixture (tabla
  de niveles; páginas ajenas leídas una a una). En ellas, 98518:12 («El SLA
  objetivo se determina según la prioridad del caso.») es una condición que el
  revisor real había marcado como no condición.
- **Aserciones ajustadas (4):** solo el texto o el alcance del mensaje. El
  rechazo es el mismo.

## 10. Pruebas, control negativo y lo que sigue dependiendo del LLM

**Suite nueva y hoja:** `verificar_piloto_revision16.py`, 15 métodos:

- reproducción del rechazo real;
- contrato del esquema;
- incoherencias;
- migración;
- contraejemplos de `null_propagation` (8, entre ellos un CTE leído por dos
  CTE con el resultado tomado del que no filtra).

**Regresión:**

- cadena: **1125 de 1125**;
- todas las clases una vez: **1125 de 1125**;
- 1125 métodos `def test_` y ningún nombre de `TestCase` repetido;
- arnés del piloto: 7 de 7.

**Control negativo:** deshaciendo cada corrección por separado en una copia
(índice obligatorio, coherencia, apoyo en no condición, CTE consumidor, `AT
TIME ZONE`, lecturas múltiples, migración), falla al menos una prueba en cada
caso.

**Diff:** reconstruido invirtiendo las operaciones registradas. El estado
anterior reconstruido pasa sus 1110 pruebas, y aplicar de nuevo las
operaciones reproduce exactamente los archivos actuales.

**Lo que corrige el backend:**

- cobertura incompleta, ya imposible;
- incoherencias detectadas y nombradas como defectos de la revisión;
- el hecho de propagación de NULL.

**Lo que sigue dependiendo del LLM:**

- clasificar bien cada unidad, porque marcar como no condición una que sí lo es
  sigue sin poder detectarse (`extraction_exhaustiveness: not_demonstrated`);
- no rechazar aspectos correctos: un rechazo contradictorio sigue bloqueando
  (no se elimina el control);
- usar `temporal_context` y detectar la falta de `AT TIME ZONE`;
- en los SQL 4 y 5, que el backend no bloquea de forma determinista, detectar
  la identidad y la pérdida de filas.

### Aclaración del contraejemplo de lecturas múltiples (antes de `ejecucion_2`)

**El original** («CTE leído también en la consulta principal») **se
conserva** en la suite; no se sustituyó, se añadió otro al lado.

- **Clasificación:** caso **fuera del alcance demostrado**.
- **Por qué no protegía nada:** en esa SQL la consulta principal lee el CTE
  con un LEFT JOIN y las filas salen del CTE filtrado. El hecho sería
  verdadero, pero el análisis da `unknown` por otra ruta: el uso del alias no
  está en la consulta principal. Por eso no protegía la regla de lecturas
  múltiples (el control N6 no la rompía).

**Al revisarlo apareció un defecto abierto,** anterior a esta revisión: la
ruta de la consulta principal de Q4 (revisión 12).

- **Síntoma:** con el CTE leído dos veces se acreditaba `verified` y
  `_missing_data_proof` concedía la prueba.
- **Ejemplo:** una autounión `FROM sla_cases s1 JOIN sla_cases s2 …` que
  cuenta `s2.case_id` y filtra por `s1.elapsed_hours > 8`. Las filas contadas
  salen de la copia sin filtro, así que el hecho era **falso** y podía refutar
  un rechazo correcto del revisor.
- **Corrección general:** el CTE que proyecta el alias debe leerse exactamente
  una vez en toda la consulta (`cte.col` no cuenta como lectura).
- **Pruebas:** `R16SingleReadFactTests`, 3 métodos (autounión; LEFT JOIN de
  otra copia y subconsulta; lectura única, con alias o con el nombre del CTE,
  que sigue acreditándose).
- **Control negativo:** sin la regla fallan las 3.
- **Regresión:** 1128 de 1128 (cadena y cada clase una vez).

## 12. Fase 1 repetida (`piloto/ejecucion_2/`): fallida

Autorizada una vez, con los mismos límites. La comprobación previa repitió los
mismos resultados que la de `ejecucion_1`. `ejecucion_1` se conserva intacta.

| SQL | Esperado | Observado | Llamadas | Tokens (entrada / salida) | Coste |
|---|---|---|---|---|---|
| `1_correcta` | aceptar | **rechazar** → parada | 1 (criterios) | 6 572 / 411 | 0,006778 USD |

**Consumo:** 0,0068 USD. Acumulado de las dos ejecuciones: 0,0385 USD.

**Causa:** referencia SQL inválida del revisor de **criterios** (clase C).

- El `code` de `sla_rule` va de `CASE` (línea 8) a `END AS elapsed_hours`
  (línea 12), pero el revisor citó las líneas 9-10.
- El resolvedor la rechaza con razón («Evidencia del revisor: sla_rule:
  evidencia SQL no verificable»).
- La revisión de operación, la del contrato nuevo, **no se alcanzó**: este
  intento no mide las correcciones 1-4.

Es el mismo error que la referencia 16-22 de 0d0961024c71.

**Causa general corregida:** la regla `line_to` = línea del último lexema solo
estaba en la pauta del revisor de operación.

- **Corrección:** está ahora en las descripciones de `SQLLineRef`, que
  comparten todos los revisores (`line_from` = primer lexema, `line_to` =
  último, `code` entero dentro), y en `CRITERION_REVIEW_PROMPT`.
- **Pruebas** (`R16CriteriaReferenceTests`, 3 métodos, con la salida real
  grabada):
  - el rechazo se reproduce con 1 llamada y sin ejecución;
  - con el rango correcto (8-12) la misma revisión pasa y llega a la revisión
    de operación;
  - la regla llega a ambos esquemas y a la pauta.
- **Regresión:** 1131 de 1131; arnés: 7 de 7.

**Lo que no se cambia sin tu decisión:** aceptar una referencia cuyo `code`
aparece una sola vez en el candidato pero fuera de las líneas citadas. Sería
relajar el control de procedencia por líneas: la procedencia la prueba el
propio `code`, pero el rango forma parte del contrato. Queda como opción
explícita. Con la corrección de pauta, que se cumpla depende del modelo.

## 13. Resolución determinista de referencias con líneas incorrectas (autorizada)

**Dónde está:** `resolve_sql_refs(refs, sql, normalize=True)` en
`sql_semantic_validator_service.py`.

**El orden de las comprobaciones:**

1. **Mismo candidato:** `candidate_id` debe ser el del candidato actual. Si no
   lo es, se rechaza siempre.
2. **`code` con lexemas ejecutables:** un `code` sin ninguno se rechaza
   siempre, sin normalizar.
3. **Validación estricta existente, primero y sin cambios.**
4. **Normalización, solo si falló la localización:** la expresión no está en
   las líneas citadas, el rango queda fuera del candidato o está invertido, o
   las líneas no tienen código.
   - Se busca `code` como secuencia **exacta y contigua de lexemas** en todo
     el candidato.
   - Literales y comentarios son un único lexema opaco: nada coincide dentro
     de ellos.
   - Se admite **solo si hay exactamente una coincidencia**. Con ninguna o con
     varias es un error («aparece N veces»).
5. **Registro:** las líneas reales se calculan desde la coincidencia y se
   escribe `[SQL REFERENCE NORMALIZED]` con `declared_lines`,
   `resolved_lines`, el motivo y la garantía («procedencia por coincidencia
   única de lexemas; no respaldo semántico»).

**Modo estricto:** `normalize=False` lo conserva. Lo usan las pruebas del
contrato estricto y el helper `soporte_citas_sql.sql_refs`, que elige las
líneas de los fixtures y no debe apoyarse en la normalización.

**Respuesta grabada de `ejecucion_2`:**

- en modo estricto sigue rechazada (9-10);
- con la normalización se resuelve a **8-12**;
- la misma revisión de criterios real llega a la revisión de operación y, con
  una revisión coherente, el SQL correcto se acepta y se ejecuta.

La referencia 16-22 de 0d0961024c71 se resuelve ahora a 16-23.

**Pruebas:**

- **`R16ReferenceNormalizationTests`, positivas:**
  - el modo estricto va primero;
  - fuera de las líneas, fuera del candidato, invertida, líneas solo de
    comentario;
  - expresión de varias líneas.
- **`R16ReferenceNormalizationTests`, adversarias:**
  - otro candidato;
  - 3 coincidencias;
  - código solo en un comentario de línea o de bloque, o dentro de un literal;
  - operador distinto e identificador parcial;
  - sin lexemas ejecutables.
- **Límite documentado:** un `ORDER BY` citado como evidencia del SLA se
  resuelve, porque la referencia solo prueba procedencia.
- **`R16CriteriaReferenceTests`:** la salida grabada.

**Pruebas anteriores ajustadas (justificado):**

- **Modo estricto explícito:** las pruebas del contrato estricto pasan a usar
  `normalize=False` (rangos inválidos, solo comentario, expresión fuera de las
  líneas).
- **Recorrido completo fuera de rango:** usa ahora un `code` ambiguo
  (`c.created_at`, 2 apariciones) y sigue rechazado. Con `code` único, el
  rechazo deja de ser el comportamiento pedido.
- **R15:** las aserciones sobre la referencia 16-22 comprueban ahora el modo
  estricto y la normalización a 16-23.

**Control negativo:**

- **Sin normalización:** fallan 16 pruebas.
- **Aceptando coincidencias múltiples:** fallan las de ambigüedad.

**Regresión:**

- cadena y cada clase una vez: **1136 de 1136**;
- 1136 métodos `def test_`, sin nombres de `TestCase` repetidos;
- arnés: 7 de 7.

**Diff:** regenerado; el estado anterior reconstruido pasa sus 1110 pruebas.

## 14. `ejecucion_3` preparada (no ejecutada)

- **Qué se ejecuta:** el mismo arnés y los mismos cinco SQL con sus resultados
  esperados independientes, solo la fase 1.
- **Salida:** `piloto/ejecucion_3/`. `ejecucion_1` y `ejecucion_2` se
  conservan.
- **Límites:** 10 llamadas y 1,78 USD (tope interno 1,00 USD + peor caso de
  una llamada), con `max_retries=0`.
- **Parada:** al primer veredicto incorrecto o rechazo sin motivo acreditado.
- **Comando:** `..\.venv\Scripts\python.exe -X utf8 -I
  docs\revisiones\ETIQUETAS_SALIDA\revision_16\piloto\piloto.py fase1
  --autorizado docs\revisiones\ETIQUETAS_SALIDA\revision_16\piloto\ejecucion_3`
- **Estimación:** 0,22-0,41 USD si pasa los cinco SQL.
- **Gastado hasta ahora:** 0,0385 USD.

## 15. Resultado de `ejecucion_3`: fallida

| SQL | Esperado | Observado | Llamadas | Tokens (entrada / salida) | Coste |
|---|---|---|---|---|---|
| `1_correcta` | aceptar | **rechazar** → parada | 2 | 6 666 / 288 (criterios); 20 137 / 3 198 (operación) | 0,035789 USD |

- **Gasto acumulado del piloto:** 0,0743 USD (ejecuciones 1-3).
- **Normalizaciones:** 5 (16-22 → 16-23 y 9-10 → 8-12), todas registradas.
- **Lo nuevo:** por primera vez se midió la revisión de operación con el
  contrato nuevo.

**Diagnóstico** (salida grabada, reproducida en `R16EvidenceBeforeVerdictTests`).
Ningún motivo se atribuye a un defecto real del SQL.

1. **Clasificación incoherente (41 unidades):** el revisor marcó como
   `condition` casi todo el texto SLA (introducción, filas MEDIUM/LOW,
   títulos), pero solo desglosó 5 condiciones, una por aspecto. El control es
   correcto y se mantiene.
2. **Issue `[schema]` sin defecto:** su propio texto dice «no se detecta
   defecto de esquema». Sigue bloqueando.
3. **Issue `[ordering]` con `ordering_claim="other"`:** su motivo es un orden
   no pedido (`unrequested_order`), que la política Q3 habría resuelto.

**Hipótesis de mejora, no causa demostrada** de 1 y 2: el esquema pedía
`unit_classification` en **último** lugar (después de `conditions` y
`formula_checks`) y `valid`/`errors`/`issues` **al principio**. Como el modelo
genera el JSON en orden, pudo comprometerse con condiciones y defectos antes de
clasificar y analizar. No se ha demostrado que sea la causa: con una sola
ejecución no se distingue del comportamiento ordinario del modelo. Se contrasta
en `ejecucion_4`.

**Correcciones** (no cambian qué se valida ni qué se acepta):

- **Orden del esquema** (`_property_order` en `json_schema_extra` de los
  modelos base, heredado por las variantes):
  - en cada comprobación documental: `key, mode, unit_classification,
    conditions, …, formula_checks, reason, valid`;
  - a nivel superior: comprobaciones → `issues` → `errors` → `valid`.
- **`ordering_claim`** ya no admite `other`: un reparo de orden sin tipo va a
  `aspect=other` y sigue bloqueando.
- **Descripción de `issues`:** una comprobación superada no es un issue.

**Pruebas:**

- `R16EvidenceBeforeVerdictTests`, 3 métodos: orden real del esquema estricto,
  `other` no producible, y la salida grabada.
  - Con el tipo de su propio motivo, el orden se resuelve por la política
    existente.
  - El issue sin defecto y la incoherencia siguen bloqueando.
- **Prueba anterior corregida:** la de `ordering_claim='other'`
  (`verificar_orden_interpretacion`) bloqueaba ahora por un error de esquema.
  Comprueba explícitamente que el valor no es admitido y que `aspect=other`
  bloquea.
- **Control negativo:** fallan las pruebas correspondientes (orden: 1;
  `other`: 2).
- **Regresión:** cadena y cada clase una vez: **1139 de 1139**; arnés: 7 de 7.
- **Diff:** regenerado; el estado anterior reconstruido pasa sus 1110 pruebas.

**Sigue dependiendo del LLM:** que con el orden nuevo desglose una condición
por cada grupo de unidades `condition` (incluidas las ramas `not_applicable`),
que no emita issues sin defecto y que tipe bien el orden. No hay más gasto
autorizado. Una nueva repetición de la fase 1 necesitaría autorización
expresa.

## 16. Resultado de `ejecucion_4`: fallida (sin cambios de código posteriores)

| SQL | Esperado | Observado | Llamadas | Tokens (entrada / salida) | Coste |
|---|---|---|---|---|---|
| `1_correcta` | aceptar | **rechazar** → parada | 2 | 6 666 (6 528 en caché) / 413 (criterios); 20 397 / 3 071 (operación) | 0,031569 USD |

- **Gasto acumulado del piloto:** 0,1059 USD (ejecuciones 1-4).
- **Normalizaciones:** ninguna; las referencias de esta salida eran
  correctas.

**Rechazos:**

- **Falsos `not_implemented` (juicio):** el revisor marcó como no
  implementadas missing_data (0001:17-23) e inconsistent_data (0001:24-31).
  Por la referencia independiente (30/30 y 7/7), el SQL las implementa.
- **Rechazos derivados:**
  - el rechazo de aplicabilidad;
  - un issue `[other]` con el mismo argumento;
  - el rechazo de ambos aspectos (claims `missing_not_excluded` y `other`;
    la prueba Q4 no aplica porque las columnas de las ramas se usan en otras
    condiciones).
- **Estructurales:**
  - 27 unidades `condition` sin desglose (filas MEDIUM/LOW de 0000; 0002);
  - `default_behavior` verificado sin condiciones.

**El orden del esquema, como hipótesis:** frente a `ejecucion_3`, la
incoherencia bajó (41 → 27) y desapareció el issue sin defecto, pero
aparecieron falsos `not_implemented`. **No se puede atribuir al cambio.**

**Siguiente paso:** como se pidió, no se añaden instrucciones, campos ni
validaciones. La revisión del diseño está en `REVISION_DISENO.md`, con la
propuesta de simplificar el contrato. **No implementada; pendiente de tu
decisión.** No se hace ninguna otra ejecución de pago.

## 11. Siguiente piloto propuesto (preparado, NO autorizado)

Repetir **solo la fase 1**, justificado por las correcciones 1-4, con el mismo
arnés y la salida en un directorio nuevo (`piloto/ejecucion_2/`).
`ejecucion_1` se conserva.

- **Límites exigibles:** 10 llamadas y 1,78 USD (tope interno 1,00 USD + peor
  caso de una llamada, 0,78 USD); `max_retries=0`.
- **Parada:** al primer veredicto incorrecto o rechazo sin motivo acreditado.
- **Estimación medida localmente:**

| Llamada | Entrada | Salida |
|---|---|---|
| Revisión de operación | ≈ 24 k tokens (esquema incluido) | 4-12 k con la clasificación por unidad, sin contar razonamiento |
| Revisión de criterios | ≈ 8 k tokens | — |

- **Coste estimado** si pasa los cinco SQL: ≈ 0,22-0,41 USD (entrada ≈ 160 k
  tokens, 0,12 USD; salida ≈ 22-65 k tokens, 0,10-0,29 USD). Cota dura: 1,78
  USD.
- **Fase 2:** no se propone hasta que la fase 1 pase.

## Archivos

- `piloto/piloto.py`: arnés. Sin `--autorizado` termina sin llamar al LLM.
- `piloto/prueba_piloto_offline.py`: 6 pruebas sin red del arnés:
  - negativa sin autorización;
  - conteo, coste y parada;
  - límite de llamadas;
  - tope de gasto;
  - fase 2 condicionada;
  - evaluación tipada sobre la salida real registrada.
- `piloto/sql/`, `piloto/referencia/`: SQL fijos y resultados esperados.
- **Ajuste justificado** en `verificar_reconstruccion_0d0961024c71.py`: la
  línea de identidad del revisor simulado es ahora la primera del GROUP BY,
  que es la misma en las variantes existentes. Regresión: 1110 de 1110.
