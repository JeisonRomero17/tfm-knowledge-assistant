# Cierre de la revisión 18

## 0. Estado final (2026-11-05): integrada, versión vigente referencia_r5

**Rama:** `integracion/revision-18`, desde el respaldo `514b02a`.
- `6aff630`: integración, caché validada y prueba del frontend preparada;
- el commit siguiente: diagnóstico de ámbito no ejecutado, `referencia_r5` y validación HTTP.
- **Sin fusión con `main`:** la decides tú.

**Código vigente:** `integracion/referencia_r5/indice.json`: 78 ficheros (`backend/app/**` y `backend/main.py`),
huella `d3a74cee…`.
- **Diferencias:**
  - respecto a `referencia_r4`, solo `analysis_state_service.py`: el diagnóstico tipado de ámbito no ejecutado con
    salidas (`integracion/diagnostico_ambito_salida/`);
  - respecto al código final del inventario (`congelado_r3`), también el contrato de una población base
    (`integracion/poblacion_unica/`).
- **Regresión sin red:** 1286 pruebas, 1249 OK, 37 archivadas y 0 fallos.

**Actualización (2026-11-05, después de ef3c529): versión vigente `referencia_r6`.**
- **Qué es:** r5 más la corrección única de fragmentos SQL del planificador (`integracion/fragmentos_planificador/`).
  Huella `924d305c…`; solo cambian `planner_service.py` y `orchestrator_service.py`.
- **Origen:** la prueba manual 2 con r5 (`integracion/prueba_frontend/ejecucion_2/`).
  - E6 y el listado fueron correctos; el diagnóstico de ámbito no ejecutado se ejercitó en real y funcionó.
  - El seguimiento falló porque el planificador omitió `user_fragment`.
- **Regresión:** 1296 pruebas, 1259 OK, 37 archivadas y 0 fallos; mutantes 5/5.
- **Validación HTTP del seguimiento con r6:** **aprobada** (`integracion/validacion_http/RESULTADO_SEGUIMIENTO_R6.md`).
  Listado y seguimiento (18) pasan; 15 intentos y 0,148 USD. La corrección de fragmentos no se activó: el planificador
  devolvió fragmentos válidos, y el mecanismo solo está probado offline.
- **Las aprobaciones por HTTP de abajo son de r5.** El cambio solo actúa cuando un fragmento SQL falta o no es literal.

### Validaciones en real sobre el código integrado

| Caso | Código | Ejecución | Resultado |
|---|---|---|---|
| **E6 por `POST /api/query`** | **r5** | `integracion/validacion_http/salida/` (H1) | **aprobado**: contraste v6 completo, respuesta HTTP publicada, reglas desde la caché |
| **C5a por `POST /api/query`** | **r5** | `integracion/validacion_http/salida_h2h3/` (H2) | **aprobado** 12/12. Su 1.er intento, en `salida/`, falló solo por `ConnectError` hacia OpenAI |
| **C5b por `POST /api/query`** | **r5** | `integracion/validacion_http/salida_h2h3/` (H3) | **aprobado** 11/11: 18, con el historial persistido de H2 |
| E6, V1 → V2 (caché parcial) | r4 | `integracion/v1v2_b/` | aprobado: V1 20/20 extrae solo las páginas que faltaban; V2 21/21 reutiliza todo, sin `RuleExtraction` |
| E3b, C1-C4, C5a y C5b (batería integrada) | integrado antes de r4 (= `congelado_r3`) | `integracion/ejecucion/` | 7/8 aprobados; V1 falló (dos ámbitos), lo que llevó a r4 |
| E6 desde el frontend (manual) | r4 | `integracion/prueba_frontend/ejecucion_1_fallida/` | **fallido** (ámbito no ejecutado con salidas), lo que llevó a r5. Se conserva |

- **Ejecuciones separadas:** E6 y C5a/C5b se aprobaron por HTTP con r5 en dos ejecuciones distintas (`salida/` y
  `salida_h2h3/`), una vez cada caso, con la misma configuración del servidor y el registrador con límite efectivo.
- **E3b y C1-C4** no se han repetido con r4 ni con r5.
- **Persistencia en real:** tablas creadas, 36 estructuras, caché de reglas con 4 páginas (295216, 524322, 524330 y
  98518, con huellas fijadas) e historial de conversación.

### Limitaciones que se conservan

