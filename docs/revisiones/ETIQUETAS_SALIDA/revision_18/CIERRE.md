# Cierre de la revisión 18 — inventario (sin integrar, sin llamadas)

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
