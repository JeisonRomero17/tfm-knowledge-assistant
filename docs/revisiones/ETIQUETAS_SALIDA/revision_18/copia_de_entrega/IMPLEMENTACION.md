# Revisión 18: etapas 1-5 implementadas en una copia aislada (sin llamadas de pago; E1-E4 sin autorizar)

## Aislamiento y restauración

- **Copia aislada:** `llm_benchmark/prototype_r18/`, hermana de `prototype/` (usa el mismo `..\.venv`).
  - El árbol activo, donde corre el uvicorn del usuario con `--reload`, no se ha modificado salvo la
    documentación de `docs/revisiones/ETIQUETAS_SALIDA/revision_18/`.
  - No se ha tocado la base de datos activa ni se ha resincronizado Confluence.
- **Punto de restauración:** `revision_18/estado/estado_previo_revision_18.zip` (344 archivos) y
  `MANIFEST.sha256` (contenido con LF). Diff exacto: `herramientas/copia_aislada.py diff ../prototype_r18`.
- **Instalador y migración preparados, no ejecutados:**
  - `scripts/create_documentary_rules_tables.py`: idempotente; si una tabla es incompatible, informa y
    sale con código 2 sin DDL;
  - `scripts/backfill_page_structure.py`: simulación por defecto; `--aplicar` escribe la estructura de las
    páginas ya sincronizadas sin regenerar fragmentos ni embeddings y omite las de versión remota distinta.
- **Orden de despliegue:**
  1. instalador;
  2. migración con `--aplicar`;
  3. código.

  Sin estructura guardada, una consulta documental falla de forma controlada
  (`documentary_structure_unavailable`), no acepta.

## Qué se ha implementado

1. **Estructura de página** (`confluence_structure_service.py`, determinista).
   - Bloques: encabezados, títulos (párrafo en negrita), párrafos con etiqueta en negrita y su alcance,
     listas `ul`/`ol` anidadas con su frase introductoria, y filas de tabla con sus columnas.
   - Ids estables y contexto calculado del árbol.
   - Se guarda en la transacción de los fragmentos (`sync_page`) y se borra con la página (`delete_page`).
   - En la v6, la lista de fechas inconsistentes sale con **tres** elementos y «negativo:» dentro del
     primero.
2. **Extracción automática** (`documentary_rule_service.py`).
   - **Formato cerrado:** obligation, prohibition, exception (`exception_of`), set_assertion (exhaustive o
     non_substitution, `about`), informative, más `applies_when`, `refers_to` y `unresolved_references`
     (citas literales) y `ambiguous`.
   - **Validación determinista:** cobertura sin duplicados, contigüidad, destinos existentes, tipos de
     destino y citas literales. Las relaciones pueden apuntar a cualquier sección de la página (precisión 2).
     Una remisión fuera de la página se informa como limitación.
   - Una corrección; si persiste, `DocumentaryExtractionError`.
   - **Caché** con clave (página, versión, sha256 del HTML, sha256 del contrato, modelo).
   - Una versión o un contenido nuevos no reutilizan reglas, y la sincronización retira las de otras
     versiones.
3. **Comprobación por regla** (`documentary_rule_check_service.py`).
   - Una llamada por candidato y una propiedad obligatoria por regla.
   - Las afirmaciones de exhaustividad tienen su propia pregunta (`extra_exclusions`).
   - **Decisión determinista:** una negación es defecto del SQL solo con código resoluble y motivo; los
     demás defectos son revisión no concluyente.
   - **Precisión 4:** un `found` que solo cita un filtro del usuario (el código de un criterio de usuario
     acreditado), un caso del propio conjunto u otra regla documental implementada es un defecto de la
     revisión, nunca un defecto del SQL.
   - **Sustituye** la parte documental de `validate_sql_operation`. La revisión de la operación ya no recibe
     fragmentos, documentación ni la revisión de predicados.
   - **Se conserva** la comprobación determinista de la aplicabilidad de la revisión de predicados contra el
     SQL (`_prior_applicability_errors`, mismos mensajes).
   - Las ayudas de lectura del contrato anterior (contigüidad de `code`, `positive_filter`,
     `null_propagation`, `temporal_context`, `row_filters`) pasan a `CHECK_PROMPT`.
