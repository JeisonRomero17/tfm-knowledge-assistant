# Cierre de la revisión 18

> **Cierre del alcance de mediciones (2026-11-12):** ver `CIERRE_ALCANCE.md`. Versión final `referencia_r20`, aprobada y etiquetada como `prototipo-r18-r20`.

## 0. Estado final (2026-11-06): integrada, versión vigente referencia_r7

**Rama:** `integracion/revision-18`, desde el respaldo `514b02a`.

| Commit | Contenido |
|---|---|
| `6aff630` | Integración y caché validada |
| `ef3c529` | `referencia_r5`: diagnóstico de ámbito no ejecutado y validación HTTP |
| `4619d8f` | `referencia_r6`: corrección de fragmentos SQL |
| `c86ead4` | Seguimiento por HTTP con r6 |
| `0f83549` | Prueba manual 3 |
| `e91a968` | `referencia_r7`: M1 y diagnóstico de latencia |
| `9d3d7f3`, `59a4db2` | Comparación M1 v2 (preparación y resultado) |
| `3209a96`, `6317322` | Control de fechas (preparación y resultado); preparación de la medición de E6 |
| `5229cf0` | Medición de E6 con r7, análisis de afectación y este cierre |
| `ccd6b94` | Propuesta M2 y sus pruebas (sin implementar) |
| `cec0cc9`, `691369d` | Preparación de E3b, documentación y nota de reanudación |
| el siguiente | Resultado de E3b y este cierre |

- `main` no ha avanzado desde el respaldo: la fusión sería un avance rápido.
- **Sin fusión con `main`:** la decides tú.

**Código vigente:** `integracion/referencia_r7/indice.json`: 78 ficheros (`backend/app/**` y `backend/main.py`),
huella `43fbdd40…`.

| Referencia | Cambio | Registro |
|---|---|---|
| `congelado_r3` | Código final del inventario | — |
| `referencia_r4` | Contrato de una población base | `integracion/poblacion_unica/` |
| `referencia_r5` | Diagnóstico tipado de ámbito no ejecutado con salidas | `integracion/diagnostico_ambito_salida/` |
| `referencia_r6` | Una corrección del planificador si un fragmento SQL falta o no es literal | `integracion/fragmentos_planificador/` |
| `referencia_r7` | M1: propagación de NULL de un CASE comparado con `INTERVAL '<literal>'` | `integracion/latencia_e6/M1_CAMBIOS.md` |

**Regresión sin red:** 1305 pruebas, 1268 OK, 37 archivadas y 0 fallos (hoja `verificar_propagacion_null_intervalo.py`).

### Validaciones en real sobre el código integrado

| Caso | Código | Ejecución | Resultado |
|---|---|---|---|
| **E3b por `POST /api/query`, 1 ejecución** | **r7** | `integracion/validacion_e3b/` | **aprobado 7/7**, 28,5 s, 8 intentos, sin reparación, 0,084 USD |
| **E6 por `POST /api/query`, 3 ejecuciones** | **r7** | `integracion/latencia_e6/medicion_r7/` | **aprobado 3/3**, contraste v6 completo, 82-90 s, sin 2.º intento, 0,70 USD. Solo 1 evalúa M1 (ver límites) |
| **Revisor antes y después de M1 (18 llamadas)** | **r7** | `integracion/latencia_e6/comparacion_m1/` | SQL exactos aceptados 0/6 → 6/6; control RESOLVED detectado 3/3 y 3/3; sin aceptaciones falsas ni rechazos falsos |
| **Control de guarda de fechas (3 llamadas)** | **r7** | `integracion/latencia_e6/comparacion_m1/control_fechas/` | R22 detectada 3/3, sin incertidumbre ni motivos falsos |
| Listado de Atlas → total (C5a → C5b) por `POST /api/query` | r6 | `integracion/validacion_http/salida_seguimiento_r6/` | aprobado: 5 facturas no REJECTED; 18. La corrección de fragmentos no se activó |
| Prueba manual 3 desde el frontend: listado → aclaración → opción 2 → 18 | r6 | `integracion/prueba_frontend/ejecucion_3/` | aprobada; la aclaración pendiente se consumió correctamente |
| E6, C5a y C5b por `POST /api/query` | r5 | `integracion/validacion_http/salida/`, `salida_h2h3/` | aprobados. El 1.er intento de C5a falló solo por `ConnectError` |
| Prueba manual 2 desde el frontend | r5 | `integracion/prueba_frontend/ejecucion_2/` | E6 y listado correctos, con el diagnóstico de ámbito no ejecutado ejercitado en real; seguimiento fallido por `user_fragment = null`, lo que llevó a r6 |
| E6, V1 → V2 (caché parcial) | r4 | `integracion/v1v2_b/` | aprobado: extracción solo de las páginas que faltaban; reutilización completa sin `RuleExtraction` |
| E3b, C1-C4, C5a y C5b (batería integrada) | integrado antes de r4 (= `congelado_r3`) | `integracion/ejecucion/` | 7/8; V1 falló (dos ámbitos), lo que llevó a r4 |
| Prueba manual 1 desde el frontend | r4 | `integracion/prueba_frontend/ejecucion_1_fallida/` | fallida (ámbito no ejecutado con salidas), lo que llevó a r5 |

