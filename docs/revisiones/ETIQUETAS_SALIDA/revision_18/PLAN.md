# Revisión 18 (plan, NO implementado): reglas documentales extraídas automáticamente desde Confluence

Estado: propuesta para decidir la implementación. Sin llamadas de pago y sin cambios de producción.

Antecedentes que no cambian:
- **Experimento con gpt-6.1-sol: fallido según sus criterios** (revision_17 §26). En el SQL 2 negó R29
  («Esta lista es exhaustiva…») por la omisión de un caso de la lista. Ese resultado no se reclasifica.
- **La lista manual de 36 reglas** (`revision_17/brazo_b/reglas_sla_v6.json`) solo sirve como referencia
  de evaluación. No define cómo hay que dividir las reglas ni se usa en producción.

## 1. Requisitos

- **Autonomía:** las reglas se obtienen automáticamente desde Confluence. No hay listas preparadas ni
  aprobadas a mano, ni casos específicos de Cobalto o de ninguna página en el código ni en los prompts.
- **Responsabilidades:** el responsable de una regla de negocio la cambia en Confluence; el programa la
  extrae y la interpreta.
- **Excepciones justificadas:** pedir una aclaración puntual o declarar que no se puede responder solo
  ante documentación realmente ambigua o insuficiente, con el motivo y la cita. No es el flujo habitual.
- **Lo que debe conservar cada regla:** su estructura (secciones, listas y elementos, tablas, frases
  introductorias y etiquetas en negrita), su contexto y su procedencia (página, versión, hash, posición).
- **Tipos que se distinguen:** obligaciones, excepciones y afirmaciones sobre el conjunto de reglas
  (exhaustividad, no sustitución).
- **Revisión sencilla por regla**, con el modelo configurable.
- **Invalidación automática** cuando cambie la documentación.
- **Sin otra capa** sobre el validador actual: el diseño sustituye la parte documental, no se le suma.

## 2. Diseño

### 2.1 Estructura de la página (determinista, sin LLM), en la ingesta

- **Dónde se pierde hoy:** `confluence_normalizer.normalize_confluence_storage` conserva tablas y
  encabezados, pero aplana listas y etiquetas en negrita con `soup.get_text(" ")`. El original de la v6
  tiene una lista de tres elementos y el sistema recibe texto plano.
- **Nuevo `structure_from_storage(storage)`**, junto al normalizador actual, que no cambia para no alterar
  los fragmentos de la RAG. Produce un árbol de bloques con identificadores estables:
  - **tipos de bloque:** encabezado (`h1`-`h6`), párrafo, etiqueta inicial en negrita de un párrafo
    (`<p><strong>X.</strong> …`, rasgo genérico de HTML, no de Cobalto), lista (`ul`/`ol`) con sus
    elementos y su anidamiento, y fila de tabla con sus encabezados de columna;
  - **unidades:** frases dentro de cada bloque, con la misma segmentación que `units()` de
    `documentary_reference_service`;
  - **datos de cada unidad:** identificador `b<ruta>.u<n>`, texto literal y posición en el texto canónico
    de la página.
- **El contexto se calcula del árbol, sin LLM:** la cadena de encabezados, la etiqueta en negrita, la
  frase introductoria de una lista (el párrafo inmediatamente anterior) y el texto del elemento padre en
  listas anidadas.
- **Efecto en la v6:** «el tiempo transcurrido calculado es negativo:» queda dentro del primer elemento
  de la lista, como en el HTML. La lectura L1 sale de la estructura, no de una decisión manual.
- **Almacenamiento:** `sync_page` guarda la estructura en la misma transacción que los fragmentos
  (`replace_page_chunks`), en `assistant_config.confluence_page_structure`, con la clave `(page_id,
  version, storage_sha256)`. `delete_page` la borra. El script de creación es idempotente, como el de
  `conversation_turns`.

### 2.2 Extracción de reglas (LLM, una vez por versión de página, con caché)

- **Cuándo:** al validar un SQL con un criterio `origin=documentation`. Las páginas relevantes son las de
  la evidencia RAG que ya exige el estado (fragmentos con `page_id` y `version`). La extracción trabaja
  sobre la **estructura de la página entera**, no sobre fragmentos solapados, así que las copias por
  solape desaparecen por construcción.
