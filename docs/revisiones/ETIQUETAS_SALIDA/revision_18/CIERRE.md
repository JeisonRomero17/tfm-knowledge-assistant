# Cierre de la revisión 18

## 0. Estado final (2026-11-05): integrada, versión vigente referencia_r6

**Rama:** `integracion/revision-18`, desde el respaldo `514b02a`.

| Commit | Contenido |
|---|---|
| `6aff630` | Integración y caché validada |
| `ef3c529` | `referencia_r5`: diagnóstico de ámbito no ejecutado y validación HTTP |
| `4619d8f` | `referencia_r6`: corrección de fragmentos SQL |
| `c86ead4` | Seguimiento por HTTP con r6 |
| el siguiente | Prueba manual 3 y este cierre |

- `main` no ha avanzado desde el respaldo: la fusión sería un avance rápido.
- **Sin fusión con `main`:** la decides tú.

**Código vigente:** `integracion/referencia_r6/indice.json`: 78 ficheros (`backend/app/**` y `backend/main.py`),
huella `924d305c…`.

| Referencia | Cambio | Registro |
|---|---|---|
| `congelado_r3` | Código final del inventario | — |
| `referencia_r4` | Contrato de una población base | `integracion/poblacion_unica/` |
| `referencia_r5` | Diagnóstico tipado de ámbito no ejecutado con salidas | `integracion/diagnostico_ambito_salida/` |
| `referencia_r6` | Una corrección del planificador si un fragmento SQL falta o no es literal | `integracion/fragmentos_planificador/` |

**Regresión sin red:** 1296 pruebas, 1259 OK, 37 archivadas y 0 fallos (hoja `verificar_fragmentos_planificador.py`).

### Validaciones en real sobre el código integrado

| Caso | Código | Ejecución | Resultado |
|---|---|---|---|
| **Listado de Atlas → total (C5a → C5b) por `POST /api/query`** | **r6** | `integracion/validacion_http/salida_seguimiento_r6/` | **aprobado**: 5 facturas no REJECTED; 18. La corrección de fragmentos no se activó |
| **Prueba manual 3 desde el frontend: listado → aclaración → opción 2 → 18** | **r6** | `integracion/prueba_frontend/ejecucion_3/` | **aprobada**; la aclaración pendiente `479294f4…` se consumió correctamente (ver su `RESULTADO.md`) |
| **E6 por `POST /api/query`** | r5 | `integracion/validacion_http/salida/` (H1) | **aprobado**: contraste v6 completo, respuesta HTTP publicada, reglas desde la caché |
| **C5a y C5b por `POST /api/query`** | r5 | `integracion/validacion_http/salida_h2h3/` | **aprobados**: 12/12 y 11/11. El 1.er intento de C5a, en `salida/`, falló solo por `ConnectError` |
| Prueba manual 2 desde el frontend | r5 | `integracion/prueba_frontend/ejecucion_2/` | E6 y listado correctos, con **el diagnóstico de ámbito no ejecutado ejercitado en real** (la corrección lo resolvió); seguimiento fallido por `user_fragment = null`, lo que llevó a r6 |
| E6, V1 → V2 (caché parcial) | r4 | `integracion/v1v2_b/` | aprobado: extracción solo de las páginas que faltaban; reutilización completa sin `RuleExtraction` |
| E3b, C1-C4, C5a y C5b (batería integrada) | integrado antes de r4 (= `congelado_r3`) | `integracion/ejecucion/` | 7/8; V1 falló (dos ámbitos), lo que llevó a r4 |
| Prueba manual 1 desde el frontend | r4 | `integracion/prueba_frontend/ejecucion_1_fallida/` | fallida (ámbito no ejecutado con salidas), lo que llevó a r5 |

**Persistencia en real:**
- tablas creadas y 36 estructuras;
- caché de reglas con 4 páginas (295216, 524322, 524330 y 98518, con huellas fijadas), reutilizada en todas las
  ejecuciones posteriores;
- historial de conversación y aclaraciones persistidas.

**Gasto real acumulado:** ≈ **11,59 USD**, más las pruebas manuales del frontend, que se hicieron sin registro.