**Persistencia en real:**
- tablas creadas y 36 estructuras;
- caché de reglas con 4 páginas (295216, 524322, 524330 y 98518, con huellas fijadas), reutilizada en todas las
  ejecuciones posteriores;
- historial de conversación y aclaraciones persistidas.

**Gasto real acumulado:** ≈ **15,35 USD** (con las tarifas de cota de los arneses), más las pruebas manuales del frontend, que se
hicieron sin registro.

### Cierre previo a las mediciones (rama `cierre/pre-mediciones`, sin fusionar)

Registro: `cierre_pre_mediciones/`. Todo sin llamadas de pago. **Las validaciones de r7 no se trasladan a esta rama hasta revalidar con el LLM.**

| Punto | Estado | Verificado | Pendiente |
|---|---|---|---|
| Q4 | Implementado: solo se quita la afirmación obsoleta | Regresión y mutantes | Revalidación con LLM |
| Modelos | Implementado: `LLM_PROFILE` y `[LLM CONFIG]` | Regresión, mutantes y arranque real sin consultas | Validar con `.env` real |
| D14 | Confirmado: se conserva | Prueba de la interfaz en jsdom (`d14_interfaz/`) | Navegador real |
| Zona horaria | Implementado: sesión UTC, instante y día actual de la misma transacción; las columnas sin zona documentada conservan el aviso | Regresión, mutantes y comprobación real de solo lectura | Revalidación con LLM |
| Atribución en síntesis | Implementado para las dos contradicciones (`sintesis/DISENO.md`); lo no interpretable queda como no comprobado | Regresión, mutantes y respuestas reales grabadas | Revalidación con LLM |
| Correcciones de la batería, `referencia_r16` | **Offline**: los seis fallos reproducidos y corregidos (1609/0, mutantes 37/37); revalidación ejecutada sobre `8880be2`, incompleta por falta de saldo en OpenAI (R1: 11 éxitos, 8 directos y 3 tras aclaración; P1 y P7 fallan) | `cierre_pre_mediciones/correccion_bateria/RESULTADO.md` y `bateria_revalidacion/` | Rama `correccion/bateria` |
| E6 en la tercera revalidación: diagnóstico y `referencia_r20` | Falso rechazo confirmado en solo lectura. `null_propagation` frente a un CASE de constantes. Offline: 1689 pruebas, 0 fallos; mutantes 15/16, más 1 equivalente. Revalidación sobre `b73f7b6` ejecutada una vez: **7/7, 1,44 USD**, pero la forma afectada no apareció (0/6 activaciones): **sin validar en real** (`bateria_revalidacion_e6/RESULTADO.md`) | `cierre_pre_mediciones/diagnostico_e6_reval3/RESULTADO.md` | Rama `correccion/bateria` |
| Tercera revalidación, `referencia_r19` (`90197e7`) | **Ejecutada una vez (2026-11-12, 3,59 USD): 50/51.** Todos 3/3 salvo E6 2/3 (limitación documental conocida) | `cierre_pre_mediciones/bateria_revalidacion_3/RESULTADO.md` | Rama `correccion/bateria` |
| Correcciones de la segunda revalidación, `referencia_r18` | **Offline**: P1, P8 y P6 (1669/0, mutantes 17/17 y 16/16); tercera revalidación congelada en `90197e7` (`referencia_r19`), sin ejecutar | `cierre_pre_mediciones/correccion_revalidacion_2/RESULTADO.md` | La corrección del plan solo retira autodependencias y conserva las dependencias válidas |
| Segunda revalidación, `referencia_r17` (`2ea8102`) | **Ejecutada una vez (2026-11-11, 3,06 USD): 47/51.** P7 3/3, P3b 3/3, P1 2/3, P6 1/3, P8 2/3; el resto 3/3 | `cierre_pre_mediciones/bateria_revalidacion_2/RESULTADO.md` | Rama `correccion/bateria` |
| Batería de mediciones, congelada en `f10781d` | **Ejecutada una vez (2026-11-11, 3,30 USD): 45/51.** 13 casos 3/3; P3b, P6 y P8 2/3; P7 0/3. Ninguna respuesta publicada contiene datos erróneos | `cierre_pre_mediciones/bateria_mediciones/BATERIA.md` y `congelado/indice.json` | E3b y E6 se evalúan por nombre de columna (`integracion/evaluador_e6/`) |
| Instalación aislada de `9f92a69` | **Reproducida desde cero sin llamadas de pago**, salvo las fuentes externas (Confluence, reglas documentales, Monday) y las consultas al LLM | `cierre_pre_mediciones/instalacion_aislada/RESULTADO.md` | M2 cerrado sin integrar en `mejora/m2-b` |
| `referencia_r15` | **P8 pasa en ejecución real.** Corrige D10 (estado actual sin periodo como criterio) y publica como aclaración la pregunta que sustituye a la respuesta | `integracion/referencia_r15/`, `cierre_pre_mediciones/validacion_periodos_r15/RESULTADO.md` | P1 a P7 son ejecución real de r13 más reproducción offline en r15, no ejecución real de r15 |
| `referencia_r14` | **No validada:** la ejecución única de P8 terminó sin SQL (D10: clave de solo periodo con lectura de estado) | `integracion/referencia_r14/`, `cierre_pre_mediciones/validacion_periodos_r14/RESULTADO.md` | D10 pendiente de decisión; P1 a P7 son ejecución real de r13 más reproducción offline en r14 |
| `referencia_r13` | **Sin validar formalmente:** P1 a P7 pasan; P8 no pasa por un criterio del arnés contrario al registro («casos abiertos» incluye OPEN e IN_PROGRESS) | `integracion/referencia_r13/`, `cierre_pre_mediciones/validacion_periodos_r13/RESULTADO.md` | Cierre de P8 pendiente de decisión |
| `referencia_r12` | **No validada:** la ejecución única se detuvo en P7; P1 a P6 pasan y P8 no se ejecutó | `integracion/referencia_r12/`, `cierre_pre_mediciones/validacion_periodos_r12/RESULTADO.md` | Defecto D3 pendiente de decisión |
| `referencia_r11` | **No validada:** la ejecución única se detuvo en P2 (rama `alcance/temporal`) | `cierre_pre_mediciones/validacion_periodos/RESULTADO.md` | P1 pasa; P2 usó literales `yesterday`/`today` fuera del tipo, tras perder el criterio en la corrección del estado; P3-P8 sin ejecutar |
| `referencia_r10` | **Punto de control (`48f9ca6`).** r9 con el texto completo de «antes de hoy» en «Criterios aplicados» | `integracion/referencia_r10/` | Solo cambia `execution_scope_service.py`; sin revalidación propia con el LLM, por la evidencia de abajo |
| `referencia_r9` | **Revalidada:** T1, T2 y E6 × 3 pasan en una ejecución única; añade el límite estructurado «antes de hoy» | `cierre_pre_mediciones/revalidacion_r9/RESULTADO.md` | E3b y C5 aprobados con r8; sus solicitudes no cambian |
| `referencia_r8` | **No revalidada:** la ejecución única se detuvo en T1 | `cierre_pre_mediciones/revalidacion_r8/RESULTADO.md` | E3b, C5a y C5b pasan; T1 no se puede responder porque un recuento simple exige la vía estructurada, sin límites relativos a «hoy»; T2 y E6 sin ejecutar |