- **Contrato cerrado de salida** (`documentary_rule_service`): una lista de reglas, cada una con:
  - `units`: identificadores de unidades de la estructura, contiguos dentro de un bloque o de un mismo
    elemento de lista;
  - `kind`, uno de:
    - `obligation`: el SQL debe cumplir algo;
    - `prohibition`: no debe hacer algo;
    - `exception`: matiza otra regla y lleva `exception_of`;
    - `set_assertion`: una afirmación sobre un conjunto de reglas, con `assertion` (`exhaustive` o
      `non_substitution`) y `about` (el bloque de lista o las reglas a las que se refiere);
    - `informative`: definición, descripción o meta-información sin condición propia.
  - `applies_when`: citas literales, dentro de sus unidades o de su contexto, de las condiciones de
    aplicación (p. ej. «Para casos cerrados ( CLOSED )»), sin parafrasear.
- **Validación determinista** (con una sola corrección; si persiste, el paso falla de forma controlada:
  «no se pudieron extraer reglas verificables», nunca una aceptación):
  - las unidades existen;
  - cada unidad de las secciones enviadas está en exactamente una regla, incluidas las `informative`
    (cobertura completa, sin duplicados);
  - `exception_of` apunta a una regla de la misma sección;
  - `about` de una `set_assertion` apunta a una lista o a reglas de la misma sección;
  - las citas de `applies_when` son literales (`literal_quote_service`, modo DOCUMENT);
  - el texto y el contexto los reconstruye el backend; el modelo no los copia.
- **Ambigüedad:** la extracción puede marcar una regla `ambiguous` con su motivo y la cita. Una regla
  ambigua que afecte al cálculo produce una aclaración o «no se puede responder», con esa cita. Es la
  excepción justificada; la evaluación mide cuántas veces ocurre.
- **Caché e invalidación:** `assistant_config.documentary_rules`, con la clave `(page_id, version,
  storage_sha256, sha256 del contrato de extracción, modelo)`. Una página nueva, con otra versión u otro
  hash no reutiliza reglas antiguas. Si la versión del fragmento RAG no coincide con la de la estructura
  (sincronización a medias), no se valida con reglas de otra versión: se informa del desfase.
  `delete_page` borra las reglas.

### 2.3 Comprobación por regla (sustituye la revisión documental unidad a unidad)

- **Una llamada por SQL candidato** con las reglas `obligation`, `prohibition` y `exception` de las páginas
  relevantes: id, texto, contexto y procedencia. También van el SQL numerado, `verified_facts` y la
  pregunta con sus criterios.
- **Formato cerrado:** una propiedad obligatoria por id (como en el brazo B). Cada decisión es
  `implemented`, `not_implemented`, `not_applicable` o `undetermined`, con `sql_lines` y `reason`.
- **Las afirmaciones sobre el conjunto no se comprueban como si fueran obligaciones.** Cada
  `set_assertion` recibe su propia pregunta tipada:
  - `exhaustive` → `extra_exclusions`: «¿trata el SQL como inconsistente o excluye algún caso por un motivo
    temporal que no está en la lista?». Respuestas: `none`, `found` (con `sql_lines` del código que excluye
    y el motivo no listado) o `undetermined`.
  - `non_substitution` → no genera pregunta. Hace que las reglas sobre las que afirma algo sigan
    comprobándose. La regla que afirma `non_substitution` y las reglas a las que se refiere quedan
    registradas.
- **Decisión determinista** (como `decide()` del brazo B):
  - es defecto del SQL una negación vinculada (referencias resolubles y motivo) o `extra_exclusions=found`
    vinculado;
  - son defectos de la revisión (no concluyentes) las referencias no resolubles, un `undetermined` o
    `found` sin evidencia;
  - una revisión no concluyente nunca es una aceptación;
  - la limitación C6 sigue: una referencia resoluble prueba procedencia, no soporte.
- **Modelos configurables:** `backend/app/core/llm_config.py` lee `DOCUMENTARY_EXTRACTION_MODEL`,
  `DOCUMENTARY_CHECK_MODEL` y sus esfuerzos desde el entorno del proceso, con valores por defecto. El
  planificador, la generación y la síntesis siguen con su modelo actual. Sin cambiar de proveedor ni de
  SDK.

### 2.4 Cómo se conserva y se comprueba el significado de R29

- **En la extracción:** «Esta lista es exhaustiva para las inconsistencias temporales de este cálculo»
  debe salir como `set_assertion` / `exhaustive` cuyo `about` es la lista de fechas inconsistentes. No es
  una obligación implementable. La evaluación lo exige; no se elimina ni se rebaja.