- **Estabilidad:** cada caso se validó una vez; la variabilidad no está medida.
- **Revisión documental «no concluyente»:**
  - en V2 y en H1, la primera comprobación por regla bloqueó sin acusar ningún defecto del SQL (`review_errors: 7`,
    `sql_errors: 0`);
  - consumió la única reparación (≈ 0,13 USD), y la segunda comprobación lo aceptó;
  - si la reparación también se rechaza, el paso falla de forma controlada;
  - documentada y sin corregir; alternativas en `PLAN.md` y en `revision_17/README.md` §19.
- **Diagnóstico de ámbito no ejecutado:** sin ejercitar en real; en H1 el intérprete acertó al primer intento.
- **E3b y C1-C4:** validados con código anterior a r4; los cambios de r4 y r5 están en el intérprete del estado.
- **Límites que siguen del inventario:**
  - producción no fija `max_output_tokens`;
  - ramas no activadas en real;
  - el campo `aggregate`;
  - `population_composition_audit` no persiste.
- **Contabilidad del registrador HTTP:** imputa a peor caso los intentos sin uso. En la ejecución con el corte de red
  reservó 1,77 USD por intentos que no se facturan.

**Gasto real acumulado:** ≈ **11,44 USD**, más la prueba manual del frontend, que se hizo sin registro.

**Pendiente:**
- comprobación breve de la interfaz con r5 (`integracion/prueba_frontend/INSTRUCCIONES.md`, actualizado a r5);
- decidir si las variables de modelo pasan a `.env`;
- decidir la fusión con `main`.

---

# Inventario previo a la integración (2026-11-03; histórico, sin cambios)

Fecha: 2026-11-03. **Código final** = el de `e4/seguimiento_c5b/congelado_r3` (huella de 85 ficheros, idéntica a
`prototype_r18` actual). La 3.ª secuencia C5a → C5b queda **aprobada** (`e4/seguimiento_c5b/ejecucion_3/`). Gasto
real acumulado: **9,67 USD**.

## 1. Cambios que deben integrarse y configuración de modelos

**Producción** (de `prototype_r18` a `prototype`; el frontend no cambia):

| Tipo | Ficheros |
|---|---|
| Nuevos | `backend/app/core/llm_config.py`, `backend/app/repositories/documentary_rules_repository.py`, `backend/app/services/confluence_structure_service.py`, `backend/app/services/documentary_rule_service.py`, `backend/app/services/documentary_rule_check_service.py`, `scripts/create_documentary_rules_tables.py`, `scripts/backfill_page_structure.py` |
| Modificados | `analysis_state_service.py`, `confluence_document_service.py`, `confluence_sync_service.py`, `documentary_reference_service.py`, `orchestrator_service.py`, `sql_operation_facts_service.py`, `sql_semantic_validator_service.py`, `sql_service.py`, `structured_sql_service.py`, `synthesis_service.py`, `text_to_sql_service.py` |
| Pruebas | nueva hoja `verificar_reglas_automaticas.py`; `soporte_citas_sql.py` y 17 `verificar_*.py` migrados (M18) |

**Contenido funcional:**
- **Etapas 1-5:** estructura de páginas, extracción automática de reglas con caché, comprobación por regla y fallo
  documental controlado.
- **Después de E2:** hechos temporales.
- **Ajustes posteriores:**
  - capacidad estructurada (agrupación) y citas amplias;
  - vía exigida conservada en la reparación;
  - columnas reales en la corrección de síntesis;
  - objeción no concluyente en `same_selection`;
  - reparación acotada de campos no pedidos;
  - síntesis configurable.

**Configuración de modelos** (variables de entorno; sin ellas todo usa gpt-5.4-mini sin `reasoning`). Es la
configuración validada. **Tú decides si se añade a `.env`; no la toco:**

| Etapa | Variables | Valor validado |
|---|---|---|
| Extracción de reglas | `DOCUMENTARY_EXTRACTION_MODEL` / `_EFFORT` | gpt-6.1-sol / medium |
| Comprobación por regla | `DOCUMENTARY_CHECK_MODEL` / `_EFFORT` | gpt-6.1-sol / medium |
| Generación y reparación SQL | `SQL_GENERATION_MODEL` / `_EFFORT` | gpt-6.1-sol / medium |
| Síntesis (inicial y corrección) | `SYNTHESIS_MODEL` / `_EFFORT` | gpt-6.1-sol / medium |
| Resto (planificador, estado, plan de salida, revisores) | — | gpt-5.4-mini (fijo) |