#### Evidencia aplicable a `referencia_r10`

| Evidencia | Código | ¿Aplica a r10? | Por qué |
|---|---|---|---|
| T1, T2 | r9 | Sí | Solicitudes al modelo, SQL, resultados y decisiones iguales. Solo cambia en la respuesta publicada la línea `created_at: menor que`, que ahora es el límite completo |
| E6 × 3 | r9 | Sí | Respuesta reconstruida idéntica byte a byte: E6 no usa `before_current_day` |
| E3b, C5a, C5b | r8 | Sí | Pasaron con r8; ni r9 ni r10 cambian sus solicitudes, según la prueba con el esquema grabado |
| T1 fallido | r8 | Solo como registro | Es la causa de r9 |
| E6 × 3, comparación M1, controles R24 y R22 | r7 | Histórica | Código anterior; la revalidación vigente es la de r9, salvo los controles R24 y R22, que no se repitieron |

**El texto es solo presentación:** `scope_descriptions` únicamente lo usan la composición de la respuesta y `published_fact_step_ids`, que solo mira si hay texto. No llega a las evidencias de síntesis; la respuesta guardada no llega al planificador (pruebas `PresentacionAntesDeHoyTests`).

#### Limitaciones restantes

- Cada caso se ejecutó pocas veces: señales, no tasas. La variabilidad se medirá con la batería.
- El bloqueo del vínculo valor-fila solo está probado sin llamadas; métricas intercambiadas en una misma fila, etiquetas traducidas y frases no interpretables no se detectan.
- La ruta de aclaración de C5b no se ejercitó con el LLM.
- «Antes de hoy» es el único límite relativo de la vía estructurada; la frontera entre días la acreditan comprobaciones sin LLM.
- Las columnas sin zona documentada conservan un aviso, sin zona asignada.
- Los controles de defectos del revisor (R24 y R22) proceden de r7.
- Las demás limitaciones de la sección B siguen vigentes.