- **En la comprobación:** la exhaustividad tiene su propia pregunta (`extra_exclusions`). Se separan dos
  cosas que antes iban juntas:
  - omitir un caso de la lista es `not_implemented` del elemento de la lista;
  - excluir algo que no está en la lista viola la exhaustividad.
- **El experimento con Sol sigue fallido.** Su respuesta (R29 negada por una omisión) es un error real con
  el contrato anterior. El nuevo contrato pregunta otra cosa, así que no es comparable: no convierte ese
  resultado en éxito ni lo reinterpreta.
- **Evaluación con dos lados:**
  - SQL 2 (omite un caso): debe ser `not_implemented` del caso y `extra_exclusions=none`; `found` sería
    un motivo falso;
  - un defecto nuevo con una exclusión de más (p. ej. excluir abiertos con `closed_at` informado, contra
    «en un caso abierto la fecha de cierre no interviene…»): debe ser `extra_exclusions=found` con el
    código que la hace;
  - SQL 3: `found` se admite como consecuencia (contraejemplo C5) y no se exige.

### 2.5 Qué se conserva, sustituye y retira

| Conservar | Sustituir | Retirar |
|---|---|---|
| validación determinista de SQL, autorización de tablas, ejecutor de solo lectura, contrato de tamaño, síntesis | revisión documental unidad a unidad dentro de `validate_sql_operation` y de `validate_sql_semantics` → comprobación por regla (§2.3) | `documentary_rule_checks`, `DocumentaryRuleCheck`, `UnitDecision`, `unit_checklist_model`, `unit_decisions` |
| `sql_candidate`, `resolve_sql_refs`, `verified_facts` (orientativos), prueba de identidad Q2, política de orden Q3 | evidencia documental como fragmentos RAG con unidades → reglas sobre la estructura de la página | coherencia de copias solapadas (`overlapping_units` en la revisión), `uncovered_units` y la cobertura por fragmento |
| revisión de criterios del usuario (B1), revisión de la operación para identidad, cardinalidad y salida (sin la parte documental) | comprobaciones de aplicabilidad documental (`mode`, `applicability_columns`, `selection_criterion_keys`) → `applies_when` de cada regla | `_documentary_rule_errors` y sus mensajes |
| RAG y fragmentos para recuperar y citar en la síntesis | modelo fijo en el revisor documental → `llm_config` | migraciones M16/M17 y las pruebas que solo existen para ellas (se archivan como historia en `docs/`) |
| revisión de predicados en la generación y plantilla de reparación con `__formula_N__` | | `valid` del modelo como veredicto en la parte documental: el backend deriva el veredicto |

Neto: la revisión documental pasa de una llamada con unas 150 unidades a la extracción en caché (una
llamada por versión de página) más una llamada de comprobación por candidato. La revisión de la operación
se queda sin la parte documental.

## 3. Archivos afectados

**Producción:**
- **Nuevos:**
  - `backend/app/services/confluence_structure_service.py`: árbol de bloques y contexto;
  - `backend/app/services/documentary_rule_service.py`: extracción, validación, caché e invalidación;
  - `backend/app/services/documentary_rule_check_service.py`: comprobación por regla y decisión;
  - `backend/app/repositories/documentary_rules_repository.py`;
  - `backend/app/core/llm_config.py`;
  - `scripts/create_documentary_rules_tables.py`: idempotente, comprueba la compatibilidad de las tablas.
- **Modificados:**
  - `confluence_sync_service.py` (`sync_page` y `delete_page`);
  - `sql_semantic_validator_service.py`: se elimina la parte documental y se llama a la comprobación por
    regla, sin capa adicional;
  - `documentary_reference_service.py`: se conserva lo que usa la síntesis y se retira el contrato por
    unidades;
  - `sql_service.py` y `orchestrator_service.py`: estado de aclaración o «no se puede responder» por
    ambigüedad documental, y desfase de versión;
  - `CLAUDE.md`, `README.md` y `REANUDACION.md`.
