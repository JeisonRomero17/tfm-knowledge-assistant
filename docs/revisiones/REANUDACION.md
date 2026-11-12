# Resumen de reanudación del cierre del backend

Estado a 2026-10-31. El estado completo de cada hallazgo está en
`CIERRE_BACKEND.md`.

## Dónde estamos

- **Regresión:** 1160 pruebas correctas, con servicios simulados.
  - Hoja de la cadena: `verificar_piloto_revision16.py`.
  - Ejecución: `..\.venv\Scripts\python.exe -I docs\revisiones\E5_R1\herramientas\run_offline.py . verificar_piloto_revision16.py`
  - Controles negativos de la revisión 17:
    `ETIQUETAS_SALIDA/revision_17/herramientas/mutantes17.py`.
  - Base para el diff de los cambios siguientes:
    `ETIQUETAS_SALIDA/revision_17/estado/` (instantánea con SHA-256).
- **E1** (disponibilidad por fuente), revisiones 1 y 2: aceptado como
  probado mediante integración con fallos inyectados en el transporte HTTP.
  **No acredita una caída real del proveedor.**
- **E2** (`conversation_turns`): instalador idempotente
  `scripts/create_conversation_turns_table.py`, probado en una base
  PostgreSQL desechable. **No se ha ejecutado sobre la base activa.** La
  comprobación de solo lectura confirma que la tabla activa es compatible y
  tiene el índice necesario con otro nombre.
- **E6** (etiquetas de salida y barrera `CASE`): **parcialmente resuelto**.
  Solo se exime el residuo identidad (`CASE WHEN col IS NULL THEN <literal>
  ELSE col END`) sin reutilización. El contenido de las ramas explícitas no lo
  acredita la barrera (pendiente). Revisión 3: la reparación conserva las
  etiquetas de texto aceptadas, y `COALESCE(<CASE>, valor)` se rechaza como
  residuo. **Revisión 4 (I3):** la etiqueta de clave nula con columna
  relacionada (`ELSE a.col` con `LEFT JOIN … a ON a.x = t.clave` exacto)
  pasa la barrera y la reparación, y la pauta de generación describe esa
  forma. Probada localmente, también con datos en los cuatro casos
  (`SEMANTICA.md`): clave nula no equivale a ausencia de fila relacionada;
  en `support.cases` lo impide una FK validada (metadatos reales).
  **Validación real fallida** (`revision_5/`): la etiqueta se rechazó por
  `ORDER BY agent_name` (reutilización del alias, limitación deliberada) y la
  reparación no lo corrigió porque el mensaje era genérico. Corregida la
  representación: motivo por CASE, `[SQL REPAIR FAILED]` y pauta de orden.
  **Segunda validación real fallida** (`revision_6/`): una cita no literal
  del revisor (`END > INTERVAL` frente a `END ) > INTERVAL`) se lanzaba antes
  de la barrera, que nunca se ejecutó. Corregido el orden: barrera antes de
  la revisión de criterios, mismo presupuesto y diagnósticos separados.
  **Revisión 7 (opción A):** citas SQL de los revisores por referencia a
  líneas del candidato exacto; el backend reconstruye los fragmentos y
  rechaza referencias de otro candidato, obsoletas, fuera de rango o a
  líneas sin código. **Revisión 8:** cada referencia lleva `code`, la
  expresión ejecutable cotejada con los lexemas del candidato completo; se
  restituye el rechazo de código que solo aparece en un literal o comentario.
  Reintroduce la copia de una expresión corta. **Validación real de la
  revisión 8: fallida antes de generar SQL** (revisión previa de
  predicados: `universal` con dependencias). **Revisión 9:** contrato por
  modo en la revisión previa, descripciones de campo conservadas y
  diagnóstico interno. Sin validación real. Pendientes: I4 (`COALESCE` fuera de la presentación), ramas
  explícitas y validación real.
- **E7** (`proposed_concept`): código muerto eliminado; flujo de
  confirmación intacto.
- **R2** (citas literales): `literal_quote_service` con políticas
  `USER_TEXT`, `DOCUMENT` y `MODEL_TEXT`; los SQL siguen con lexemas exactos.
- **D13** (identificación frente a restricciones): **corregido parcialmente**.
  Las condiciones dentro de population se acreditan con el texto del usuario
  (y no afirman valores negados); la explicación separa la identificación;
  la regla de palabras es solo una protección léxica. Pendiente: condición
  omitida sin key (depende del LLM), vía SQL completa y validación real.
  **Probado con el intérprete simulado.** Validación manual en real: la
  selección SQL se comprobó en las preguntas 1 y 2; la respuesta completa de
  la pregunta 2 falló por síntesis (D20) y el seguimiento está pendiente.
  Su repetición falló en la compilación (exclusión mezclada en population):
  corregido en la revisión 3 (la exclusión se separa al preparar el estado;
  la reparación solo usa keys del contrato). **Segunda repetición real tras
  la revisión 3:** la exclusión se separó y el SQL se ejecutó correctamente
  (selección recuperada en esa ejecución); la respuesta volvió a fallar por
  D20. **Secuencia validada en real (2026-10-29):** listado con exclusión
  (`success`) y, en la misma conversación, seguimiento `follow_up` que
  conserva `status_exclusion`, no hereda el límite y devuelve
  `COUNT(*)` = 18, sin correcciones
  (`POBLACION_CATALOGO/validacion_manual/secuencia_2026-10-29.log`). Siguen
  abiertas: condición omitida sin key (LLM), vía SQL completa, valores
  categóricos y detección léxica de exclusiones.
- **D20** (identificadores en la síntesis): la corrección enumera
  `answer_values`; identificadores completos con guion tipográfico y con
  cifras al principio. **Falló en real** en la segunda repetición: intento 1
  con cinco identificadores sin declarar; intento 2 solo con
  `answer_values[0]:number` sin declarar. La corrección no recibe el cuerpo
  anterior ni sus `value_claims`, y las posiciones del intento 2 se refieren
  a su propio cuerpo: dos hipótesis (número omitido o número nuevo) dan la
  misma firma. Diagnóstico optativo `SYNTHESIS_CLAIMS_DEBUG_DIR` preparado y
  probado (`SINTESIS_IDENTIFICADORES/diagnostico_declaraciones/`).
  **Ejecución diagnóstica real (2026-10-29):** causa observada de esa
  ejecución: estados declarados como `evidence_value` con su campo exacto
  (cero valores) y rechazados aunque todos los valores estaban respaldados.
  Corregido y probado localmente (`declaraciones_palabras/`). **Validado en
  real en una ejecución** (2026-10-29): `success` sin corrección. Sin
  corrección no se escribió el diagnóstico, así que no se sabe si la regla
  de palabras actuó. La causa del número sin declarar de la segunda
  repetición sigue sin observarse.
- **Validado en real en etapas anteriores:**
  - D19 (listado de Monday), en una ejecución;
  - D20 (listado SQL con identificadores), en una ejecución;
  - D13: selección (preguntas 1 y 2) y seguimiento (pregunta 3);
  - D16 (comprobación C de E5/R1): `COUNT(*)` = 12, igual que la referencia
    independiente en solo lectura;
  - E4 (filtro no soportado);
  - el flujo de confirmación de Monday;
  - R1 y D1 a D6.
  - Ninguna de estas validaciones es una garantía general cuando el
    resultado depende del modelo.

## Próximos pasos propuestos (cada uno requiere autorización)