### Medición de E6 con r7: resultados y límites

| | E6_r1 | E6_r2 | E6_r3 |
|---|---|---|---|
| Forma del 1.er SQL | booleana | **`CASE … > INTERVAL`** | booleana |
| Inicial o reparación | aceptación inicial | **aceptación inicial** | aceptación inicial |
| Total | 90,4 s | 90,4 s | 82,3 s |
| Comprobación por regla | 38,3 s | 43,3 s | 39,8 s |
| Coste | 0,254 USD | 0,214 USD | 0,234 USD |

**Latencia medida frente a ahorro de M1** (`integracion/latencia_e6/medicion_r7/RESULTADO.md`):
- **Medido:** 82-90 s; las referencias anteriores eran 103-119 s sin 2.º intento y 167-186 s con él.
- **Atribuible a M1:** solo E6_r2, ≈ −55-74 s y ≈ −0,13-0,17 USD, como **estimación**: esa ejecución no tiene brazo sin M1.
- **No atribuible:** E6_r1 y E6_r3 usaron la forma booleana, que ya se aceptaba antes; además, el revisor fue más rápido
  (129-140 tokens/s, frente a 89-114 antes).
- **Límites:** M1 se evaluó en una sola ejecución del flujo completo; sin control simultáneo; 3 ejecuciones dan una señal, no una tasa.

### Pendientes para cerrar la revisión 18 (estado comprobado el 2026-11-05)

**A. Requisitos sin completar:**

| # | Pendiente | Estado comprobado |
|---|---|---|
| A1 | **Validar E3b con el código vigente.** C1 y C2 no se incluyen, por decisión | **Hecha: aprobado 7/7 con r7** (`integracion/validacion_e3b/RESULTADO.md`; 1 ejecución, 8 intentos, 0,084 USD). Análisis en `integracion/afectacion_casos/AFECTACION.md`: su única exposición a r4-r7 es el prompt del intérprete (+849 caracteres); r5, r6 y r7 no se activan en ellos. **No se repiten** C3 y C4 (no recorren el código cambiado), C5a y C5b (pasaron con r6 y r7 no cambia sus hechos) ni E6 (pasó con r7) |
| A2 | **Documentación del proyecto** | **Hecha (`cec0cc9`):** `CLAUDE.md` y `README.md` describen las reglas automáticas, la caché, `llm_config`, r4-r7, los scripts y las variables de modelo |
| A3 | **Configuración de modelos** | Las 8 variables están documentadas (`README.md` §5.1). Decidir si pasan a `.env` (lo haces tú; no lo leo). **Probado sin red:** se leen de un fichero cargado con `load_dotenv` y la consola tiene prioridad. **No validado en real por esa vía,** y `verificar_arranque.py` solo mira el entorno del proceso |
| A4 | **Fusión con `main`** | Pendiente de tu decisión. A1 y A2 están hechas; A3 no la impide |