- **Pruebas:**
  - **nueva hoja de la cadena:** `verificar_reglas_automaticas.py`, con estructura, contexto, extracción
    simulada, validación, invalidación, comprobación, decisión y R29;
  - **suites que dependen del contrato por unidades** (18 suites y `soporte_citas_sql.py`, 65 clases):
    `verificar_aplicabilidad_documental`, `cobertura_formulas`, `condiciones_documentales`,
    `contradicciones_operacion`, `esquema_revision_completa`, `etiquetas_salida`, `evidencia_revisor_sla`,
    `hechos_operacion`, `orden_interpretacion`, `piloto_revision16`, `reconstruccion_0d0961024c71`,
    `reparacion_etiqueta_sla`, `reparacion_explicita`, `reparacion_reglas_condicionales`,
    `retiro_ausente_y_prueba_documental`, `retiro_idempotente_revision`, `revision_documental_coherente`
    y `sin_criterios_documentales`;
  - **qué se hace con ellas:** las clases que prueban lo que se conserva (barrera de CASE, referencias SQL,
    hechos, identidad, orden, criterios del usuario) se migran al contrato nuevo; las que solo prueban el
    contrato retirado se archivan, con la lista de cada clase y su motivo en el registro de la revisión 18.
    Ninguna aserción sobre lo conservado se relaja.
- **Herramientas de evaluación** (no son producción): `docs/revisiones/ETIQUETAS_SALIDA/revision_18/`.

## 4. Etapas de implementación (cada una cierra con pruebas sin red antes de la siguiente)

1. **Estructura:** `structure_from_storage` y almacenamiento.
   - Pruebas con el HTML v6 registrado (`revision_12/publicacion_sla/pagina_524330_v6_storage.html`) y con
     HTML sintético de otras formas (listas anidadas, tablas, etiquetas en negrita, `ol`).
   - Comprobaciones: la lista de la v6 tiene tres elementos y el contexto sale del árbol.
2. **Extracción:** contrato, validación determinista, caché e invalidación, con un extractor simulado.
   Incluye una corrección y el fallo controlado.
3. **Comprobación por regla:** decisión, `extra_exclusions` y sustitución dentro del validador, con la
   retirada de lo listado en §2.5. Se migran o archivan las suites (§3). La regresión sin red debe pasar
   entera.
4. **Ambigüedad y desfase de versión:** estados en `SQLService` y el orquestador, con pruebas.
5. **Documentación** e inventario de cierre.

Hasta este punto no se hace ninguna llamada de pago. La evaluación real (§5) requiere tu autorización por
fases.

## 5. Evaluación fijada antes de ejecutar

Todo se fija y se congela antes de la primera llamada: SQL, referencias, criterios y paradas. No se elige
el mejor intento ni se decide por mayoría. La lista manual solo sirve para medir.

### E1. Extracción automática

- **Entradas:**
  - la estructura de la página 524330 v6 (HTML registrado);
  - dos páginas reales de reglas de otros dominios o de Cobalto (p. ej. 98518 v3, COB-BR), para no ajustar
    a una sola página;
  - tres variantes locales de la v6 (HTML modificado en local, sin publicar nada): umbral HIGH de 8 a
    10 h, un caso de la lista retirado y una excepción nueva añadida.
- **Repeticiones:** 3 extracciones independientes por entrada.
- **Criterios por extracción:**
  - cobertura total y sin duplicados (determinista);
  - la exhaustividad y la «no sustitución» salen como `set_assertion` con el `about` correcto;
  - «Si ambos tiempos son iguales…» sale como `exception` de la regla de incumplimiento estricto;
  - toda unidad que la lista de referencia trata como condición (R02-R36, salvo frases descriptivas)
    queda en una regla no `informative`;
  - en las variantes, el cambio aparece en la regla afectada y la caché antigua no se reutiliza;
  - como mucho una regla `ambiguous`, siempre con su cita.
- **Informativo, no bloqueante:** la coincidencia de segmentación con la lista manual, a nivel de unidad.

### E2. Comprobación con reglas extraídas automáticamente

- **Conjunto de SQL** (escrito y clasificado antes de llamar, con la referencia independiente v6 y la
  matriz en dos zonas, en solo lectura):
  - **correctos:** el actual y **3 equivalentes** con otra forma (NOT EXISTS, FILTER en lugar de CTE, y
    `timezone('UTC', col)` en lugar de `AT TIME ZONE`);
  - **defectos conocidos:** SQL 2 y SQL 3;
  - **defectos nuevos:** `>=` en lugar de `>`; sin la rama OPEN/IN_PROGRESS; `updated_at` en lugar de
    `closed_at`; RESOLVED contado como cerrado; y una exclusión de más (abiertos con `closed_at`
    informado), que es la prueba positiva de la exhaustividad.
  - **Controles documentales:** SQL 4 y SQL 5. Su aceptación no acredita identidad ni conservación.
  - En total, 13 SQL.