4. **Fallos controlados.**
   - Tipos: `documentary_structure_unavailable`, `documentary_version_mismatch`,
     `documentary_extraction_failed` y `documentary_ambiguity` (solo si una regla ambigua afecta a la
     consulta; si la comprobación la declara no aplicable, no bloquea).
   - `SQLService` no repara estos fallos y el orquestador los clasifica sin aceptar.
5. **Modelos configurables** (`core/llm_config.py`).
   - Variables: `DOCUMENTARY_EXTRACTION_MODEL`/`_EFFORT` y `DOCUMENTARY_CHECK_MODEL`/`_EFFORT`.
   - Por defecto, el modelo de producción y sin `reasoning`.

**Retirado de producción:** `DocumentaryRuleCheck`, `DocumentaryEvidence`, `APPLICABILITY_COLUMNS`,
`_documentary_rule_errors`, `UnitDecision`, `unit_checklist_model`, `unit_decisions`, `uncovered_units`,
`_covered_spans` y `_inside`, y el campo `documentary_rule_checks` de la operación. Se conservan
`overlapping_units` y `fragment_overlap`, que siguen usando las herramientas de evaluación.

## R29 en el nuevo diseño

- **En la extracción:** «Esta lista es exhaustiva…» debe salir como `set_assertion`/`exhaustive` sobre la
  lista. El evaluador E1 lo exige y falla si sale como obligación o sobre otra lista.
- **En la comprobación:** omitir un caso es `not_implemented` del caso; solo una exclusión temporal de más,
  con código propio, viola la exhaustividad. Pruebas en `ReglasExhaustivenessTests`.
- **El experimento con Sol sigue fallido según sus criterios:** el contrato nuevo pregunta otra cosa, así
  que no se compara ni se reinterpreta.

## Pruebas (sin red)

- **Regresión de partida en la copia:** 1160/1160.
- **Tras la revisión 18:** 1204 pruebas, tanto desde la hoja (`verificar_reglas_automaticas.py`) como con
  cada clase una vez (`run_all_verificar`). **Aprobadas 1167, omitidas 37 (las archivadas), fallidas 0.**
- **Correspondencia** (`CORRESPONDENCIA_PRUEBAS.md` y `.json`, generada con
  `herramientas/correspondencia_pruebas.py`): de las 1160 anteriores, 1095 iguales, 28 migradas (cambio
  visible), 37 archivadas (motivo y sustituta) y 0 retiradas. 44 nuevas.
  - **Las archivadas** solo probaban el contrato retirado: esquema por unidad, modos declarados por la
    operación sin revisión de predicados, comprobaciones duplicadas (imposibles con el formato cerrado),
    cobertura posicional entre fragmentos y el registro `[SQL DOCUMENTARY CONDITIONS]`.
  - Siguen en su suite como `skip` con el motivo; nada se ha borrado.
- **Migración M18** (`soporte_citas_sql.py`, solo pruebas).
  - Las suites anteriores reciben una pseudoestructura por página a partir de los fragmentos: las copias se
    agrupan por posición (`overlapping_units`), no por texto igual.
  - Cada unidad es una regla, sin LLM.
  - La comprobación se responde con la misma respuesta simulada de la operación que antes llevaba la parte
    documental, convertida conservando sus errores. El número de llamadas de esas suites no cambia.
  - La llamada real de comprobación (formato, instrucciones, modelo) se prueba en la hoja nueva.
- **Controles negativos (`herramientas/mutantes18.py`): 21/21 detectados por su prueba.**
  - Primera ejecución (`mutantes18_resultado.txt`): 18/21. No detectados por su prueba:
    - `listas_aplanadas`: lo detectaba un fallo de importación de la suite entera, porque el fixture de
      la extracción se construía al importar;
    - `caso_del_conjunto_como_exclusion`: la prueba solo comprobaba el prefijo «Exhaustividad:»;
    - `M18_menos_restrictivo`: ninguna prueba tenía copias solapadas con decisiones distintas.
  - Las tres eran carencias de las pruebas, no de producción. Se corrigieron: fixture perezoso, prueba con
    el mensaje específico de cada explicación y prueba M18 con copias en conflicto.
  - Reejecución de esos tres (`mutantes18_reejecucion.txt`): 3/3.