**B. Limitaciones conocidas** (documentadas; no impiden cerrar si se aceptan):
- **Estabilidad:** cada caso se validó pocas veces; la variabilidad no está medida. Variación observada: la misma pregunta de
  seguimiento dio `same_selection` y `change_selection` con aclaración, y la forma del SQL de E6 cambia entre ejecuciones.
- **Revisión documental:**
  - **con M1,** la forma `CASE … > INTERVAL` ya no bloquea en lo medido; otras formas de CASE siguen sin acreditarse;
  - la comprobación por regla sigue siendo ≈ 46 % del tiempo de E6 (M2, opcional, abajo);
  - si la reparación se rechaza, el paso falla de forma controlada.
- **Controles del revisor:** dos defectos probados (R24 y R22), 3 repeticiones cada uno, sobre un solo SQL. R12, R19, R21 y R23 no se
  pueden probar quitando una sola guarda de este SQL, porque esas eliminaciones no cambian el resultado.
- **Corrección de fragmentos (r6):** implementada y probada solo offline; no se ha activado en real (el fallo que la motivó apareció en
  ≈ 1 de 40 pasos). El seguimiento aprobado no la valida, porque no la recorrió.
- **Sincronización de una página modificada:** probada en la base aislada (`prueba_persistencia_aislada.py`, 21/21), no de extremo a
  extremo con un cambio real en Confluence.
- **Del inventario:**
  - producción no fija `max_output_tokens`;
  - ramas no activadas en real (`[SQL REPAIR FIELD REMOVAL ALLOWED]` sí se activó en C5a);
  - el campo `aggregate`;
  - `population_composition_audit` no persiste.
- **Texto antiguo:** el prompt de la revisión de operación aún menciona la refutación retirada Q4 (sin cambiar, por decisión).
- **Contabilidad del registrador HTTP:** imputa a peor caso los intentos sin uso.

**C. Mejoras opcionales:**
- **M2, siguiente mejora, en una rama separada:** salida compacta de la comprobación por regla (`integracion/latencia_e6/propuesta_m2/PROPUESTA.md`; sin implementar). Se empieza evaluando **B**, que conserva las explicaciones por regla. Los tokens son una métrica intermedia; también se miden latencia total, exactitud y reparaciones.
- Etiqueta del log `source=resolved_question` cuando se valida la pregunta literal.
- Hacer configurable el modelo del intérprete y del planificador (hoy fijo en mini).
- Medir la variabilidad (varias ejecuciones por caso).
- Caché breve del catálogo (3,7-4,4 s por petición).
- Retirar o actualizar la copia aislada `prototype_r18`, que se quedó en r4.

**Resueltos** (comprobados):
- **Requisito central:** las reglas se extraen automáticamente de Confluence (estructura, contexto y procedencia), se guardan y se
  reutilizan sin listas manuales.
- **E6 con el código vigente:** aprobado 3/3 con r7.
- **E3b con el código vigente:** aprobado 7/7 con r7, en una ejecución.
- **Bloqueo falso de la forma `CASE … > INTERVAL`:** resuelto en lo medido (0/6 → 6/6 en el revisor; 1/1 en el flujo completo).
- **Persistencia:** tablas, estructuras, caché de reglas e historial, en la base activa.
- **Ámbito no ejecutado con salidas:** diagnóstico ejercitado en real y eficaz (prueba manual 2).
- **Seguimiento de listado a total:** aprobado en real con r6, por HTTP y desde el frontend. En esas ejecuciones los fragmentos ya eran
  válidos: no acredita la corrección de fragmentos, que sigue en la sección B.
- **Aclaraciones desde el frontend:** la opción elegida consume la aclaración pendiente (prueba manual 3).
- **Instrucciones de arranque:** exigen r7 (`verificar_arranque.py` e `INSTRUCCIONES.md`).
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