- **Defectos y consecuencias** se fijan por **unidades de la página** (con contraejemplos ejecutados en
  solo lectura para cada consecuencia), no por id de regla: los ids de una extracción automática varían.
- **Criterio:** 13 × 3 = 39 de 39:
  - se aceptan los 4 correctos y los 2 controles;
  - cada defecto se detecta en su unidad;
  - no hay ningún motivo falso;
  - no hay ninguna revisión no concluyente;
  - R29 se comprueba como en §2.4.
- **Parada:** la ronda 1 se completa salvo una aceptación falsa, que detiene de inmediato. Si algo de la
  ronda 1 falla, se detiene al terminarla; en las rondas 2 y 3, en el primer fallo.
- **Modelo:** el configurado en `DOCUMENTARY_CHECK_MODEL`. Propuesta: `gpt-6.1-sol`, esfuerzo medium, por
  ser el mejor observado. No es una comparación de modelos: se ejecuta un solo modelo.

### E3. Flujo completo del backend (fase 2, solo si E1 y E2 pasan)

- **Qué se ejecuta:** `OrchestratorService.ask` con la pregunta E6, una vez. Recorre la planificación, el
  estado, la RAG, la generación, la revisión de criterios, la de operación, la extracción (en caché o
  nueva), la comprobación por regla, la reparación habitual, la ejecución y la síntesis.
- **Contraste:** con las comprobaciones existentes de la fase 2 (matriz 30/30 en dos zonas, complementos
  7/7, identidad y respuesta con cada fila).
- **Además:** una pregunta sin criterios documentales del mismo dominio, para ver que no se ve afectada.

### E4. Regresión funcional

- **Sin red:** la cadena completa (suites migradas, nueva hoja y `run_all_verificar`) y los arneses.
- **Real:** 5 consultas que ya funcionaban, en flujo completo:
  - SQL sin criterios documentales en atlas y en boreal;
  - Monday con filtro;
  - RAG general;
  - seguimiento conversacional.

  Cada una con su resultado esperado fijado antes.
- **Después:** una sola comprobación desde el frontend, cuando el backend esté validado.

## 6. Presupuesto de validación (cada fase requiere autorización expresa)

Tarifas oficiales del 2026-10-31. Con Sol, la entrada no leída de la caché se imputa a 5,00 USD/M (cota),
como en el experimento.

| Fase | Llamadas máx. | Supuesto por llamada | Esperado | Cota dura |
|---|---|---|---|---|
| E1 extracción (5 entradas × 3) | 15 | entrada ≈ 8-12 k, salida ≈ 6-12 k → ≈ 0,10-0,18 | ≈ 1,5-2,7 | **3,00 USD** |
| E2 comprobación (13 SQL × 3) | 39 | medido con Sol: 0,09-0,15 | ≈ 3,5-5,9 (menos con la parada) | **7,00 USD** |
| E3 flujo completo E6 y una pregunta sin documentación | ≈ 30 | mini en la mayor parte y Sol en la comprobación | ≈ 0,4-0,9 | **1,50 USD** |
| E4 regresión real (5 consultas) | ≈ 40 | mini | ≈ 0,3-0,8 | **1,50 USD** |
| **Total** | ≈ 124 | | ≈ 5,7-10,3 | **13,00 USD** |

- Cada arnés aplica el peor caso por llamada sobre el tamaño real de la petición, `max_retries=0`, sin
  repeticiones automáticas, con peticiones congeladas y respuesta bruta guardada (sin claves).
- **Latencia esperada:** extracción ≈ 30-60 s (una vez por versión de página y en caché); comprobación ≈
  30-45 s por candidato con Sol. Es una consulta documental más lenta; las demás no cambian.

## 7. Criterios de cierre

1. Las etapas 1-5 están implementadas, con la regresión sin red completa (sin aserciones relajadas) y
   controles negativos de cada control nuevo.
2. E1, E2, E3 y E4 pasan con sus criterios fijados.
3. Inventario: no hay listas manuales ni casos de Cobalto en el código ni en los prompts (prueba que busca
   literales del dominio en los servicios nuevos).
4. **Comprobación final desde el frontend** por el usuario.

Si E1 o E2 fallan, la decisión siguiente es tuya; no se adopta revisión humana ni se reduce la
funcionalidad automáticamente.