0. **E6 I3: hecho** (revisión 4, `ETIQUETAS_SALIDA/revision_4/`), probado
   localmente. **Validación real preparada** (`revision_4/VALIDACION_MANUAL.md`):
   una pregunta, con el SQL exacto que debe aparecer y una herramienta
   local (`herramientas/comprobar_ruta_i3.py`) que confirma si se ejercitó
   la ruta. Hoy no hay casos sin agente en la base activa: la etiqueta no
   aparecerá en el resultado. **Primera ejecución real (2026-10-29):
   fallida** (`revision_5/README.md`); corregida la representación
   localmente. **Segunda ejecución: fallida** (`revision_6/README.md`);
   corregido el orden de la validación. **Opción A implementada**
   (`revision_7/`) y anclada en código (`revision_8/`). **Validación real de
   la revisión 8: fallida** en la revisión previa de predicados
   (`revision_9/`, corregida localmente). Una nueva validación usaría
   `revision_8/VALIDACION_MANUAL.md` y requiere autorización. Siguen
   pendientes la copia de `code` y la elección coherente pero incorrecta de
   modo (`revision_9/README.md`, límites). **Validación real tras la
   revisión 9 (trace `16d17b837188`): fallida** en la revisión de operación
   (falsos positivos del revisor sobre un SQL correcto para la operación).
   Análisis en `revision_10/README.md`; **P1–P3 implementados en
   `revision_11/`** (hechos deterministas para la revisión de operación, sin
   anular al revisor), con dos ajustes de la preservación de filas sin
   relación: `revision_11/ajuste_preservacion/` (en el JOIN y en el resultado)
   y `revision_11/ajuste_union_posterior/` (una unión interna posterior solo
   da `false` si su `ON` es una comparación simple sobre el alias; si no,
   `null`). Probado con revisores simulados: no demuestra que el
   LLM real cambie su juicio. Una nueva validación real requiere
   autorización. E6 no está validado en real.
   **Validación real tras la revisión 11 (trace `0c09a753accd`): fallida.**
   Diagnóstico y propuesta (Q1–Q5) en `revision_12/README.md`; sin cambios de
   producción. **Q1, Q2 y Q4 implementados** (`revision_12/implementacion/`):
   issues tipados, prueba de identidad y propagación de NULL; probado con
   revisores simulados. Q3 solo como contrato; Q5 no. Con la salida registrada
   de `0c09a753accd` siguen bloqueando 4 causas: no resuelve todo el recorrido.
   Contrato Q3 ajustado y opciones para `inconsistent_data` en
   `revision_12/q3_e_inconsistencia/` (solo diseño). Pendiente de decisión:
   Q3 opción A (estricta) o B (rotulada como interpretación); I2/I3/I4.
   **Decidido e implementado:** Q3 opción B (`revision_12/q3_opcion_b/`), probado con
   simulaciones; `inconsistent_data` con I2: propuesta para el responsable de los
   datos en `revision_12/propuesta_documentacion_sla/` (Confluence sin cambios).
   Borrador final de la sección documental (versión 3) con D0–D8 decididas y
   D7b pendiente (fechas `timestamp without time zone`, sin convención
   documentada; la sesión UTC no la acredita). Siguiente paso: revisión del
   borrador y definición de D7b; Confluence sin cambios. E6 sigue sin validación real.
   **Versión 4:** D7b decidida (los valores actuales se interpretan como UTC; decisión
   explícita, no convención histórica), D7a = inicio de la transacción de lectura,
   D3 v2 (closed_at no interviene en abiertos). Texto para publicar, sin historial:
   `propuesta_documentacion_sla/texto_operativo.md`.
   **Publicado** (autorizado) en «Cobalto - Gestión de SLA» v6 y sincronizado
   (1 página, 3 fragmentos v6, sin fallos); índice verificado en solo lectura
   (`revision_12/publicacion_sla/`). Observación: el troceado separa la frase
   introductoria de la lista de inconsistencias (fragmentos 0001/0002, con solapamiento
   y vecinos). Siguiente paso, con autorización: una única validación real de E6.
   **Referencia v6** (`revision_12/referencia_v6/`, la de revision_8 se conserva):
   matriz 30/30 en dos zonas de sesión; datos actuales (solo lectura): 10 HIGH
   incumplidos (agentes 2: 4, 4: 3, 6: 3), 0 indeterminados, 0 sin agente, 0 frontera
   en ±120 min; igual que la referencia v5. El usuario ejecutará una sola consulta real.
   **Validación real tras la v6 (trace `c7e2c0b7f2df`): fallida** (`revision_13/`):
   rechazo por dos errores de copia del revisor (referencia SQL sin la línea 11; dos
   citas de missing_data alteradas), mientras el defecto real (no excluye cierres ni
   creaciones futuros de CLOSED: E17, E18, L4) pasó como inconsistent_data=verified.
   La barrera consumió la única reparación sin revisión documental. Propuesta P1–P5
   pendiente de decisión; sin cambios de producción.
   **P1–P5 implementados** (`revision_13/implementacion/`): 1064/1064; migración
   sin defectos de producción (`fallos_migracion.md`). Pendiente: comprobación
   PostgreSQL de `corregido_v6.sql`: **ejecutada el 2026-10-30** (solo lectura): 30/30 en
   UTC y 30/30 en America/Lima; datos actuales 10 (4/3/3) = referencia v6. Pruebas
   simuladas (1064) y ejecución real del SQL acreditan cosas distintas; el recorrido
   con el LLM real sigue sin validar.
   E6 queda pendiente de validación real. **Autorización de tablas corregida**
   (`docs/revisiones/AUTORIZACION_TABLAS/`): `JOIN support."cases"` y `JOIN cases`
   pasaban sin detectarse; ahora toda relación no acreditable se bloquea, también dentro de JOIN entre paréntesis; 1074/1074. Corregido y probado localmente; no es una auditoría completa de seguridad SQL.
   **Validación real de E6 preparada** (`ETIQUETAS_SALIDA/revision_14/`): backend con el código
   actual, referencia v6 de partida (10: 4/3/3) y herramienta de comparación por caso.
   **Ejecución real `d05d7ef08825` (conversación 8d7c8b67-…): fallida en la preparación del
   estado**, sin generación ni ejecución SQL (no valida ni refuta la revisión 13): la cita de
   `agent_assignment` une fragmentos con «;» y la corrección, que recibe un error genérico,
   repite la unión. Diagnóstico y propuesta C1–C2 en `revision_14/diagnostico_d05d7ef08825/`;
   **C1 y C2 implementados** (`revision_14/citas_salida/`): rechazo con key, kind y cita;
   tramo continuo o una key por parte; 1084/1084. E6 sigue pendiente de validación real.
   **Ejecución real `0d0961024c71` (conversación fa4701e4-…): fallida en la validación SQL**
   (dos candidatos, única reparación, sin ejecución). Reconstruida por el recorrido de
   producción con las salidas registradas y corregidas siete causas generales (revisión 15,
   `ETIQUETAS_SALIDA/revision_15/`): motivos completos de la barrera, pauta de agrupación,
   cobertura posicional, condiciones revisadas también con valid=false, contradicciones y
   agrupamiento de defectos, linaje por CTE encadenados y hechos de tiempo; 1110/1110. Ambos
   candidatos dependen de la zona de la sesión (23/30 en America/Lima). Decisión abierta: fijar
   la zona en el ejecutor. Prueba de pago propuesta, no ejecutada. E6 sigue pendiente.
   **Piloto automatizado preparado, no ejecutado** (`ETIQUETAS_SALIDA/revision_16/`): 5 SQL
   fijos con resultado esperado por la referencia v6; fase 1 (≤ 10 llamadas, parada al primer
   veredicto erróneo) y fase 2 (recorrido completo, ≤ 21 llamadas) con límites exigibles en el
   arnés; tarifa verificada de gpt-5.4-mini.
   **Fase 1 ejecutada una vez (`revision_16/piloto/ejecucion_1/`): fallida.** El revisor real
   rechazó el SQL correcto (2 llamadas, 0,0317 USD; SQL 2-5 sin revisar): cobertura por rangos
   incompleta, `default_behavior` rechazado sin condición incumplida y aspectos apoyados en
   unidades que el propio revisor marcó como no condición. Correcciones generales (revisión 16,
   `revision_16/README.md` §7-11): clasificación obligatoria por unidad en el esquema estricto
   (`unit_classification`; `non_condition_refs` = []), coherencia posicional con las condiciones,
   `null_propagation` por CTE consumidor único y `AT TIME ZONE`, pauta genérica de
   `default_behavior`. Fixtures migrados con la regla M16 (omitida → 'condition' sin desglose,
   nunca 'non_condition') y clasificaciones explícitas añadidas. 1125/1125; diff exacto en
   `revision_16/implementacion/REVISION_16.diff`. Depende del LLM: clasificar bien cada unidad y
   no rechazar aspectos correctos. Siguiente paso, con autorización: repetir solo la fase 1
   (≤ 10 llamadas, cota 1,78 USD, estimado 0,22-0,41 USD). Fase 2 no autorizada.
   Antes de repetir: el contraejemplo de lecturas múltiples original se conserva (caso fuera del
   alcance demostrado); al revisarlo apareció un hecho falso abierto desde Q4 (autounión del CTE:
   `null_propagation` verified y prueba de missing_data concedida). Corregido: el CTE debe leerse
   una sola vez. **Fase 1 repetida (`ejecucion_2/`): fallida** en el SQL correcto tras 1 llamada
   (0,0068 USD; acumulado 0,0385): el revisor de criterios citó 9-10 para un código de 8-12. La
   regla de líneas pasa a `SQLLineRef` y a `CRITERION_REVIEW_PROMPT`; 1131/1131. La revisión de
   operación con el contrato nuevo sigue sin medirse con el LLM. Sin más gasto autorizado.
   **Resolución determinista de referencias (autorizada):** `resolve_sql_refs` valida primero en
   modo estricto; si solo falla la localización por líneas, admite `code` si aparece exactamente
   una vez como lexemas exactos y contiguos en el mismo candidato (nunca en literales o
   comentarios), calcula las líneas reales y registra `[SQL REFERENCE NORMALIZED]` (declaradas,
   resueltas, motivo). Solo procedencia. `normalize=False` conserva el modo estricto. La salida
   grabada de `ejecucion_2` se resuelve a 8-12; 1136/1136. **`ejecucion_3` ejecutada: fallida**
   en el SQL correcto (2 llamadas, 0,0358 USD; acumulado 0,0743). Primera medición de la revisión
   de operación con el contrato nuevo: 5 referencias normalizadas, pero 41 unidades `condition`
   sin desglose (5 condiciones, una por aspecto), un issue `[schema]` sin defecto y un orden no
   pedido tipado `other`. Hipótesis de mejora (no causa demostrada): el esquema pedía la
   clasificación al final y el veredicto al principio. Cambiado el orden (evidencia → veredicto), `ordering_claim` sin `other`; 1139/1139
   (§15). Depende del LLM. Sin gasto autorizado.
   **`ejecucion_4`: fallida** (2 llamadas, 0,0316 USD; acumulado 0,1059): falsos `not_implemented`
   en missing_data/inconsistent_data (juicio del revisor) y 27 unidades sin desglose. Sin cambios de
   código. Revisión del diseño en `revision_16/REVISION_DISENO.md`: propuesta (no implementada)
   de lista de comprobación por unidad que sustituye a conditions + unit_classification +
   formula_checks, sin sla_rule en la revisión de criterios y con la aplicabilidad tomada de la
   revisión de predicados. Pendiente de decisión. Sin más gasto autorizado.
   **Revisión 17 (A + B) implementada, probada solo localmente; no validada con el LLM real**
   (`ETIQUETAS_SALIDA/revision_17/README.md`). La revisión de operación usa
   `documentary_rule_checks`: una decisión obligatoria por unidad (`non_condition`,
   `implemented`, `not_implemented`, `not_applicable`, `undetermined`) más evidencia SQL por
   referencias. Sustituye a conditions, unit_classification, non_condition_refs, formula_checks y
   los aspectos. `not_implemented` bloquea como defecto del SQL; indeterminadas, evidencia no
   resoluble, solapes incoherentes o ninguna implementada, como defectos de la revisión. B1:
   `sla_rule` sale de la revisión de criterios y solo se comprueba, unidad por unidad, en la
   revisión documental obligatoria. La aplicabilidad previa se recontrasta con el SQL final, pero
   no prueba el umbral ni la fórmula. Q4 retirada; Q2 y Q3 se mantienen. Fixtures y salidas reales
   migrados con M17, que conserva sus errores: ejecucion_1, 3 y 4 siguen rechazadas. Contraejemplo
   nuevo de selección; al escribirlo se corrigió que el contraste posterior aceptara `output` como
   clave. 1142/1142, arnés 7/7, mutantes en §7 del README. Sin base fiable para el diff histórico
   de la revisión 17 (limitación documentada); instantánea identificada en `revision_17/estado/`.
   Siguiente piloto preparado en `revision_16/piloto/ejecucion_5/`, no autorizado: fase 1
   ≤ 1,78 USD, fase 2 ≤ 2,28 USD, ciclo con una repetición justificada ≤ 8,12 USD. Gasto
   acumulado del piloto: 0,1059 USD.
   **Fase 1 en `ejecucion_5`: fallida** (2 llamadas, 0,0326 USD; acumulado 0,1385): el revisor
   negó las 8 unidades de fechas ausentes o inconsistentes que las líneas 15-23 del SQL correcto
   implementan, contradiciendo su propia evidencia `e2`; solapes incoherentes. Sin cambios de
   producción. Replay `R17PilotExecution5Tests`. Opciones (inventario de filtros y evidencia
   obligatoria para `not_implemented`) en `revision_17/README.md` §13, pendientes de decisión.
   **Opciones 1 y 2 implementadas (autorizadas, sin llamadas de pago; no validadas en real)**
   (`revision_17/README.md` §14, diff `revision_17/implementacion/OPCIONES_1_2.diff`): inventario
   determinista `verified_facts.row_filters` (WHERE/ON/HAVING/FILTER por nivel, árbol and/or/not/group,
   CTE con consumed, efecto de la cláusula; `unknown` si no se reconstruye; estructura, no prueba) y
   `not_implemented` solo es defecto del SQL con evidencia resoluble del código examinado y motivo; si
   no, revisión no concluyente (bloquea). Salidas reales de ejecucion_4/5 sin alterar (SHA-256 fijado):
   siguen rechazadas, ahora como revisión no concluyente. Siguiente paso posible: fase 1 en
   `ejecucion_6` (≤ 10 llamadas, ≤ 1,78 USD); si falla, se detiene esta línea y se comparan
   alternativas de diseño y modelo con presupuesto.
   Antes era la propuesta: **E6 I3** (pauta "clave nula").
   - **Defecto:** el prompt de generación recomienda
     `CASE WHEN key IS NULL THEN '<texto>' ELSE name END`, y la barrera
     `CASE` lo rechaza cuando hay un criterio documental (también en la
     reparación). Es una inconsistencia demostrada entre la generación y la
     validación (`ETIQUETAS_SALIDA/revision_3/README.md`).
   - **Impacto funcional:** una consulta legítima (agrupar o listar con
     "sin asignar" bajo un criterio documental) falla en lugar de
     ejecutarse. No se ha observado en real.
   - **Restricciones:**
     - no relajar la barrera: ampliar la exención a residuos de otra columna
       reabre el caso adversario `residuo_otra_columna`;
     - mantener la semántica de ausencia en un `LEFT JOIN` (la clave nula
       distingue "sin fila relacionada" de "nombre nulo").
   - **Criterio de cierre acotado:**
     - **local:** generación, validación y reparación coinciden sobre la
       pauta de ausencia con criterio documental; los 29 casos adversarios
       de E6 y la cadena siguen pasando;
     - **real, opcional:** una consulta con criterio documental y una
       etiqueta de ausencia que se ejecuta sin `sql_compilation_error`.
   - **Decisión asociada:** retirar o conservar el diagnóstico temporal
     `SYNTHESIS_CLAIMS_DEBUG_DIR` (D20). Es un cambio pequeño y local.
   - **Segunda opción: `requires_full_tool_result` en listados** (limitación
     observada en D19). Hoy el backend no lo verifica. Si el modelo lo
     declara `false` en un listado truncado, `evidence_sufficient` puede
     quedar en `true`, aunque el bloque determinista avisa del límite.
     Impacto en un campo público; el cierre requiere definir de forma
     determinista qué es un listado completo, que es menos acotado que I3.