## Limitaciones

- **Nada de esto está validado con el LLM real.** E1-E4 no están autorizados y E6 sigue pendiente.
- **La validación determinista de la extracción no prueba su significado.** Omisiones, aplicabilidad,
  excepciones y relaciones equivocadas solo las mide el evaluador E1 frente a una referencia, y esa
  referencia solo existe para la v6.
- **Una referencia SQL resoluble prueba procedencia, no soporte** (C6). La guarda de exhaustividad solo
  reconoce filtros del usuario acreditados por la revisión de criterios y código citado por reglas
  implementadas.
- **La aclaración puntual al usuario no está implementada:** una ambigüedad que afecta a la consulta se
  informa como «no se puede responder» con la cita.
- **Estructura:** las macros de Confluence y los adjuntos no se estructuran (se tratan como párrafos). Una
  etiqueta en negrita abre una subsección hasta la siguiente etiqueta, título o encabezado, que es una
  convención y no una garantía.
- **Dependencia de la ingesta:** sin la migración o una resincronización, las consultas documentales fallan
  de forma controlada.
- **Herramientas de experimentos anteriores** (`revision_15/herramientas/diagnostico_rechazos.py`,
  `revision_16/piloto/piloto.py`): usan el contrato retirado; quedan como historia.
- **M18 en las suites anteriores:** responde la comprobación con la respuesta de la operación, así que esas
  suites ya no prueban la llamada de comprobación (la prueba la hoja nueva).
- **Prueba de `sync_page`:** comprueba por estructura (AST) que la estructura se guarda entre
  `replace_page_chunks` y `mark_sync_success`; no ejecuta una sincronización.
- **Coste por consulta documental:** una llamada más por candidato (la comprobación) y una extracción por
  versión de página (en caché).

## Corrección del esquema de salida (aplicada)

- **Qué cambia:** cada propiedad de regla (`R1`…) de la comprobación ya no lleva descripción propia y
  referencia la única definición de la decisión (`{"$ref": "#/$defs/RuleDecision"}`). Igual con la
  afirmación de exhaustividad (`ExtraExclusions`). La instrucción «cada propiedad es el id de una regla de
  rules» figura una sola vez.
- **Lo que no cambia:** el contrato (todas las reglas obligatorias, campos, tipos, estados,
  `additionalProperties: false`) y la decisión determinista.
- **Medido en la petición del SQL 1 con las 37 reglas de la v6:**

| | Antes | Después |
|---|---|---|
| Esquema estricto de salida | 78 316 caracteres (75 copias de la descripción del estado) | **7 764 caracteres (1 copia)**, −90 % |
| Cota de entrada (bytes + 2 000) | 118 180 | 44 863 |
| Tokens de entrada estimados | ≈ 36 k | ≈ 13 k |
| Peor caso por comprobación (Sol, 32 k de salida) | 0,91 USD | **0,54 USD** |
| Esperado por comprobación | 0,15-0,33 USD | **0,11-0,22 USD** |

- **Prueba nueva** (`test_one_shared_decision_definition_with_the_same_contract`): una sola copia, cada
  propiedad es una referencia, los ids coinciden con las reglas del payload, el contrato no cambia y una
  decisión que falta sigue rechazándose.
- **Regresión:** 1205 pruebas (1168 aprobadas, 37 omitidas archivadas, 0 fallidas).

## Presupuestos actualizados (no autorizados)

Tarifas del 2026-10-31. Con gpt-6.1-sol, la entrada no leída de la caché se imputa a 5,00 USD/M (cota). El
modelo no cambia.

| Fase | Llamadas máx. | Esperado | Cota dura |
|---|---|---|---|
| E1 extracción | 36 | 1,0-6,2 USD | **7,00 USD** |
| E2 comprobación (13 SQL × 3 + hasta 6 extracciones) | 45 | 4,5-9,6 USD | 10,00 USD |
| E3 flujo completo | ≈ 30 | 0,5-1,7 USD | 2,50 USD |
| E4 regresión real | ≈ 40 | 0,4-1,0 USD | 1,50 USD |
| **Total** | ≈ 151 | | **21,00 USD** |