**Límite conocido:** producción no fija `max_output_tokens`. En las pruebas, la guarda lo fijó en 32 000 para Sol.

## 2. Pendientes de ingestión, persistencia, migración y caché

E3 y E4 usaron un **almacén documental en memoria**. La persistencia real **no se ha ejercitado nunca**.

| Pendiente | Qué hace | Riesgo si falta |
|---|---|---|
| `scripts/create_documentary_rules_tables.py` | Crea, de forma idempotente y aditiva, `assistant_config.confluence_page_structure` y `assistant_config.documentary_rules`. Si encuentra una tabla incompatible, termina con código 2 sin DDL | **Con el código integrado y sin tablas, `POST /api/confluence/sync` falla:** guarda la estructura en la misma transacción. Las consultas documentales terminan en `DocumentaryStructureUnavailable` (fallo controlado) |
| `scripts/backfill_page_structure.py --aplicar` (antes `--dry-run`) | Guarda la estructura de las 36 páginas sincronizadas sin regenerar fragmentos ni embeddings. Omite las páginas cuya versión remota difiera | Sin estructuras, ninguna pregunta documental (E6) puede responderse |
| Caché de reglas | La 1.ª consulta documental extrae y guarda las reglas por página, versión, hash, contrato y modelo; las siguientes las reutilizan | Si falla, se extrae en cada consulta (coste y latencia) |
| Sincronización con cambios | Una página nueva o modificada guarda su estructura y retira la anterior y sus reglas | No se ha probado en real |

Requieren tu autorización: escriben en la base activa (tablas nuevas y filas) y leen Confluence.

## 3. Validaciones finales sobre el código integrado

**Aprobados con el código final** (huella `congelado_r3`):
- **C5a + C5b**, una vez (3.ª secuencia): 11/11 y 10/10, con síntesis Sol medium.
- **Regresión sin red:** 1270 pruebas, 1233 aprobadas, 37 archivadas, 0 fallidas; arneses offline aprobados.

**Aprobados con versiones anteriores del código** (su evidencia se conserva; no equivale a validación con el código
final):

| Caso | Código | Resultado | Cambios posteriores que podrían afectarle |
|---|---|---|---|
| E1-R1 (extracción) | antes de E2 | 18/18 | prompt temporal del revisor (no la extracción) |
| E2 (comprobación) | `e2/congelado_2` | 38/39, con un límite documentado | hechos temporales (conversión del instante actual) y redacción temporal del prompt del revisor |
| E3a (E6) | `e3/congelado_2` | 14/14 | síntesis (en la configuración final, Sol; E3a usó mini). Su generación, reparación y síntesis por defecto son idénticas byte a byte |
| E3b | `repeticion_e3b/congelado_r2` | 6/6 | síntesis configurable |
| E4 C1-C4 | `e4/congelado` | 4/4 (C2 y C4 son casos nuevos) | síntesis configurable; el resto de cambios no actúa en sus recorridos (sin reparación, sin `same_selection`) |

**Ramas no activadas en real** (limitación; no se fuerzan):
- `[SQL REPAIR FIELD REMOVAL ALLOWED]`;
- `[ANALYSIS STATE REVIEW INCONCLUSIVE]` (se ejercitó su contrato, no su regla).

**Otros límites:**
- **Campo `aggregate`** (E3b): una dimensión marcada como `aggregate`, sin `group_by`, podría no detectarse.
- **Vía rápida de auditoría:** `population_composition_audit` no persiste.
- **Variabilidad:** no medida; todos los casos se ejecutaron una vez.

**Validaciones mínimas propuestas sobre el código integrado** (requieren autorización):
1. **Sin red (gratis):** la huella del código integrado es igual a `congelado_r3`, y la regresión completa en
   `prototype` da 1270, 1233, 37 y 0. Si la huella coincide, la evidencia de C5a + C5b se aplica tal cual.
2. **Persistencia (gratis en LLM; escribe en la base):** crear las tablas y luego el backfill (`--dry-run`, después
   `--aplicar`).
3. **E6 por la API real** (backend en el puerto 8001, configuración final): dos veces.
   - 1.ª: extrae y guarda las reglas;
   - 2.ª: debe reutilizarlas, sin `RuleExtraction`;
   - el SQL se contrasta con la referencia v6 (solo lectura).