1. **Validación real de E1 (opcional):** queda fuera del alcance aceptado. Si
   se decide hacerla, sin tocar `.env`, credenciales ni servicios
   compartidos, hay dos opciones; la elección corresponde al responsable:
   - **(a)** esperar u observar una caída real de una fuente y ejecutar una
     consulta SQL y una mixta;
   - **(b)** autorizar un proceso de backend aparte cuyo transporte hacia una
     sola fuente falle por diseño. Por ejemplo, una variable de proceso que
     apunte esa fuente a un host local inexistente. Eso exige definir el
     mecanismo, porque hoy no existe en el código.
   - Con la opción (b) **no** se validan la red ni la fuente real, solo el
     backend real. Debe registrarse así.
2. **Latencia de E1 (no optimizar todavía).** Una consulta independiente
   espera al descubrimiento de las fuentes que no necesita. Los presupuestos
   son por llamada (unos 93 s por llamada GraphQL de Monday con timeouts y
   unos 30 s por petición de Confluence), no un límite total de la petición.
   Opciones a evaluar, sin implementar todavía:
   - presupuesto de tiempo propio del catálogo;
   - descubrimiento diferido solo de las fuentes que el plan necesita;
   - interrupción de los reintentos cuando el plan no usa la fuente.
   - Requiere decidir si se acepta como limitación del TFM.
3. **E2, instalador:** antes de ejecutarlo en la base activa, debe reconocer
   los índices equivalentes por su definición. Hoy crearía uno duplicado. La
   tabla actual no lo necesita.
4. **Hallazgos pendientes**, según `CIERRE_BACKEND.md`:
   - R4: descubrimiento de proyectos en Confluence;
   - D16: comprobación C de E5/R1.
5. **E6 pendiente:** acreditar el contenido de las ramas explícitas de `CASE`
   frente a la evidencia documental (también fuera de las etiquetas), o
   aceptarlo como limitación. Decidir I3 (alinear la pauta "clave nula" con
   la barrera) e I4 (`COALESCE` fuera de la presentación exacta).
