# E2 — ejecución única (2026-11-01): resultado y diagnóstico

Autorización: una ejecución tal como estaba congelada; ≤ 39 llamadas; ≤ 8,00 USD; Sol medium; 32 000 tokens;
sin reintentos. Sin cambios de código, entradas ni criterios durante ni después. Evidencia completa en
`salida/` (entradas, respuestas completas sin claves, objetos parseados, `r1_*.json`, `resumen.json`).

## Resultado oficial: no pasa (ronda 1: 9/13; parada al terminarla)

13 llamadas, **1,0050 USD** (cota), 28,9-43,8 s por llamada (483 s). Disponibilidad `gpt-6.1-sol`; ninguna
respuesta incompleta. Rondas 2 y 3 (juegos de reglas 2 y 3, 26 ejecuciones) **no realizadas**: no se midió el
efecto de las diferencias de E1-R1 (b8.i1 y b14 como exception, b13 partida, b16.i1 con otro objetivo).

| SQL (juego 1) | Categoría | Negaciones (atribución por unidades) | Errores de la revisión |
|---|---|---|---|
| 01 correcta | aceptación correcta | — | — |
| 02 NOT EXISTS | aceptación correcta | — | — |
| 03 FILTER | aceptación correcta | — | — |
| 04 timezone() | aceptación correcta | — | — |
| 05 regla temporal | **no concluyente** | defecto b16.i2; consecuencias b8.i5, b21 | b11 y b12 indeterminadas |
| 06 zona horaria | defecto detectado | defecto b12 | — |
| 07 control nombre | aceptación correcta | — | — |
| 08 control sin agente | **no concluyente** | — | b11 y b12 indeterminadas |
| 09 `>=` | defecto detectado | defecto b8.i3; consecuencia b10 | — |
| 10 sin abiertos | **no concluyente** | defecto b8.i1; consecuencias b10, b14 | b11 y b12 indeterminadas |
| 11 updated_at | defecto detectado | defectos b8.i2, b8.i4; consecuencia b7 | — |
| 12 RESOLVED | defecto detectado | defecto b18; consecuencia b21 | — |
| 13 exclusión de más | **no concluyente** | defecto b14 (+ exclusión de más correcta) | exhaustividad «explicada» por otra regla |

- **Defectos omitidos:** ninguno (los 7 SQL con defecto tienen una negación vinculada en su unidad).
- **Motivos falsos:** ninguno (todas las negaciones caen en unidades de defecto o consecuencia admitidas).
- **Revisiones no concluyentes:** 4 (05, 08, 10, 13), con dos causas distintas.

## Diagnóstico

### Causa 1 — error del arnés de E2 (mío): no reproducía las entradas de producción

Producción llama a `validate_sql_operation` con `schema = get_domain_schema(domain)` (dict) cuando el contexto
es texto (`sql_semantic_validator_service.py:1377` y `:1208`). El arnés pasó `build_sql_context(domain)` (texto)
a `_operation_facts` y a `build_check_request`. Consecuencias, en las 13 peticiones:

1. `verified_facts.temporal_context` = `{"status": "unknown", "reason": "'str' object has no attribute 'get'"}`.
   Con el dict de producción da `CURRENT_TIMESTAMP → transaction_start`, el ejecutor y cada referencia a fechas
   sin zona con o sin `AT TIME ZONE` (comprobado sin LLM para 01, 05, 06, 08 y 10).
2. `grouping_identity` también se degradó; `schema` llegó como texto, no como el dict de producción.

En 05, 08 y 10 el revisor dejó **indeterminadas** «Instante de referencia» (b11) y «Zona horaria» (b12)
alegando exactamente que `temporal_context` era unknown; en los otros 10 las decidió igualmente. Esas 3
revisiones no concluyentes se deben al arnés. **Ningún resultado de esta ejecución (tampoco los 9 que pasan)
prueba la comprobación con las entradas de producción.**

Por qué no lo detectaron las pruebas: `test_requests_are_those_of_production…` comparaba `check_rules` con las
mismas entradas del arnés, no con las que construye `validate_sql_operation`; ninguna prueba exigía un
`temporal_context` resuelto.

### Causa 2 — producción (`decide`, revisión 18): una exclusión de más correcta se convierte en no concluyente

En 13 el revisor respondió `found` con el código exacto de la exclusión (línea 16,
`… c.closed_at IS NULL …`) y la situación correcta. Pero marcó «Casos indeterminados» (b21) como implemented
citando todo el WHERE (líneas 16-23), que contiene esa línea. `_explained` acepta como explicación que el código
citado esté **dentro** de un fragmento de otra regla implementada, así que `decide` lo clasificó como «aplica
filtros del usuario u otras reglas documentales» (error de la revisión). La regla de contención es demasiado
amplia: cualquier cita extensa de otra regla «explica» la exclusión. No acepta nada indebido (el SQL sigue
rechazado por b14), pero impide acreditar la exhaustividad. No depende del arnés.

## Propuestas (no aplicadas; requieren tu decisión)

1. **Arnés (causa 1):** construir esquema y hechos como `validate_sql_operation` (`get_domain_schema`), con una
   prueba que compare la petición con la que produce el recorrido de producción y exija `temporal_context`
   resuelto; recongelar (nuevas huellas) y repetir E2 completa con nueva autorización. Sin cambios de producción.
2. **Producción (causa 2), a decidir:** a) que solo expliquen una exclusión de más los fragmentos del usuario y
   los de los miembros del conjunto, o los de otra regla solo si la cita es esa misma condición (no un bloque que
   la contiene); b) dejarlo como está y aceptar que la exhaustividad positiva salga no concluyente (13 fallaría
   siempre que otra regla cite el bloque). La opción a) cambia una regla determinista de `decide`: necesita
   pruebas y controles negativos propios.

Gasto real acumulado: 3,43 + 1,00 = **4,44 USD**. E3 y E4 sin autorizar.