4. **E3b y C1-C4 por la API**, una vez, con la configuración final. C5a + C5b no hace falta repetirlos si la huella
   coincide.

## 4. Integración y reversión

**Integración:**
1. **Línea base.** `prototype` tiene **110 cambios sin confirmar** sobre `dfb96de`. Antes de copiar nada, tú (o yo,
   si lo pides) confirmas ese estado en una rama o etiqueta, por ejemplo `antes-revision-18`.
2. **Tablas.** `python -m scripts.create_documentary_rules_tables` **antes** de arrancar el código nuevo.
3. **Copia.** Los ficheros de la sección 1, desde `prototype_r18`, con comprobación sha256 contra `prototype_r18` y
   contra `congelado_r3`.
4. **Regresión sin red** en `prototype`.
5. **Estructuras.** `python -m scripts.backfill_page_structure` (informe) y después `--aplicar`.
6. **Modelos.** Añades las variables de modelos a `.env` (lo haces tú).
7. **Backend.** Se arranca en **8001** (el de 8000 no se toca) y se hacen las validaciones 3 y 4. Después decides
   si reinicias tu backend en 8000.

**Reversión:**
- **Código:** `git checkout antes-revision-18 -- backend scripts <ficheros de prueba>` y reiniciar el backend.
- **Tablas nuevas:** son aditivas y el código anterior no las lee, así que pueden quedarse sin efecto. Borrarlas es
  destructivo: solo con tu autorización expresa.
- **Variables de modelos en `.env`:** el código anterior las ignora (no tiene `llm_config`).
- **Historial de conversación escrito por las pruebas por la API:** son filas normales de `conversation_turns`. Se
  conservan salvo que pidas lo contrario.

## 5. Ruta para probar desde el frontend (prioritaria)

1. Pasos 1-6 de la integración.
2. Backend del código integrado en el puerto 8001 y frontend con `VITE_API_BASE_URL=http://127.0.0.1:8001`. CORS
   ya admite `localhost:5173`.
3. **Preguntas en este orden,** con el resultado esperado conocido:

| # | Pregunta | Esperado |
|---|---|---|
| 1 | E6: «Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».» | Filas iguales a la referencia v6 (E3a) |
| 2 | «¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?» | CLOSED 2, IN_PROGRESS 4, OPEN 4 |
| 3 | «Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.» y, en el mismo chat, «¿Y cuántas son en total?» | 5 facturas no REJECTED; 18 |
| 4 | «¿Qué tareas del proyecto Boreal tienen prioridad Alta?» | 3 tareas (13197483532, 13197484812, 13197485158) |
| 5 | «Según el procedimiento general de soporte, ¿en qué categorías se clasifica inicialmente una incidencia?» | Funcional, Técnica, Acceso y Datos |

## 6. Alcance y presupuesto de las nuevas llamadas (no autorizadas)

| Validación | Llamadas máx. | Esperado | Tope |
|---|---|---|---|
| Pasos 1-5 (tablas, copia, regresión, backfill) | 0 LLM | 0 | — |
| E6 por la API, 1.ª vez (extrae y guarda las reglas) | 40 | ≈ 0,4-0,6 USD (E3a: 0,47) | 3,00 USD |
| E6 por la API, 2.ª vez (reglas en caché) | 30 | ≈ 0,3-0,4 USD | 1,50 USD |
| E3b y C1-C4 por la API | 60 | ≈ 0,15-0,30 USD | 1,50 USD |
| **Total** | **130** | **≈ 0,9-1,3 USD** | **6,00 USD** |

**Escrituras en la base activa:** las tablas nuevas, 36 estructuras, la caché de reglas y los turnos del historial
(flujo normal de la API). Monday y Confluence solo se leen.

**Medición:** con el backend por la API, la guarda de llamadas no se puede usar dentro del proceso del servidor,
así que el coste se mediría por los registros de uso. Si prefieres un tope duro, la alternativa es repetir estas
validaciones con los arneses en proceso (los de E3 y E4), contra la base real y sin almacén en memoria. Eso
requiere un pequeño cambio de arnés, no de producción.

La frontera de la ruta del frontend queda en tu prueba: no está incluida en este presupuesto, porque las llamadas
las haces tú.