6. **Decisiones abiertas:**
   - D14: el frontend y `partial_synthesis`;
   - D15: `context_reliable` en el camino normal;
   - `rag_search` con dominio cuando Confluence está caído: hoy se bloquea
     aunque exista documentación indexada localmente (limitación registrada);
   - pendientes de E1: errores GraphQL con HTTP 200 sin distinguir recurso de
     permiso, y pérdida de la disponibilidad al convertir `ProjectCatalog` en
     `dict`;
   - si se verifica en el backend `requires_full_tool_result` en los
     listados (limitación observada en D19).
   **Fase 1 en `ejecucion_6`: fallida** (autorizada; 4 llamadas, 0,0640 USD; acumulado del piloto
   0,2024): SQL 1 aceptado por primera vez; SQL 2 rechazado sin motivo acreditado: no ve la línea
   `closed_at <= CURRENT_TIMESTAMP` ausente, la afirma implementada con evidencia que no la contiene y
   rechaza por dos negaciones falsas que en SQL 1 había afirmado. Llamadas sin razonamiento (por
   defecto `none`). Sin más ajustes, por instrucción del usuario: comparación de alternativas de
   diseño y modelo en `revision_17/README.md` §15-16, pendiente de decisión.
   **Comparación M1 preparada, no ejecutada** (`revision_17/README.md` §17,
   `revision_17/comparacion_m1/`): reasoning=medium solo en las llamadas del revisor y solo en el
   proceso del arnés; 3 repeticiones por SQL sin parar ante fallos; ≤ 30 llamadas, 32 000 tokens de
   salida con razonamiento, ≤ 2,20 USD (gasto estimado 0,87-1,69). Peticiones congeladas e
   idénticas a `ejecucion_6` salvo `criterion_checks` (salida de la revisión de criterios de la
   misma ejecución). Pruebas del arnés 15/15, controles negativos 8/8. Pendiente de autorización.
   **Comparación M1 ejecutada una vez** (autorizada; 29 llamadas, 1,3900 USD; acumulado 1,5924;
   `revision_17/README.md` §18): SQL 1 aceptado 1/3 (dos rechazos por defectos de la salida del
   revisor: regla repetida y solapes); SQL 2 detectado 2/3 y **aceptado por error 1/3**; SQL 3, 4 y
   5 detectados 3/3 (SQL 4 con un motivo falso en una repetición). Es una comparación del revisor,
   no una validación del flujo completo: E6 sigue pendiente. Sin correcciones ni más llamadas.
   **M1 no supera el criterio.** Alternativas comparadas, sin implementar (`revision_17/README.md`
   §19): 1) modelo más capaz solo en la revisión documental; 2) extracción de reglas (una vez por
   versión, aprobada por una persona) separada de su comprobación por SQL; 3) acotar y declarar
   revisión humana. Errores de M1 separados entre modelo, contrato y evaluador. Experimento mínimo
   propuesto, no autorizado: brazo A (gpt-6.1-sol en la revisión documental) y brazo B (comprobación
   por regla con lista aprobada, gpt-5.4-mini medium), 5 SQL × 3, 15/15 por brazo, cota total 6,00 USD.
   **Brazo B preparado, no ejecutado** (`revision_17/README.md` §20, `revision_17/brazo_b/`): lista
   experimental de 36 reglas de la página 524330 v6 con cita, procedencia, contexto y copias
   agrupadas, y criterios fijados, ambos pendientes de aprobación (`aprobacion.json` no existe);
   una llamada por SQL con todas las reglas en formato cerrado; ≤ 15 llamadas, 32 000 tokens de
   salida, ≤ 1,60 USD. Evaluador corregido: M1 reevaluado aparte, con sus archivos intactos.
   Pruebas 22/22, controles 12/12. Brazo A sin preparar ni ejecutar.
   **Revisión previa a aprobar el brazo B** (`revision_17/README.md` §21): el original v6 agrupa
   «negativo:» solo con R25-R26 y la referencia aplica esa lectura; el texto troceado lo pierde y la
   lista actual no es neutral. Propuesta pendiente: contexto según el original y quitar R29 de las
   consecuencias del SQL 2. Sin aprobación ni llamadas.
   **Brazo B regenerado** (`revision_17/README.md` §22): contexto de R25-R28 según el HTML original
   (estructura que la ingesta pierde; no se demuestra su recuperación automática), solo la página v6,
   R29 fuera del SQL 2 y consecuencias del SQL 3 con contraejemplos ejecutados en solo lectura (R08 y
   R11 retiradas, R29 añadida). Pruebas 24/24, controles 14/14. Sin aprobación ni llamadas; ≤ 1,60 USD.
   **Brazo B ejecutado una vez** (aprobado; 5 llamadas, 0,2977 USD; acumulado 1,8901;
   `revision_17/README.md` §23): parado tras la ronda 1 (2 de 5). Detecta los defectos de SQL 2 y 3,
   pero niega R19 (UTC del instante) en SQL 1, 2 y 5 y R29 en SQL 2. Sin errores de referencias ni de
   formato. SQL 4 y 5 solo son controles documentales. Sin correcciones; E6 pendiente.
   **Experimento de modelo preparado, no ejecutado** (`revision_17/README.md` §24,
   `revision_17/modelo_sol/`): brazo B con gpt-6.1-sol como única variable (peticiones idénticas salvo
   `model`), medium, ≤ 15 llamadas, 32 000 tokens de salida, ≤ 4,50 USD; disponibilidad comprobada
   sin coste antes de llamar. Pruebas 10/10, controles 8/8. Fallo de aislamiento de una prueba del
   brazo B documentado en `brazo_b/NOTA_PRUEBA_AISLAMIENTO.md` (no funcional).
   **Evaluación de arquitectura y contrato de respuesta** (`revision_17/README.md` §25): replay
   offline de las respuestas guardadas (18/18 mismo veredicto, 23/23 puntos fijos, sin fallos de
   parsing); contradicciones contrato-backend C1-C6; origen de cada fallo. Sol sigue sin autorizar.
   **Experimento con gpt-6.1-sol ejecutado una vez** (autorizado; 5 llamadas, 0,5277 USD con cota;
   acumulado 2,4178; `revision_17/README.md` §26): ronda 1 con 4 de 5 (SQL 1, 3, 4 y 5 pasan; desaparece
   la negación falsa de R19); el SQL 2 detecta R27 pero niega R29 (falsa según los criterios), así que no
   pasa. Respuestas brutas guardadas e iguales al objeto parseado. Requisito de autonomía registrado:
   reglas desde Confluence, sin listas manuales. Decisión siguiente pendiente del usuario.
   **Revisión 18 planificada, no implementada** (`ETIQUETAS_SALIDA/revision_18/PLAN.md`): estructura de
   página desde el HTML en la ingesta, extracción automática de reglas (obligación, excepción,
   afirmación sobre el conjunto) con caché por versión y hash, comprobación por regla con modelo
   configurable; R29 como pregunta propia de exhaustividad. Evaluación E1-E4 fijada; cota 13,00 USD por
   fases. Sol sigue fallido. Pendiente de decisión.
   **Revisión 18 implementada en copia aislada, sin integrar** (`../prototype_r18/`; entrega en
   `ETIQUETAS_SALIDA/revision_18/copia_de_entrega/`): estructura de página, extracción automática con
   caché, comprobación por regla, fallos documentales controlados; instalador y migración sin ejecutar.
   1204 pruebas (1167 aprobadas, 37 archivadas, 0 fallidas); mutantes 21/21. Sin llamadas; E1-E4 sin
   autorizar (cota 26,50 USD; 21,00 con la corrección del esquema de salida, no aplicada); E6 pendiente.
   **Revisión 18: esquema de salida corregido y E1 preparado** (copia aislada, sin integrar): esquema de la
   comprobación de 78 316 a 7 764 caracteres (peor caso 0,91 → 0,54 USD); 1205 pruebas (1168 aprobadas,
   37 archivadas, 0 fallidas). E1: 6 entradas × 3, referencias de significado para v6, tres variantes,
   98518 v3 y 524322 v2; ≤ 36 llamadas, ≤ 7,00 USD, gpt-6.1-sol medium; sin autorizar. E2-E4 sin autorizar.
   **E1 ejecutado una vez (2026-11-01), no pasa** (`prototype_r18/.../revision_18/e1/ejecucion/DIAGNOSTICO.md`;
   copia en `copia_de_entrega/e1_ejecucion/`): ronda 1 2/6, parada; 8 llamadas, 0,3287 USD; rondas 2-3 no
   ejecutadas. A: «Si ambos tiempos son iguales» agrupada en la obligation estricta (defecto de la referencia);
   B: `applies_when` vacío en «Fechas necesarias» en v6_excepcion (defecto del modelo). Clave: `prototype/.env`
   vía `lanzar_e1.py` (decisión del usuario). Sin cambios propuestos; E2-E4 sin autorizar.
   **Corrección A/B y reevaluación 1 (sin llamadas)** (`.../revision_18/e1/reevaluacion_1/REEVALUACION.md`;
   copia en `copia_de_entrega/e1_reevaluacion_1/` y `correccion_e1/`): A y B eran errores del evaluador; criterio
   general de excepción frente a obligación condicional en el contrato de extracción (r11 = obligación condicional;
   desviaciones = avisos; relaciones equivocadas o inventadas = errores). Reevaluadas las 8 respuestas: las 6
   aceptadas pasan; los 2 iniciales siguen rechazados por la validación. 1214 pruebas (1177, 37 archivadas, 0
   fallidas); E1 offline 16/16; mutantes 11/11. Ejecución original intacta y fallida. Repetición E1-R1 propuesta:
   36 llamadas, tope 3,00 USD; sin autorizar. Pendiente de decisión: excepciones encadenadas (no implementado).
   **E1-R1 ejecutado una vez (2026-11-01): pasa 18/18** (`.../revision_18/e1/repeticion_1/RESULTADO.md`; copia en
   `copia_de_entrega/e1_repeticion_1/`): 19 llamadas, 0,6846 USD; 17/18 intentos iniciales válidos; 1 corrección
   (variante: excepción encadenada rechazada por la validación, corregida); 20 avisos del criterio. Gasto real
   acumulado 3,43 USD. Excepciones encadenadas siguen sin admitir. E2-E4 sin autorizar; E6 pendiente.
   **E2 preparado, sin ejecutar** (`.../revision_18/e2/PREPARACION.md`; copia en `copia_de_entrega/e2_preparacion/`):
   13 SQL (4 correctos, 2 controles, 7 defectos) respaldados en solo lectura; 3 juegos de reglas = extracciones v6
   de E1-R1; criterios por unidades congelados; 39 peticiones congeladas; pruebas 15/15, mutantes 11/11. 39 llamadas,
   tope 8,00 USD (esperado 3,5-6,2). Sin autorizar.
   **E2 ejecutado una vez (2026-11-01), no pasa** (`.../revision_18/e2/ejecucion/DIAGNOSTICO.md`): ronda 1 9/13,
   13 llamadas, 1,00 USD; rondas 2-3 sin probar. Sin defectos omitidos ni motivos falsos; 4 no concluyentes: 05, 08, 10
   por error del arnés (esquema como texto: temporal_context unknown en las 13 peticiones; ningún resultado vale como
   prueba de producción) y 13 por decide (_explained acepta contención en una cita amplia). Sin correcciones; decisión
   pendiente. Gasto acumulado 4,44 USD.
   **Corrección del arnés E2 y de _explained (sin llamadas, sin recongelar)** (`.../revision_18/e2/CORRECCION.md`;
   copia en `copia_de_entrega/e2_correccion/`): entradas por el recorrido real (validate_sql_semantics → check_rules
   interceptado; esquema dict, temporal_context resuelto, reglas de las 3 páginas); _explained ya no acepta una cita
   amplia que contiene la exclusión. 1220 pruebas (1183, 37 archivadas, 0 fallidas); E2 offline 17/17; mutantes 16/16 y
   4/4. Pendiente: recongelar en congelado_2 y autorizar la ejecución 2 (39 llamadas, tope 8,00 USD).
   **Ronda 2 de la corrección** (CORRECCION.md §5): hechos reconocen timezone('<zona>', x) = AT TIME ZONE (zone_applied;
   null_propagation con zona literal); decide: exclusión de más es error del SQL solo acreditada (negación vinculada sobre
   ese código o ninguna otra cita la incluye); dentro de una cita amplia sin acreditar → no concluyente. 1226 pruebas
   (1189, 37, 0); mutantes 13/13; E2 offline 17/17. Sigue pendiente recongelar y autorizar.
   **Ronda 3 y recongelación** (CORRECCION.md §6): exclusión de más sin motivo ni negación vinculada → no concluyente;
   con motivo, juicio del revisor validado estructuralmente (no prueba). 1227 pruebas (1190, 37, 0); mutantes 6/6.
   congelado_2: 39 peticiones listas; ejecución 2 de E2 pendiente de autorización (39 llamadas, tope 8,00 USD).
   **E2 ejecución 2 (2026-11-01), no pasa** (`.../e2/ejecucion_2/DIAGNOSTICO.md`): ronda 1 12/13, 13 llamadas, 1,17 USD;
   rondas 2-3 sin probar. 7/7 defectos detectados, 0 aceptaciones falsas, 0 no concluyentes; 1 motivo falso en SQL 11
   (b10.u1) debido a una omisión mía en criterios_e2.json (consecuencia real, contraejemplo X_actualizacion).
   Sin correcciones; decisión pendiente. Gasto acumulado 5,61 USD.
   **Criterios v2 y continuación preparada** (`.../e2/CONTINUACION.md`): b10.u1 añadida a SQL 11 (X_actualizacion);
   reevaluación offline 13/13 con peticiones idénticas (oficial sigue fallido con v1). Omisión equivalente encontrada
   en SQL 06 (b10.u1; C1, C5), sin aplicar: decisión pendiente. Continuación (26 llamadas, rondas 2-3, tope 4,00 USD)
   preparada en continuacion_preparada/, sin autorizar.
   **Criterios v3 (b10.u1 también en SQL 06) y continuación ejecutada** (`.../e2/continuacion/RESULTADO.md`): ronda 1
   reevaluada 13/13 + rondas 2-3 (26 llamadas, 2,40 USD) = 38/39; no es una ejecución con criterios fijos desde el
   inicio. 21/21 defectos detectados, 0 aceptaciones falsas, 0 motivos falsos, 1 no concluyente (13, ronda 3: la
   negación de b14 cita la condición que contiene la exclusión y decide solo acepta una cita dentro). Decisión
   pendiente. Gasto acumulado 8,01 USD.
   E2 se conserva 38/39 con la limitación documentada (13 rechazado por b14; exhaustividad no concluyente en la ronda 3).
   **E3 preparado, sin ejecutar** (`.../revision_18/e3/PREPARACION.md`): reproducción offline del rechazo de 13 (la
   reparación recibe el defecto y, aparte, la revisión no concluyente); E3a (E6 completo, extracción automática, 40
   llamadas, tope 3,00) y E3b (sin documentación, 15 llamadas, tope 1,00, solo si E3a pasa); congelado con 36 páginas;
   pruebas 8/8, mutantes 10/10. Sin autorizar.
   **E3 ejecutado una vez (2026-11-01), no pasa** (`.../e3/ejecucion/DIAGNOSTICO.md`): E3a 16 llamadas, 0,34 USD; reglas
   extraídas automáticamente (3 páginas, primer intento); candidato y reparación rechazados con negaciones correctas
   (ninguno aplica UTC; matriz Lima 24/30 y 23/30); ningún SQL ejecutado; síntesis parcial sin cifras. E3b no
   ejecutada. Fallo de generación/reparación (mini), no de la comprobación. Pendiente: ingesta y persistencia de
   estructuras y reglas, E4, integración. Gasto acumulado 8,35 USD.
   **Estudio offline de E3 (opción 1)** (`.../e3/estudio_opcion1/ESTUDIO.md`): entradas suficientes (regla UTC en la
   evidencia, tipos sin zona, defecto explícito en la reparación); sin contradicciones; dos posibles insuficiencias no
   demostradas; incumplimiento del modelo demostrado (no su causa). Propuesto, sin implementar: comparación mini/Sol sobre
   las peticiones grabadas, 12 llamadas, tope 1,50 USD, oráculo determinista.
   **Comparación de modelo ejecutada** (`.../e3/comparacion_modelo/RESULTADO.md`): 12 llamadas, 0,16 USD; sobre las
   peticiones grabadas de E3a, mini 0/6 correctos, Sol medium 6/6 (evidencia limitada). Observación: Sol fija la zona con
   CURRENT_TIMESTAMP AT TIME ZONE 'UTC' y los hechos lo describen como columnas sin zona (riesgo de rechazo falso).
   Pendiente decidir: modelo configurable, descripción de esa forma, nueva E3. Gasto acumulado 8,51 USD.
   **Modelo configurable y hechos del instante actual** (`.../e3/hechos_temporales/CAMBIOS.md`): llm_config
   'sql_generation' (mini por defecto); hechos con conversión del instante actual y result_type, sin veredictos.
   1233 pruebas (1196, 37, 0); mutantes 8/8. **2.ª E3 preparada** (`.../e3/PREPARACION_2.md`, congelado_2): Sol en
   generación y reparación; ≤ 55 llamadas, ≤ 4,00 USD; sin autorizar.
   **2.ª E3 ejecutada (2026-11-01)** (`.../e3/ejecucion_2/DIAGNOSTICO.md`): **E3a pasa los 14 criterios** (E6 completo,
   reparación por revisión no concluyente, SQL ejecutado igual a la referencia; 17 llamadas, 0,47 USD); **E3b no pasa**
   (el plan de salida mini no declaró group_by → modo estructurado → Sol declaró no respondible; sin cifras
   inventadas; 6 llamadas, 0,05 USD). Opciones pendientes. Gasto acumulado 9,03 USD.
   **Opción 1 implementada (sin llamadas)** (`.../e3/opcion1/CAMBIOS.md`): `grouping_dimensions` en
   `text_to_sql_service` elige SQL completo cuando una agregación tiene dimensiones de agrupación, aunque el modelo no
   declare group_by (métricas, constantes y campos cubiertos por criterios no son dimensiones; ante la duda, SQL).
   E3b reproducido offline → SQL completo; E3a sin cambios (petición idéntica byte a byte).
   **Reparación con la vía conservada:** reproducido offline con el plan de E3b que la reparación podía volver a
   structured y perder la agrupación; ahora generate registra `_generation_mode`, la reparación en modo sql usa el
   formato de SQL completo y sql_service no ejecuta una reparación estructurada. Conteos simples y E3a (generación y
   reparación) idénticos. 1247 pruebas (1210, 37, 0); mutantes 12/12. **Repetición única de E3b preparada**
   (`.../e3/repeticion_e3b/PREPARACION.md`, `congelado/` rehecho): ≤ 15 llamadas, ≤ 1,00 USD, esperado 0,06-0,15;
   sin autorizar; E3a no se repite.
   **Repetición de E3b ejecutada (2026-11-01)** (`.../e3/repeticion_e3b/ejecucion/DIAGNOSTICO.md`): **no pasa**
   (4/6). SQL correcto e igual a la referencia, sin reparación; la síntesis (mini) declaró las cifras con
   field="rows" en vez de la columna, repitió el error tras la única corrección → synthesis_validation_error, sin
   publicar cifras. Además: con citas de criterios iguales a la pregunta entera, grouping_dimensions no detecta la
   dimensión (esta vez mini declaró group_by). Opciones 1 (corrección con columnas disponibles) y 3 (reforzar la
   opción 1) propuestas, sin aplicar. 9 llamadas, 0,06 USD. Gasto acumulado 9,09 USD.
   **Opciones 1 y 3 implementadas (sin llamadas)** (`.../e3/opciones_1_3/CAMBIOS.md`): la corrección de síntesis
   recibe las columnas reales de la evidencia SQL (sin sustituir ni inferir; las dos respuestas grabadas siguen
   rechazadas); una cita amplia (toda la pregunta o compartida con la población) no acredita un filtro y la
   población no cubre caracteres (ambos planes de E3b sin group_by → SQL completo; conteos simples y filtrados con
   fields=[] o cita dentro del filtro siguen estructurados). E3a: generación, reparación y síntesis idénticas.
   1256 pruebas (1219, 37, 0). Mutantes INCOMPLETOS: la ejecución se detuvo por falta de memoria y no se relanzó
   (14 detectados; superviviente = hueco de prueba corregido; 3 de la opción 1 sin iniciar). **2.ª repetición de
   E3b preparada** (`.../repeticion_e3b/PREPARACION_2.md`, `congelado_r2/`): ≤ 15 llamadas, ≤ 1,00 USD, esperado
   0,06-0,15; sin autorizar.
   **Controles completados (2026-11-03):** los 5 mutantes pendientes, uno por uno → **19/19 detectados** (el
   «15/16» anterior era un error de recuento: eran 14). congelado_r2 verificado idéntico al código final (84
   ficheros). 2.ª repetición de E3b lista para autorizar.
   **2.ª repetición de E3b ejecutada (2026-11-03)** (`.../e3/repeticion_e3b/ejecucion_2/RESULTADO.md`): **pasa
   los 6 criterios**. SQL completo `SELECT c.status, COUNT(*) AS case_count … WHERE c.priority = 'HIGH' GROUP BY
   c.status`, sin reparación; filas iguales a la referencia; síntesis publicada al primer intento con citas
   case_count y suma recalculada. 8 llamadas, 0,0596 USD. Gasto acumulado 9,15 USD. Límite observado: un plan que
   marque la dimensión como aggregate, sin group_by y con count_target=rows, no se detectaría (sin ajustar).
   **Estado registrado: E3b APROBADA (6/6) en esta ejecución.** Riesgo del campo aggregate documentado como
   pendiente (`RESULTADO.md`, con opciones). **E4 preparada, sin ejecutar** (`.../revision_18/e4/PREPARACION.md`,
   `comprobar_e4.py`, pruebas sin red 11/11): 6 turnos (SQL atlas, SQL boreal, Monday con filtro, RAG general,
   seguimiento en 2 turnos); ≤ 15 llamadas por turno, ≤ 60 en total, ≤ 1,50 USD; esperado ≈ 0,25-0,45. Congelación
   y ejecución pendientes de autorización.
   **E4 ejecutada (2026-11-03)** (`.../revision_18/e4/ejecucion/RESULTADO.md`): congelación de solo lectura con
   referencias iguales a las anteriores (12, 101, 18, 3 tareas, página general indexada). **5/6 turnos pasan**
   (C1, C2*, C3, C4*, C5a; *casos nuevos); **C5b no pasa**: fallo de regresión por error del revisor del estado
   (mini) que tomó la exclusión «no estén rechazadas» como preferencia de presentación; la corrección siguió al
   revisor y la barrera determinista de same_selection impidió retirar el criterio → analysis_preparation_failed,
   sin cifra incorrecta. Código del recorrido idéntico a prototype (no lo causa la revisión 18). C5a: primera
   corrección real con available_columns (opción 1), aceptada. 33 llamadas, 0,1898 USD. Gasto acumulado 9,34 USD.
   Opciones para C5b pendientes de decisión (recomendada: no consumir la corrección por objeciones del revisor a
   criterios vigentes con same_selection).
   **Opción 1 para C5b implementada (sin llamadas)** (`.../e4/seguimiento_c5b/CAMBIOS.md`): solo en same_selection
   con la selección verificada idéntica, la revisión usa SameSelectionStateReview (objeciones tipificadas); una
   objeción presentation_not_membership sobre una key heredada distinta de population es no concluyente
   ([ANALYSIS STATE REVIEW INCONCLUSIVE]) y no consume la corrección; las demás bloquean; los cambios de selección
   siguen bloqueados. Fallo grabado reproducido; con la objeción tipificada el conteo compila a status <> 'REJECTED'
   sin LIMIT y da 18 sobre las filas congeladas. Otras vías: misma petición. 1262 pruebas (1225, 37, 0); mutantes
   7/7. **Secuencia C5a → C5b preparada** (`.../seguimiento_c5b/PREPARACION.md`, `congelado/`): ≤ 15 llamadas por
   turno, ≤ 30 en total, ≤ 1,00 USD; esperado 0,10-0,15; sin autorizar.
   **Secuencia C5a → C5b ejecutada (2026-11-03)** (`.../seguimiento_c5b/ejecucion/RESULTADO.md`): **no pasa**.
   C5a falló (sql_compilation_error, sin respuesta): el plan de salida (mini) añadió invoice_id («5 facturas de
   Atlas»), la revisión de operación lo señaló como no pedido, la reparación lo quitó y assert_repair_preserves_output
   la rechazó por cambiar la salida. C5b no se ejecutó; [ANALYSIS STATE REVIEW INCONCLUSIVE] no se activó: la rama
   nueva sigue sin validación real. 7 llamadas, 0,0626 USD. Gasto acumulado 9,40 USD. Opciones pendientes
   (recomendada: barrera de reparación acotada a campos señalados por la revisión cuya cita es selección/límite).
   **Reparación acotada implementada (sin llamadas)** (`.../e4/reparacion_c5a/CAMBIOS.md`): removable_output_columns
   permite retirar un campo solo si un issue output_fields lo nombra y su cita del plan es solo selección o límite
   (tramos únicos, sin solape); assert_repair_preserves_output exime solo esas columnas. C5a reproducido con las
   respuestas grabadas: retira solo invoice_id, conserva invoice_number/status, status <> 'REJECTED' y LIMIT 5, pasa
   la 2.ª revisión (sustituto declarado) y da 5 filas de la referencia. Controles: identificador pedido explícitamente
   y revisor que no nombra el campo → se conserva. 1267 pruebas (1230, 37, 0); mutantes 9/9. **2.ª secuencia
   preparada** (`.../seguimiento_c5b/PREPARACION_2.md`, `congelado_r2/`): ≤ 15 llamadas por turno, ≤ 30, ≤ 1,00 USD;
   esperado 0,10-0,18; sin autorizar.
   **2.ª secuencia ejecutada (2026-11-03)** (`.../seguimiento_c5b/ejecucion_2/RESULTADO.md`): **no pasa**. C5a: SQL
   correcto sin reparación (`SELECT "invoice_number","status" … WHERE status <> 'REJECTED' LIMIT 5`, 5 filas válidas),
   pero la síntesis (mini) en la corrección perdió la declaración ya válida de «5» → value_undeclared → rechazada (la
   ayuda de columnas sí corrigió las referencias). C5b no se ejecutó. Ni FIELD REMOVAL ni INCONCLUSIVE se activaron:
   ninguna rama validada en real. 8 llamadas, 0,0642 USD. Gasto acumulado 9,46 USD. Opción recomendada pendiente:
   reutilizar declaraciones del 1.er intento ya verificadas y re-verificadas contra la misma evidencia.
   **Por decisión del usuario, antes de esa lógica: comparación de modelo de síntesis preparada (sin ejecutar)**
   (`.../e4/comparacion_sintesis/PREPARACION.md`, `comparar_sintesis.py`, `congelado/`, pruebas 8/8): peticiones
   grabadas de C5a (inicial y corrección) idénticas byte a byte; brazos mini (como producción) y Sol medium (32 k);
   3 repeticiones = 12 llamadas; criterios: aceptada por producción, respuesta correcta, cobertura de filas,
   referencias válidas y conservación de declaraciones; esperado 0,27-0,40 USD, tope 1,50. Producción sin cambios.
   **Comparación ejecutada (2026-11-03)** (`.../comparacion_sintesis/ejecucion/RESULTADO.md`): inicial mini 3/3, Sol
   3/3; corrección mini 2/3 (la fallida reproduce exactamente la pérdida de «5»), Sol 3/3. 12 llamadas, 0,0940 USD
   (mini 0,019; Sol 0,075). Gasto acumulado 9,55 USD. Conclusión limitada a este caso: Sol medium no reprodujo el
   fallo en 6 llamadas; tres repeticiones no estiman tasas. Pendiente decidir: síntesis configurable con Sol y
   validación del flujo C5a → C5b, o la reutilización determinista de declaraciones.
   **Síntesis configurable implementada (sin llamadas)** (`.../e4/sintesis_configurable/CAMBIOS.md`): llm_config
   'synthesis' (SYNTHESIS_MODEL/EFFORT; mini por defecto, peticiones idénticas a las grabadas) en la generación inicial
   y la única corrección; el revisor de recuperación conserva mini. 1270 pruebas (1233, 37, 0); mutantes 3/3.
   **3.ª secuencia preparada** (`.../seguimiento_c5b/PREPARACION_3.md`, `congelado_r3/`): síntesis Sol medium solo
   en el arnés; ≤ 15 llamadas por turno, ≤ 30, ≤ 1,00 USD; esperado 0,13-0,25; sin autorizar.
   **3.ª secuencia ejecutada (2026-11-03)** (`.../seguimiento_c5b/ejecucion_3/RESULTADO.md`): **pasa**. C5a 11/11
   (`SELECT "invoice_number","status" … WHERE status <> 'REJECTED' LIMIT 5`, 5 filas, respuesta publicada al primer
   intento con Sol); C5b 10/10 (`SELECT COUNT(*) … WHERE status <> 'REJECTED'`, sin LIMIT, 18, publicado, historial
   cargado). Sin correcciones de síntesis; FIELD REMOVAL e INCONCLUSIVE no se activaron (no validadas en real); el
   contrato SameSelectionStateReview se respondió sin objeciones. 16 llamadas, 0,1217 USD. Gasto acumulado 9,67 USD.
   Pendiente: una ejecución de los 6 turnos de E4 con el código final, frontend e integración (sin autorizar).
   **Estado registrado: secuencia C5a → C5b APROBADA con el código final (congelado_r3).** **Cierre de la revisión 18
   preparado** (`.../revision_18/CIERRE.md`): ficheros a integrar (7 nuevos, 11 modificados, pruebas M18) y
   variables de modelos (Sol medium en extracción, comprobación, generación SQL y síntesis; las añade el usuario a
   .env); pendientes de persistencia (crear tablas ANTES de integrar: sync falla sin ellas; backfill de 36
   estructuras; caché de reglas nunca ejercitada en real); aprobados con el código final (C5a+C5b, regresión) frente a
   versiones anteriores (E1-R1, E2, E3a, E3b, E4 C1-C4); procedimiento con línea base git (110 cambios sin confirmar
   en prototype) y reversión; ruta de frontend en 8001 con 5 preguntas. Validaciones propuestas: ≤ 130 llamadas,
   esperado 0,9-1,3 USD, tope 6,00; sin autorizar.
   **Integración preparada (2026-11-05)** (`.../revision_18/integracion/INTEGRACION.md`): respaldo en la rama
   `respaldo/antes-revision-18` (commit 514b02a, sin .env ni credenciales; directorio de trabajo en esa rama).
   Previas: código = congelado_r3, regresión 1270/1233/37/0, sin cambios en prototype tras la copia; simulación de la
   integración (36 ficheros + subárbol docs/revision_18) con regresión 1270/0; backfill en simulación contra la base
   activa (solo lectura): 36 páginas, 0 omitidas; base activa sin las 2 tablas nuevas. Base aislada (contenedor
   desechable 5544): 21/21 (sync sin tablas falla, tablas idempotentes e incompatibles sin DDL, backfill, atomicidad,
   caché). Operaciones exactas sobre la base activa documentadas (§2). Validación integrada preparada
   (validar_integrado.py, 8/8 sin red): V1/V2 E6 (extracción y caché), E3b, C1-C4, C5a→C5b con historial
   persistido; ≤ 150 llamadas, tope efectivo 3,00 USD, esperado 1,1-1,4. Nada integrado ni escrito.
   **Integración aplicada en la rama `integracion/revision-18` (2026-11-05, sin commit, sin fusión con main)**
   (`.../integracion/ejecucion/RESULTADO.md`): 36 ficheros + subárbol docs/revision_18 con sha256 verificados;
   regresión 1270/1233/37/0; backend = congelado_r3; tablas creadas y 36 estructuras cargadas; arranque en 8001 con
   health 200. Validación: **no pasa** (7/8 ejecutados pasan; V2 omitido). V1 (E6) falló en la preparación del estado:
   el intérprete (mini) creó un 2.º ámbito support.agents solo con la salida → barrera «exactamente una población
   SQL» → respuesta parcial documental sin cifras. E3b, C1-C4, C5a, C5b pasan; historial persistido comprobado
   (C5b cargó C5a desde la base); FIELD REMOVAL validada en real en C5a; caché de reglas sin comprobar en real
   (documentary_rules = 0). 49 llamadas, 0,3790 USD. Gasto acumulado 10,05 USD. Opciones para V1 pendientes.
   **Diagnóstico de V1 (offline, sin implementar)** (`.../integracion/v1_diagnostico/DIAGNOSTICO.md`): el contrato
   dice «separa entidades diferentes en scopes diferentes» y no comunica que el paso tiene una sola población; la
   regla la comprueba el orquestador tras resolve (0 correcciones) y la única corrección solo recibió el error léxico.
   Ya la 1.ª respuesta tenía 2 ámbitos (únicas 2 de 23 respuestas grabadas). Propuesta mínima: añadir la regla al
   error del intento (la única corrección recibe ambos defectos) y aceptar la reducción a un ámbito solo con G1-G5
   (entidad conservada existente; ámbito retirado ya con kind=output; sin filtros propios; FK acreditada; citas
   cubiertas); sin fusión automática ni cambio de prompt; peticiones aprobadas idénticas. Pendiente de aprobación.
   **Por decisión del usuario, implementado primero el contrato y el ciclo (sin G1-G5)**
   (`.../integracion/poblacion_unica/CAMBIOS.md`, en prototype rama integracion/revision-18 sin commit y en
   prototype_r18): bloque «UN PASO SQL, UNA POBLACIÓN BASE» en STATE_SYSTEM_PROMPT (+849 caracteres; cambia el
   system de TODAS las peticiones del intérprete; revisor sin cambios) y SINGLE_POPULATION_ERROR dentro del ciclo de
   resolve (la única corrección recibe ese defecto junto con el léxico; 2 intentos; barrera del orquestador
   conservada). Pruebas: V1 grabado (ambos defectos en la corrección; bloqueo con la 2.ª respuesta grabada),
   corrección válida por la revisión existente, poblaciones independientes y pérdida de criterios bloqueadas.
   1277 pruebas (1240, 37, 0); mutantes 4/4. Consecuencia: ningún caso aprobado con este código exacto y el backend ya
   no coincide con congelado_r3 (validar_integrado.py requiere nueva referencia). V1/V2 no repetidos.
   **Referencia r4 y repetición V1 → V2 preparadas (sin llamadas)** (`.../integracion/v1v2/PREPARACION.md`,
   `.../integracion/referencia_r4/`): backend distinto de congelado_r3 solo en analysis_state_service.py, con diff
   idéntico al documentado. Arnés: referencia r4, V2 solo si V1 pasa, extracción frente a reutilización por
   llamadas RuleExtraction, log y huella md5 de documentary_rules (13/13 sin red). Estado previo (lectura):
   documentary_rules 0, 36 estructuras (incluidas 295216 v2, 524330 v6, 98518 v3); no se borra nada. Límites: 40
   llamadas por turno, 80 en total, tope efectivo 2,00 USD; esperado 0,8-1,1. Sin autorizar.
   **V1 → V2 ejecutada (2026-11-05)** (`.../integracion/v1v2/RESULTADO.md`): **V1 interrumpido por falta de crédito
   en OpenAI** (429 insufficient_quota en la 3.ª extracción, 98518, y en la síntesis); V2 no ejecutado. SQL generado
   pero no ejecutado; sin respuesta publicada. Intérprete: un único ámbito al 1.er intento. Reglas extraídas y
   guardadas en la base activa: 524322 v2 (7) y 524330 v6 (33), con modelo y páginas coherentes; reutilización sin
   comprobar. 11 llamadas (9 completadas); coste real 0,1663 USD (la guarda imputó 0,9688 por las 2 fallidas a peor
   caso). Gasto real acumulado ≈ 10,22 USD. Para repetir: recargar crédito y decidir qué hacer con las 2 filas de
   reglas (el arnés exige caché vacía): borrar (autorización expresa) o adaptar la parada previa a «falta alguna
   página».

   **Continuación V1 → V2 con caché parcial (opción b), ejecutada y aprobada (2026-11-05)**
   (`.../integracion/v1v2_b/RESULTADO.md`): reglas previas comprobadas (versión, hash, contrato, modelo) y
   congeladas por md5. V1 20/20: extrajo solo las que faltaban (295216, 98518) y reutilizó 524330. V2 21/21:
   reutilización completa (524322, 524330, 98518 desde la base; 0 RuleExtraction). Exactitud E6 completa en
   ambos y respuesta publicada. documentary_rules 2 → 4 (previas intactas); conversation_turns 382 → 384.
   26 llamadas, 0,6616 USD reales; acumulado ≈ 10,88 USD. Limitación documentada y no corregida: revisión
   documental «no concluyente» en la 1.ª comprobación de V2, que consumió la única reparación.
   **Prueba breve desde el frontend preparada** (`.../integracion/prueba_frontend/INSTRUCCIONES.md`): arranque
   comprobado gratis en el 8001 (backend = referencia_r4, modelos de la validación, salud y CORS); E6 y
   listado → total de Atlas. La ejecuta el usuario; sin guarda de gasto (≈ 0,45-0,65 USD).

   **Prueba manual desde el frontend: FALLIDA** (trace 176fb1838898; `.../prueba_frontend/ejecucion_1_fallida/`):
   el intérprete puso el agente como salida de un ámbito NO ejecutado (support.agents); la regla de población única
   solo cuenta ámbitos ejecutados y la corrección recibió un error sin ámbito ni claves más «Corrige la extracción de
   la cita». Reconstrucción offline exacta. **Diagnóstico tipado implementado** (`.../diagnostico_ambito_salida/`,
   código = `referencia_r5`): ámbito, entidad, claves y dos alternativas en la única corrección, con instrucción
   estructural; regresión 1286/1249/37/0; mutantes 3/3. **Validación por POST /api/query preparada, sin ejecutar**
   (`.../validacion_http/PREPARACION.md`): registrador en el proceso del servidor que no altera solicitudes ni añade
   reintentos (16/16 offline, mutantes 2/2), tope 3,00 USD / 45 intentos; esperado ≈ 0,45-0,75 USD.

   **Validación por POST /api/query ejecutada (2026-11-05)** (`.../validacion_http/RESULTADO.md`): H1 (E6) PASA
   por HTTP (exactitud v6 completa, respuesta publicada idéntica, reglas desde caché; intérprete con un ámbito al
   1.er intento; revisión documental no concluyente → única reparación, aceptada). H2 (C5a) FALLA por 3 ConnectError
   transitorios hacia OpenAI (intento + 2 reintentos del SDK) en el plan de salida; H3 no ejecutado. 20 intentos;
   coste real ≈ 0,435 USD (imputado 2,20 por peor caso de los fallos sin conexión). Acumulado ≈ 11,32 USD. Se detuvo
   el uvicorn de la prueba manual en el 8001 (PIDs 4544/16272) por decisión del usuario.

   **Continuación H2 → H3 por HTTP (2026-11-05)** (`.../validacion_http/RESULTADO_H2H3.md`): conectividad
   comprobada gratis; H2 (C5a) pasa 12/12 y H3 (C5b) pasa 11/11 con historial persistido (18). 16 intentos, uso
   registrado 0,1237 USD, reserva imputada 0. Con H1 de la ejecución anterior: E6, C5a y C5b aprobados por la API
   HTTP real con referencia_r5. Acumulado ≈ 11,44 USD. Sin commit.

   **Cierre actualizado (2026-11-05)** (`.../revision_18/CIERRE.md` §0): versión vigente referencia_r5; E6 y C5a/C5b
   aprobados por HTTP en ejecuciones separadas; limitaciones de estabilidad y de revisión documental conservadas.
   Instrucciones de arranque actualizadas a r5 (`.../prueba_frontend/INSTRUCCIONES.md`, `verificar_arranque.py`
   ya no exige r4; log del servidor con `cmd /c` en UTF-8). Siguiente paso: comprobación breve de la interfaz.

   **Prueba manual 2 con r5 (2026-11-05)** (`.../prueba_frontend/ejecucion_2/`): E6 y el listado correctos (el
   diagnóstico de ámbito no ejecutado se ejercitó en real y funcionó; E6 tardó 178 s por la revisión documental
   no concluyente); el seguimiento falló por `user_fragment=null` del planificador. **Corrección implementada →
   referencia_r6** (`.../fragmentos_planificador/`): una única corrección del planificador si un fragmento SQL falta
   o no es literal; solo aplica fragmentos literales; planes válidos sin llamadas; aclaraciones sin cambios.
   Regresión 1296/1259/37/0; mutantes 5/5. Validación HTTP del seguimiento con r6 preparada, sin lanzar (el 8001 lo
   ocupa el servidor del usuario con r5: coordinar). Logs `*.log` (ignorados por `.gitignore`) añadidos con `-f`.

   **Seguimiento por HTTP con r6 aprobado (2026-11-05)** (`.../validacion_http/RESULTADO_SEGUIMIENTO_R6.md`): se
   detuvo solo el backend r5 del usuario (PIDs 2776/31932); listado y «¿Y cuántas son en total?» (18) pasan; 15
   intentos, 0,148 USD de uso registrado, reserva 0. Corrección de fragmentos NO activada (fragmentos válidos).
   Acumulado ≈ 11,59 USD. Evidencia en commit (incluido servidor.log, con -f).

   **Prueba manual 3 con r6: APROBADA (2026-11-05)** (`.../prueba_frontend/ejecucion_3/RESULTADO.md`): listado ->
   aclaración `479294f4…` (la revisión de ámbito eligió change_selection) -> opción 2 -> 18. La aclaración pendiente
   se consumió correctamente (resolve_clarification_reply -> clarification_selection -> PendingClarificationPlan ->
   source=original_question -> turno 397 con pending_clarification=null). CIERRE §0 reescrito con la versión r6 y
   los pendientes clasificados: A requisitos (E6 con r6, E3b/C1-C4 con el código vigente, CLAUDE.md/README,
   variables de modelo, fusión), B limitaciones, C mejoras opcionales.

   **Latencia de E6 y M1 (2026-11-05)** (`.../latencia_e6/`): habitual ≈ 103-119 s; la revisión no concluyente añade
   59-74 s y 0,13-0,17 USD (4/5 E6), siempre con el 1.er candidato `CASE … ELSE NULL END > INTERVAL` y
   null_propagation unknown. **M1 implementada → referencia_r7** (solo sql_operation_facts_service: INTERVAL
   '<literal>' como constante, semántica comprobada en PostgreSQL); regresión 1305/1268/37/0; mutantes 3 matados +
   2 equivalentes. Comparación del revisor antes/después preparada (12 llamadas, tope 2,50 USD, esperado
   ≈ 1,1-1,4), sin ejecutar. Propuesta M2 (salida compacta del revisor) sin implementar. Sin commit.

   **Comparación M1 v2 ejecutada (2026-11-05)** (`.../latencia_e6/comparacion_m1/RESULTADO.md`): 18 llamadas, 1,5153 USD.
   SQL exactos aceptados 0/6 antes y 6/6 después; control (RESOLVED como cerrado) detectado 3/3 y 3/3; sin aceptaciones
   falsas ni rechazos falsos; incertidumbre 0/9 después. Por llamada no hay ahorro; el ahorro esperado (evitar el 2.º
   intento) no está medido en el flujo completo. Sin probar: defectos en las guardas de fechas (R12, R19, R21-R23).
   Acumulado ≈ 13,11 USD. M2 y Q4 sin cambios. Evidencia en commit.

   **Control de guarda de fechas preparado, sin ejecutar (2026-11-05)** (`.../comparacion_m1/control_fechas/PREPARACION.md`):
   6 de 7 guardas son redundantes; solo `closed_at <= instante` cambia el resultado (matriz 28/30, falla C3 y
   X_cierre_posterior). Regla esperada R22. 3 llamadas, tope 1,00 USD, esperado ≈ 0,18-0,33. Después: E6 completo con r7.
   Nota: el escaneo de 59a4db2 dio 3 falsos positivos dentro de encrypted_content (base64); no son claves.

   **Control de fechas ejecutado (2026-11-05)** (`.../control_fechas/RESULTADO.md`): R22 detectada 3/3 (además R12 y R27, por el
   mismo defecto), sin incertidumbre ni motivos falsos; 3 llamadas, 0,2097 USD; acumulado ≈ 13,32 USD. **Medición de E6 con r7
   preparada, sin ejecutar** (`.../latencia_e6/medicion_r7/PREPARACION.md`): 3 ejecuciones, tope 3,50 USD / 60 intentos,
   esperado ≈ 0,8-1,3 USD; el 8001 lo ocupa el servidor r6 del usuario.

   **Medición de E6 con r7 ejecutada (2026-11-05)** (`.../latencia_e6/medicion_r7/RESULTADO.md`): 3/3 pasan (v6 completo), 82-90 s,
   sin 2.º intento; 30 intentos, 0,7021 USD; acumulado ≈ 14,02 USD. Solo E6_r2 usó la forma CASE y evalúa M1 (aceptación
   inicial con null_propagation verified); r1 y r3 fueron booleanas. El revisor fue más rápido (129-140 tokens/s): el descenso
   no es todo de M1. Backend r6 del 8001 detenido. Evidencia en commit.

   **Cierre actualizado a r7 (2026-11-05)** (`.../revision_18/CIERRE.md` §0): E6 resuelto con r7. Análisis de afectación
   (`.../integracion/afectacion_casos/AFECTACION.md`): no repetir C3, C4, C5a, C5b ni E6; E3b recomendado (prompt de r4 y
   agrupación), C1 y C2 opcionales. Pendientes: E3b, documentación, variables de modelo y fusión. Siguiente: propuesta M2.

   **Propuesta M2 sin implementar (2026-11-05)** (`.../latencia_e6/propuesta_m2/PROPUESTA.md`): evidencia en tabla, candidate_id una vez,
   sin summary y reason vacío en implemented; decide sin cambios. Simulación sobre 29 respuestas reales: decide idéntico 29/29; salida
   estimada -35 % (B) o -47 % (C). Pruebas 11/11. No prueba que el modelo responda igual: falta comparación real (18 llamadas, sin autorizar).

   **Pausa antes de cerrar la revisión 18 (2026-11-05; superada por la entrada siguiente), commit cec0cc9 en integracion/revision-18:**
   - **E3b NO se ha ejecutado** con r7. Preparado en .../integracion/validacion_e3b/PREPARACION.md: 1 petición, 7 criterios, máx. 15
     intentos, tope 2,00 USD, esperado 0,05-0,10 USD. El criterio de la respuesta exige las parejas CLOSED → 2, IN_PROGRESS → 4 y
     OPEN → 4 y rechaza totales intercambiados; pruebas 9/9 sin red. Sin C1 ni C2.
   - **M2 NO se ha implementado** ni tiene llamadas (propuesta en ccd6b94): siguiente mejora, rama separada, empezando por B.
   - **Sin fusión con main.** CLAUDE.md y README.md ya describen el comportamiento y los modelos validados; .env no se leyó ni modificó.
   - **Comando preparado (solo tras autorización expresa), desde prototype/ y con el puerto 8001 libre:**
     python -X utf8 docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/ejecucion/lanzar.py .env docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion/validacion_e3b/validar_e3b_r7.py ejecutar --autorizado docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion/validacion_e3b/salida
   - **Siguiente paso:** el usuario decide si autoriza E3b. Si pasa: commit de la evidencia (tras revisar secretos) y decisión de fusión
     con main. Si falla: conservar la evidencia y diagnosticar antes de corregir o repetir.

   **E3b aprobado con r7 (2026-11-06)** (`.../integracion/validacion_e3b/RESULTADO.md`): ejecución única autorizada, 7/7, 28,5 s, 8 intentos,
   sin reparación, 0,0839 USD; acumulado ≈ 14,10 USD. Una ejecución es una señal, no una tasa. El usuario terminó las muestras manuales de
   la interfaz; `servidor_capturas.log` se conserva, fuera de Git.
   - **M2 NO se ha implementado** y **no hay fusión con main**: la decide el usuario. Estado: `.../revision_18/CIERRE.md` §0.
   - **Siguiente paso:** decidir la fusión y definir la batería de mediciones del TFM.

   **Cierre previo a las mediciones (2026-11-08), rama `cierre/pre-mediciones`, sin push ni fusión; `prototipo-r18-r7` intacta:** hechos y probados sin llamadas Q4, arranque reproducible
   (`LLM_PROFILE`, `[LLM CONFIG]`), D14, sesión SQL en UTC con instante y día actual de la misma transacción, y bloqueo de síntesis solo para `contradiccion_valor` y `contradiccion_etiqueta`.
   `referencia_r8` preparada. **Sin revalidación con LLM.** M2 sigue fuera.
   **Arnés `revalidacion_r8` preparado y congelado, sin ejecutar** (`.../cierre_pre_mediciones/revalidacion_r8/PREPARACION.md`): 4 fases, máx. 9 peticiones, 135 intentos y 5,00 USD globales, reintentos del SDK incluidos.
   **Ejecución única de r8 (2026-11-08): no pasa, detenida en T1** (`.../revalidacion_r8/RESULTADO.md`). E3b, C5a y C5b pasan; 4 peticiones, 30 intentos, 0,2586 USD; acumulado ≈ 14,36 USD. T1: fallo del prototipo, porque un recuento
   simple exige `structured_query`, que no admite un límite relativo a «hoy»; no inventó valores. **T2 y E6 sin ejecutar: r8 no está revalidada.** No repetir sin nueva autorización.
   **`referencia_r9` preparada (2026-11-08), sin ejecutar:** tipo estructurado `before_current_day`, solo para «antes de hoy». Revalidación `.../revalidacion_r9/PREPARACION.md`: T1, T2 y E6 × 3; máx. 5 peticiones, 90 intentos y 5,00 USD.
   **Ejecución única de r9 (2026-11-08): pasa** (`.../revalidacion_r9/RESULTADO.md`). T1 y T2 con el tipo estructurado y E6 × 3 (74-86 s, sin reparación, forma `CASE … > INTERVAL`). 5 peticiones, 47 intentos, 0,8199 USD, sin reserva; acumulado ≈ 15,18 USD.
   Sin push ni fusión; `prototipo-r18-r7` intacta.
   **`referencia_r10` preparada (2026-11-08):** solo corrige el texto de «antes de hoy» en «Criterios aplicados»; la evidencia aplicable y las limitaciones están en `.../revision_18/CIERRE.md`.
   **Plan consolidado (2026-11-08)** (`.../cierre_pre_mediciones/PLAN_CIERRE_ALCANCE.md`): A periodos, B M2 con comparación contemporánea e intercalada, instalación aislada al final. **Cambio A implementado sin llamadas** en la rama `alcance/temporal` (`referencia_r11`); r10 queda como punto de control en `48f9ca6`.
   **Validación real de r11 (2026-11-08): no pasa, detenida en P2** (`.../validacion_periodos/RESULTADO.md`). P1 pasa; 2 peticiones, 16 intentos, 0,1698 USD; acumulado ≈ 15,35 USD. Dos defectos: el compilador acepta literales como `yesterday` en columnas temporales, y la corrección del estado perdió el criterio temporal.
   **`referencia_r12`: ejecución única autorizada, no pasa (2026-11-08):** P1 a P6 pasan; P7 falla de forma controlada, sin SQL ni datos publicados; P8 sin ejecutar. 10 peticiones, 58 intentos, 0,44 USD. Defecto D3: la falta de clave propia del periodo se detecta después de la fase que admite la corrección (`.../validacion_periodos_r12/RESULTADO.md`).
   **`referencia_r13`: ejecución única autorizada (2026-11-08):** P1 a P7 pasan, incluido el listado P7. P8 no pasa porque el criterio del arnés (`status = OPEN`, 16) contradice el registro ('Casos abiertos' incluye OPEN e IN_PROGRESS, 32); «hoy» se trató como estado actual. 11 peticiones, 67 intentos, 0,53 USD. La corrección de D3 no se activó en real (`.../validacion_periodos_r13/RESULTADO.md`).
   **`referencia_r14` preparada (2026-11-08), sin ejecutar:** revisión conjunta del flujo temporal, defectos D4 a D9 corregidos y referencia de P8 corregida conforme al registro (32); regresión 1536/1499/37/0 y mutantes 29/29. P1 a P7: ejecución real de r13 más reproducción offline en r14, no ejecución real de r14. Preparación única: `.../validacion_periodos_r14/PREPARACION.md`.
   **P8 sobre `referencia_r14`: ejecución única autorizada, no pasa (2026-11-08):** sin SQL ni recuento; 1 petición, 6 intentos, 0,08 USD. Defecto D10: con lectura de estado, una clave de solo periodo queda como criterio obligatorio sin representación (`.../validacion_periodos_r14/RESULTADO.md`).
   **`referencia_r15` preparada (2026-11-08), sin ejecutar:** D10 corregido en `resolve` con la corrección única y salida de aclaración; regresión 1559/1522/37/0 y mutantes 42/42. P1 a P7: ejecución real de r13 más reproducción offline en r15. Preparación: `.../validacion_periodos_r15/PREPARACION.md`.
   **P8 sobre `referencia_r15`: ejecución única autorizada, pasa (2026-11-08):** D10 se activó y la corrección única quitó la clave; sin aclaración; 32 casos, sin filtro de fecha; 1 petición, 8 intentos, 0,09 USD (`.../validacion_periodos_r15/RESULTADO.md`). P1 a P7 no son ejecución real de r15.
   **M2 cerrado sin integrar (2026-11-09)** en la rama `mejora/m2-b` (`.../latencia_e6/CIERRE_M2.md`, commit `a7bcabc`). Esta base (`9f92a69`, `referencia_r15`) conserva el revisor original.
   **Instalación aislada desde cero (2026-11-09), sin llamadas de pago:** dependencias, esquema, datos, regresión 1559/0, arranque del backend y build del frontend reproducidos; datos idénticos a los validados. Sin Confluence, reglas documentales ni Monday, así que E6 no se puede ejecutar ahí (`.../cierre_pre_mediciones/instalacion_aislada/RESULTADO.md`).
   **Evaluador de E6 por nombre de columna portado a la base (2026-11-09):** commit `f48a8fb`, backend idéntico a `9f92a69`; regresión 1559/0, mutantes 18/18 y contraste de los SQL guardados de ambos brazos en la base aislada (`.../integracion/evaluador_e6/RESULTADO.md`).
   **Batería congelada (2026-11-11), no ejecutada:** commit `f10781d` (backend idéntico a `9f92a69`), bloques A y B, 3 rondas, límite de 5,50 USD. E3b y E6 se evalúan por nombre de columna y E6 exige la asociación agente-recuento. El ejecutor está probado offline con salidas reales grabadas: 28 pruebas y 22/22 mutantes. Congelación en `.../bateria_mediciones/congelado/indice.json`; plan y límites en `BATERIA.md`.
   **Batería ejecutada (2026-11-11, una vez, 3,30 USD):** 45 de 51 éxitos (39 directos y 6 tras aclaración), 6 fallos, 0 errores del evaluador y 0 no ejecutados. P7 da 0/3; P3b, P6 y P8 fallan una vez cada uno, en R3. Ninguna respuesta publicada contiene datos erróneos. Diagnóstico en `.../bateria_mediciones/RESULTADO.md`.
   **Correcciones de los seis fallos (2026-11-11), rama `correccion/bateria`:** `referencia_r16` (8 ficheros del backend). Reproducción con las salidas grabadas en `verificar_bateria_fallos.py` (nueva hoja, 1594/0); registro en `.../cierre_pre_mediciones/correccion_bateria/RESULTADO.md`. Ninguna está validada con el LLM real.
   **Revisión de las excepciones (2026-11-11):**
   - La autodependencia se sigue rechazando; los pasos previos llegan al planificador como `previous_turn_step`.
   - `request_kind` en el plan de salida.
   - La vuelta a la vía estructurada conserva todos los criterios.
   - Mutantes: 29/30 en `f64f3a7` y 37/37 en `838c170`. Cadena 1609/0.
   **Revalidación congelada, no ejecutada:** `.../bateria_revalidacion/congelado/indice.json` sobre `8880be2` (la de `e4cb625` se conserva aparte). Mismos casos, criterios, rondas y límites (5,50 USD, 75 peticiones, 600 intentos).
   **Revalidación ejecutada (2026-11-11), incompleta:** se detuvo en R1, en C2, por `429 insufficient_quota` (sin saldo en OpenAI). Gasto real: 0,86 USD. En R1: 11 éxitos (8 directos y 3 tras aclaración; la primera versión decía 9 directos por error); fallan P1 (el revisor del estado rechaza con un motivo que dice que no hay defecto) y P7 (cita no literal en el plan de salida). Detalle en `.../bateria_revalidacion/RESULTADO.md`.
   **P1 y P7 corregidos offline (2026-11-11), `referencia_r17`:**
   - P1: revisor del estado con `criterion_checks` y `defects` tipados.
   - P7: citas del plan de salida por tramo de palabras (`request_span`).
   - Cadena 1629/0 y mutantes 15/15. Registro en `.../cierre_pre_mediciones/correccion_revalidacion/RESULTADO.md`.
   **Segunda revalidación congelada, no ejecutada:** `.../bateria_revalidacion_2/congelado/indice.json` sobre `2ea8102`. Mismos límites; requiere saldo en OpenAI.
   **Segunda revalidación ejecutada (2026-11-11), completa:** 47/51 (42 directos y 5 tras aclaración), 3,06 USD, sin paradas. P7 3/3 (antes 0/3) y P3b 3/3. Fallan P6 R1 y R3 (autodependencia del planificador, rechazada), P1 R2 (juicio erróneo del revisor del estado sobre el periodo) y P8 R3 (D10 eliminó la key `status` entera; el revisor lo detectó). E6 3/3, con una reparación en R2. Detalle en `.../bateria_revalidacion_2/RESULTADO.md`.
   **P1, P8 y P6 corregidos offline (2026-11-11/12), `referencia_r18`:**
   - P1: periodo acreditado para el revisor del estado.
   - P8: D10 con keys mixtas y guarda.
   - P6: corrección única de identidad del plan, como máximo una llamada.
   - Cadena 1653/0 y mutantes 17/17. Registro en `.../correccion_revalidacion_2/RESULTADO.md`.
   **Tercera revalidación congelada, no ejecutada:** `.../bateria_revalidacion_3/congelado/indice.json` sobre `874d910`.
   **Guarda de dependencias válidas (2026-11-12), `referencia_r19`:**
   - La corrección del plan solo se intenta ante autodependencias y conserva exactamente las dependencias válidas por el paso al que apuntan.
   - Las referencias inexistentes o posteriores siguen bloqueando.
   - Cadena 1669/0 y mutantes 16/16.
   **Tercera revalidación congelada, no ejecutada:** sobre `90197e7` (registrada en `be9a949`); la de `874d910` se conserva en `congelado_874d910/`.
   **Tercera revalidación ejecutada (2026-11-12), completa:** 50/51 (44 directos y 6 tras aclaración), 3,59 USD.
   - P1, P3b, P6, P7 y P8 en 3/3.
   - Único fallo: E6 en R1, por la limitación documental conocida (comparación con un CASE de objetivos; `null_propagation` unknown).
   - La corrección del planificador no se activó.
   - Detalle en `.../bateria_revalidacion_3/RESULTADO.md`.
   **E6 R1, diagnóstico y corrección offline (`referencia_r20`, 2026-11-12):**
   - Falso rechazo: el SQL original y el reparado coinciden con la referencia v6 (matriz 30/30, complementos 7/7, E2 15/15).
   - Corrección: `null_propagation` acepta como operando comparado un CASE cerrado de constantes; prompts y decisiones sin cambios.
   - Regresión: 1687 pruebas, 37 omitidas, 0 fallos.
   - Detalle y propuesta de revalidación (E6 × 6 y E3b × 1, límite 3,50 USD): `.../diagnostico_e6_reval3/RESULTADO.md`.
   - La corrección del planificador sigue sin validar en real (no se activó).
   - Mutantes: 15/16, más 1 equivalente documentado. Revalidación congelada sobre `b73f7b6` (`bateria_revalidacion_e6/`).
   **Revalidación E6 ejecutada (2026-11-12): 7/7** (E3b 1/1 y E6 6/6, sin reparaciones), 1,44 USD, 68 intentos.
   - **La forma afectada no apareció** (3 booleanas con OR y 3 `CASE … > INTERVAL`): la comprobación de r20 no se activó y queda **sin validar en real**.
   - Detalle en `.../bateria_revalidacion_e6/RESULTADO.md`.
   **Cierre del alcance aprobado (2026-11-12):** `revision_18/CIERRE_ALCANCE.md`. Versión final `referencia_r20`, con la evidencia separada por versión.
   - El commit final del cierre se fusiona por avance rápido en `main` y se etiqueta como `prototipo-r18-r20` (anotada); `prototipo-r18-r7` se conserva.
   - Solo se publican `main` y esa etiqueta en origin; las demás ramas quedan locales.
   **Siguiente paso:** mediciones del TFM con `prototipo-r18-r20`, arrancando con las 8 variables validadas y `verificar_arranque.py`.

## Reglas de trabajo vigentes

- **Secretos:** no leer, inspeccionar ni modificar `.env`, ni mostrar
  secretos.
- **Llamadas:** sin llamadas reales ni de pago sin autorización expresa. Una
  sola ejecución por caso y sin repetir automáticamente.
- **Datos:** no ejecutar seeds, migraciones, sincronizaciones ni
  `docker compose down -v`.
- **Puertos:** no tocar el uvicorn del usuario en el puerto 8000; las rondas
  reales usan el 8001.
- **Validación:** no relajar validaciones. Los casos concretos solo van en las
  pruebas, nunca en el código ni en los prompts. Cada ajuste de un fixture se
  justifica.
- **Inventario:** un punto solo se marca "validado en real" con evidencia de
  una ejecución real; los fallos inyectados en pruebas no cuentan.
