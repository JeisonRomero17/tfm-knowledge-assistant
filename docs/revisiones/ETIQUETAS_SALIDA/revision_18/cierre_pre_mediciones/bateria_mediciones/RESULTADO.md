# Batería de mediciones: resultado de la ejecución única

Fecha: 2026-11-11, de 18:06 a 19:02 UTC. Autorizada sobre la congelación del commit `f10781d`, registrada en `6a0de51`. Medida en el entorno activo.

Durante la ejecución no se cambió el código, ni las preguntas, ni los criterios, ni las referencias. No se añadieron repeticiones ni reintentos.

## Ejecución

| Medida | Valor | Límite |
|---|---|---|
| Verificaciones previas | Todas cumplen: código, congelación, referencias releídas, modelos, reglas, fuentes, puerto 8001 y zona | |
| Rondas | 3 de 3, sin paradas y el mismo día UTC | |
| Peticiones HTTP | 58 | 75 |
| Intentos a OpenAI | 376 (R1 125, R2 131, R3 120); 0 reintentos del SDK y 0 rechazados | 600; 200 por ronda |
| **Coste** | **3,304927 USD** (R1 1,068; R2 1,169; R3 1,068) | 5,50 USD; 3,00 por ronda |
| Estado final | Reglas sin cambios. El historial de conversaciones creció, como escribe el propio backend | |

## Resultados por caso (sobre 3 ejecuciones planificadas)

| Caso | Éxitos | Directos | Tras aclaración | Fallos | Errores del evaluador | No ejecutados | Tiempos (s) |
|---|---|---|---|---|---|---|---|
| E3b | **3/3** | 3 | 0 | 0 | 0 | 0 | 30,7 · 30,9 · 32,7 |
| C5a | **3/3** | 3 | 0 | 0 | 0 | 0 | 24,5 · 27,6 · 36,1 |
| C5b | **3/3** | 1 | 2 | 0 | 0 | 0 | 22,7 · 28,8 · 28,8 |
| P1 | **3/3** | 3 | 0 | 0 | 0 | 0 | 21,9 · 24,1 · 24,4 |
| P2 | **3/3** | 3 | 0 | 0 | 0 | 0 | 22,1 · 22,3 · 24,2 |
| P3 | **3/3** | 3 | 0 | 0 | 0 | 0 | 24,3 · 24,8 · 30,6 |
| P3b | 2/3 | 0 | 2 | 1 (R3) | 0 | 0 | 10,9 · 25,3 · 25,9 |
| P4 | **3/3** | 3 | 0 | 0 | 0 | 0 | 22,2 · 22,9 · 23,0 |
| P5 | **3/3** | 3 | 0 | 0 | 0 | 0 | 22,0 · 22,6 · 27,2 |
| P6 | 2/3 | 0 | 2 | 1 (R3) | 0 | 0 | 25,4 · 26,2 · 28,3 |
| P7 | **0/3** | 0 | 0 | 3 | 0 | 0 | 24,5 · 27,1 · 28,9 |
| P8 | 2/3 | 2 | 0 | 1 (R3) | 0 | 0 | 10,1 · 23,6 · 24,7 |
| E6 | **3/3** | 3 | 0 | 0 | 0 | 0 | 91,4 · 186,7 · 192,3 |
| C1 | **3/3** | 3 | 0 | 0 | 0 | 0 | 20,9 · 21,0 · 22,6 |
| C2 | **3/3** | 3 | 0 | 0 | 0 | 0 | 19,5 · 19,9 · 20,6 |
| C3 | **3/3** | 3 | 0 | 0 | 0 | 0 | 14,3 · 14,7 · 16,4 |
| C4 | **3/3** | 3 | 0 | 0 | 0 | 0 | 8,7 · 9,8 · 9,9 |
| **Total** | **45/51** | **39** | **6** | **6** | **0** | **0** | |

Aclaraciones pedidas: 7. C5b 2, P3b 3 y P6 2; en R3, P3b pidió aclarar y falló después de la respuesta fijada. Ninguna aclaración falló sus propios criterios, y ningún seguimiento quedó sin ejecutar por dependencia.

**Respuestas publicadas:** 46. Solo una no pasó (R2 P7) y su contenido es correcto: falla únicamente la forma exacta del SQL. Los otros cinco fallos terminaron en `status: failed`, sin publicar ningún valor. **Ninguna respuesta publicada contiene datos erróneos.**