### Pendientes para cerrar la revisión 18 (estado comprobado el 2026-11-05)

**A. Requisitos sin completar:**

| # | Pendiente | Estado comprobado |
|---|---|---|
| A1 | **E6 con r6** por `POST /api/query` | Aprobado con r5. r6 cambia el planificador (incluido el paso SQL de E6) y el mensaje de fallo de la preparación; no se ha repetido con r6 |
| A2 | **E3b y C1-C4 con el código vigente** | Aprobados solo con `congelado_r3`. r4, r5 y r6 cambian el intérprete del estado y el planificador, que intervienen en todos ellos |
| A3 | **Documentación del proyecto** | `CLAUDE.md` sigue diciendo «Revision 18 (plan only …) not implemented» y no describe reglas automáticas, caché, `llm_config` ni las correcciones r4-r6. El `README.md` no incluye `create_documentary_rules_tables` ni `backfill_page_structure` en la instalación (§7.2), ni las variables de modelo |
| A4 | **Configuración de modelos** | Las 8 variables validadas solo se fijan en la consola del servidor. Decidir si pasan a `.env` (lo haces tú; no lo leo) |
| A5 | **Fusión con `main`** | Pendiente de tu decisión, después de A1-A4 |

**B. Limitaciones conocidas** (documentadas; no impiden cerrar si se aceptan):
- **Estabilidad:** cada caso se validó una vez; la variabilidad no está medida. Variación observada en la revisión de
  ámbito: la misma pregunta de seguimiento dio `same_selection` (H3) y `change_selection` con aclaración (prueba 3).
- **Revisión documental «no concluyente»:**
  - en V2, en H1 y en la prueba manual 2, la primera comprobación por regla bloqueó sin acusar ningún defecto del SQL;
  - consumió la única reparación: ≈ 0,13 USD y ≈ 50-110 s más (E6 tardó 178 s en la prueba 2);
  - si la reparación también se rechaza, el paso falla de forma controlada.
- **Corrección de fragmentos (r6):** solo probada offline; no se ha activado en real (la omisión es ≈ 1 de 40 pasos).
- **Sincronización de una página modificada:** probada en la base aislada (`prueba_persistencia_aislada.py`, 21/21),
  no de extremo a extremo con un cambio real en Confluence.
- **Del inventario:**
  - producción no fija `max_output_tokens`;
  - ramas no activadas en real (`[SQL REPAIR FIELD REMOVAL ALLOWED]` sí se activó en C5a);
  - el campo `aggregate`;
  - `population_composition_audit` no persiste.
- **Contabilidad del registrador HTTP:** imputa a peor caso los intentos sin uso (1,77 USD reservados por el corte de
  red).

**C. Mejoras opcionales:**
- Revisor documental más estable (alternativas en `PLAN.md` y en `revision_17/README.md` §19).
- Etiqueta del log `source=resolved_question` cuando se valida la pregunta literal (confunde al diagnosticar).
- Hacer configurable el modelo del intérprete del estado y del planificador (hoy fijo en mini).
- Medir la variabilidad (varias ejecuciones por caso).
- Retirar o actualizar la copia aislada `prototype_r18`, que se quedó en r4.

**Resueltos** (comprobados):
- **Requisito central:** las reglas se extraen automáticamente de Confluence (estructura, contexto y procedencia), se
  guardan y se reutilizan sin listas manuales (V1 → V2 y las ejecuciones posteriores).
- **Persistencia:** tablas, estructuras, caché de reglas e historial, en la base activa.
- **Ámbito no ejecutado con salidas:** diagnóstico ejercitado en real y eficaz (prueba manual 2).
- **Seguimiento con `user_fragment` ausente:** corregido (r6) y seguimiento aprobado por HTTP y desde el frontend.
- **Aclaraciones desde el frontend:** la opción elegida consume la aclaración pendiente (prueba manual 3).
- **Instrucciones de arranque:** exigen r6 (`verificar_arranque.py` y `INSTRUCCIONES.md`).
- **Logs de las evidencias:** en el repositorio (`*.log` añadidos con `-f` tras revisar secretos).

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