## E1 listo para autorizar (E2-E4 sin autorización)

**Arnés:** `revision_18/e1/comprobar_extraccion.py`; pruebas sin red `e1/prueba_e1_offline.py` (16/16) y
controles negativos 9/9.

**Entradas (6):**
- 524330 v6: HTML original registrado.
- Tres variantes locales (`evaluacion/variantes/`, con sha256): **umbral** (HIGH de 8 a 10 horas), **caso
  retirado** (el cierre posterior al instante de referencia) y **excepción** (subsección final cuya
  excepción remite a otra subsección).
- 98518 v3 y 524322 v2: su HTML se descarga en la congelación con el conector de producción (lectura, sin
  coste) y se fija con su sha256. El arnés se niega si la versión remota no es la de la referencia o si algún
  texto de la referencia no está en la página.

**Referencias** (`evaluacion/referencia_e1_*.json`): datos de evaluación que no entran en las peticiones
(comprobado en las pruebas) ni en producción. Comprueban significado, no solo cobertura:
- omisiones de normas;
- reglas inventadas a partir de descripciones, alcances, listas de estados o etiquetas sueltas;
- tipos permitidos;
- afirmaciones sobre el conjunto con sus miembros y los que no deben estar;
- excepciones y su regla;
- condiciones de aplicación;
- valores asociados (HIGH con 10 horas);
- casos retirados que no deben reaparecer.

Cada referencia acepta una extracción correcta y rechaza los errores de significado que la validación
determinista acepta (pruebas `E1ReferenceTests`). Las referencias de 98518 y 524322 se escribieron desde el
texto de sus fragmentos; su aplicabilidad se comprueba en la congelación con el HTML real.

**Modelo:** gpt-6.1-sol, esfuerzo medium (el del experimento anterior), `max_output_tokens` 32 000 con el
razonamiento incluido, `max_retries=0` y tiempo máximo de 300 s por llamada.

**Criterio:**
- **Por extracción:** pasa si la validación determinista la acepta (con a lo sumo una corrección) y el
  evaluador no encuentra ningún error frente a su referencia.
- **E1:** pasa con 18 de 18 (6 entradas × 3 repeticiones independientes, sin caché).
- Sin elegir el mejor intento ni usar mayoría.

**Parada:**
- La ronda 1 (las 6 entradas) se completa.
- Si alguna extracción de la ronda 1 no pasa, E1 se detiene al terminarla.
- En las rondas 2 y 3, se detiene en la primera extracción que no pasa.
- Un límite de llamadas o de presupuesto detiene en el acto.
- Todo lo no ejecutado queda registrado.

**Límites que el arnés hace cumplir:**

| Concepto | Valor |
|---|---|
| Llamadas de pago | máximo **36** (18 extracciones; cada una con hasta 1 corrección) |
| Peor caso por llamada | 0,36-0,40 USD (cota de entrada 8,9-16,8 k bytes; 32 k de salida) |
| Esperado por llamada | 0,05-0,17 USD |
| Esperado total | ≈ 1,0-3,1 USD con 18 llamadas; ≈ 2,0-6,2 USD con 36 |
| **Presupuesto (cota dura)** | **7,00 USD**: no se llama si gasto + peor caso de la llamada > 7,00 |
| Llamada fallida tras enviarse | se imputa su peor caso |
| Llamadas sin coste | 2 descargas de páginas (congelación) y una consulta de disponibilidad del modelo |
| Latencia | ≤ 300 s por llamada; esperada ≈ 30-60 s, ≈ 9-36 min en total |

**Uso (requiere autorización expresa, en la copia aislada):**
`..\.venv\Scripts\python.exe -X utf8 -I docs
evisiones\ETIQUETAS_SALIDA
`..\.venv\Scripts\python.exe -X utf8 -I docs
evisiones\ETIQUETAS_SALIDA
`..\.venv\Scripts\python.exe -X utf8 -I docs\revisiones\ETIQUETAS_SALIDA\revision_18\e1\comprobar_extraccion.py congelar --autorizado <dir_congelado>`
y después
`... ejecutar --autorizado <dir_salida> <dir_congelado>`.