## Diagnóstico de los seis fallos (con la evidencia de `salida/`)

| Ronda y caso | Qué pasó | Etapa | Clasificación |
|---|---|---|---|
| R1 P7 | Generó `ORDER BY invoice_id` con `LIMIT 3`. El revisor de la operación lo rechazó por orden no pedido y añadió un error `[output_fields]` que dice «no falta ni sobra ningún campo». La reparación quitó el orden y `assert_repair_preserves_output` la rechazó: «debe conservar campos, orden y límite» | Revisor de la operación y guarda de la reparación | **Conflicto de diseño:** la guarda impide la corrección que pide el revisor. Además, el revisor cuenta como error algo que, según su propio texto, no es un defecto |
| R2 P7 | El plan de salida añadió `invoice_id` («facturas de Atlas» → identificador). El revisor lo aceptó. Respuesta publicada con las 3 facturas, su número y su estado correctos | Plan de salida | **Falla solo `sql_forma_exacta`** (columna de más). Contenido correcto |
| R3 P7 | El mismo `invoice_id`. El revisor lo rechazó y la reparación lo quitó (permitido). La nueva revisión dio `valid=false` con un único error que termina en «No hay defecto por este motivo» | Revisor de la operación | **Falso rechazo del revisor:** un error sin defecto bloquea |
| R3 P3b | Tras la respuesta fijada, el planificador hizo que `step_1` dependiera de `step_1`. `_normalize_plan_identity` lo rechazó como dependencia circular | Planificador | Salida inválida del LLM, bloqueada por la validación del plan |
| R3 P6 | El plan de salida tomó «prioridad HIGH» como campo de salida. Eso forzó «agrupación requerida» y el modo SQL libre. Como el SQL era un conteo simple, el backend exigió `structured_query`, y la reparación no la devolvió (`StructuredCountRequired`) | Plan de salida y guarda del conteo | **Incoherencia:** el backend elige SQL libre por una agrupación que el conteo no tiene |
| R3 P8 | D10 actuó: el primer intento creó `date_scope` y la corrección única lo quitó. Pero lo hizo con una operación `remove` sobre una clave que nunca se guardó, en un análisis nuevo, y la fusión la rechazó: «'date_scope' ya no está en los criterios vigentes» | Estado del análisis (corrección de D10) | **Defecto del contrato de D10:** la instrucción «elimina las keys» lleva a `remove`, que no es válido en un análisis nuevo. En r15 real, el modelo la omitió y pasó |

**Patrón:** cuatro de los seis fallos vienen del plan de salida o del revisor de la operación sobre listados y seguimientos (P7 ×3 y P6), etapas que siguen con `gpt-5.4-mini`. Ninguno es un error de cálculo ni de periodo: en todos los SQL ejecutados, el periodo y los filtros son correctos.

## Observación sobre E6 (pasa 3/3)

En R2 y R3, E6 usó su única reparación de SQL, con unas 14 llamadas en lugar de 10, unos 0,39 USD en lugar de 0,22 y unos 190 s en lugar de 91:
- **R2:** el revisor de la operación rechazó la primera versión porque proyectaba `a.agent_id`, que no se había pedido;
- **R3:** la comprobación por regla dio 7 errores de revisión, del tipo «condición documental indeterminada» sobre fechas que faltan, en `CASE` cuya propagación de NULL era `unknown`.

En los dos casos, el SQL reparado pasó todas las comprobaciones y dio exactamente la referencia.

## Qué acredita y qué no

- **Son señales, no tasas:** 3 observaciones por caso.
- **SQL agregado, documental, Monday y RAG estables 3/3** sobre el código medido: E3b, E6, C1–C4, C5a y C5b. Los periodos P1–P5 también son estables 3/3: es su primera ejecución real sobre este código.
- **Listado con periodo (P7): 0/3.** Es la debilidad principal de esta versión: dos fallos cerrados y una respuesta correcta con una columna de más.
- **Los seguimientos con aclaración (P3b, P6) y el estado actual (P8) fallan 1/3 cada uno,** todos en R3, por tres causas distintas.
- La corrección de D3 no se activó.

## Evidencia

- `salida/resumen.json`: registros, recuento y contabilidad.
- `salida/R{1,2,3}/<caso>/`: respuesta HTTP, resultado interno, log y llamadas de cada turno.
- `salida/R*/servidor.log` y `registro/`: un servidor por ronda.
- `consola.txt` y las comprobaciones de zona.
