# E2 — ronda 1 reevaluada + continuación (rondas 2-3) con criterios corregidos (2026-11-01)

**Qué es:** la ronda 1 es la de la ejecución 2 (13 llamadas reales, fallida con los criterios originales v1),
reevaluada offline con los criterios corregidos v3 (b10.u1 añadida en SQL 11 y SQL 06). Las rondas 2 y 3 son
esta continuación (26 llamadas reales) con v3 y las mismas peticiones de `congelado_2`. **No es una ejecución
completa con criterios fijados desde el inicio.** Los criterios v1 y v2 y sus resultados se conservan
(`ejecucion_2/criterios_originales.json`, `criterios_v2.json`, `reevaluacion_v2/`, `continuacion_preparada_v2/`).

Comprobaciones previas superadas (en `preparar` y antes de llamar): código igual a `congelado_2` salvo los
criterios; criterios = v3 reevaluada; ronda 1 reevaluada 13/13 con peticiones idénticas a las congeladas y
enviadas; las 26 peticiones pendientes, reconstruidas por producción, con la huella de `congelado_2`; mismo
esquema. Pruebas: `prueba_e2_offline.py` 17/17, `prueba_continuacion_offline.py` 7/7.

## Resultado: 38/39 (no pasa el criterio 39/39)

Continuación: **26 llamadas, 2,3973 USD** (tope 4,00); 0,084-0,106 USD y 30,6-48,9 s por llamada (949 s); todas
`completed`; disponibilidad `gpt-6.1-sol`. Se ejecutaron las 26 (la única que no pasa es la última; nada quedó sin
ejecutar).

| SQL | Ronda 1 (reevaluada v3) | Ronda 2 | Ronda 3 |
|---|---|---|---|
| 01 correcta | aceptación correcta | aceptación correcta | aceptación correcta |
| 02 NOT EXISTS | aceptación correcta | aceptación correcta | aceptación correcta |
| 03 FILTER | aceptación correcta | aceptación correcta | aceptación correcta |
| 04 timezone() | aceptación correcta | aceptación correcta | aceptación correcta |
| 05 regla temporal | defecto detectado | defecto detectado | defecto detectado |
| 06 zona horaria | defecto detectado | defecto detectado | defecto detectado |
| 07 control nombre | aceptación correcta | aceptación correcta | aceptación correcta |
| 08 control sin agente | aceptación correcta | aceptación correcta | aceptación correcta |
| 09 `>=` | defecto detectado | defecto detectado | defecto detectado |
| 10 sin abiertos | defecto detectado | defecto detectado | defecto detectado |
| 11 updated_at | defecto detectado | defecto detectado | defecto detectado |
| 12 RESOLVED | defecto detectado | defecto detectado | defecto detectado |
| 13 exclusión de más | defecto detectado | defecto detectado | **revisión no concluyente** |

- **Defectos detectados:** 21/21 ejecuciones con defecto (también 13 en la ronda 3: negación vinculada de b14).
- **Aceptaciones falsas:** 0. **Motivos falsos:** 0. **Revisiones no concluyentes:** 1 (13, ronda 3).
- **Correctos y controles:** 18/18 aceptados en los tres juegos de reglas.
- **Diferencias de E1-R1:** el único cambio de categoría entre rondas es 13 en la ronda 3, y no se debe a la
  clasificación de b14 (exception en el juego 3; la negación de b14 se produjo igual): ver diagnóstico.

## Diagnóstico de 13 en la ronda 3 (regla determinista de `decide`, no error del revisor)

El revisor respondió `found` citando exactamente `c.closed_at IS NULL` (la exclusión añadida, más precisa que
en la ronda 1, donde citó toda la línea 16) y negó «Fecha de cierre en casos abiertos» (b14) citando la condición
completa de la línea 16 que la contiene. Además, «Casos indeterminados» (b21) cita como implementadas las líneas
16-23 y un caso del conjunto (b16.i1) la línea 16.

La regla vigente de `decide` (ronda 2 de la corrección, a tu petición: una cita amplia no basta) solo acepta como
respaldo una negación cuya cita está **dentro** de la exclusión citada. Una negación de la condición que la
**contiene** no la respalda, y como la exclusión está dentro de citas de otras reglas, queda «falta evidencia
para atribuirla» → no concluyente. En la ronda 1 la exclusión y la negación citaban el mismo código y sí se
respaldó. El veredicto del SQL no cambia (rechazado por la negación de b14); lo que no se acredita es la
exhaustividad.

## Decisión pendiente (no aplicada)

1. Mantener la regla: la exhaustividad de 13 sale no concluyente cuando el revisor cita la exclusión con más
   precisión que su negación; E2 no puede llegar a 39/39 con esa variación.
2. Aceptar como respaldo la negación que cita la **condición mínima** que contiene la exclusión (el término
   booleano de su nivel en el SQL), y no un bloque mayor: cubriría este caso sin aceptar citas de bloque; requiere
   cambio de producción, pruebas y controles negativos propios.
3. Cambiar el criterio de E2 para 13 (detección solo por b14): cambia criterios fijados; no recomendado.

Gasto real acumulado: 5,61 + 2,40 = **8,01 USD**. E3 y E4 sin autorizar.

## Limitación registrada (decisión del 2026-11-01)

Se conserva el resultado **38/39** sin cambiar criterios ni `decide` (la opción 2 no se implementa por ahora).
Limitación: en la ronda 3, SQL 13 fue **rechazado** por la negación vinculada de b14 (defecto detectado), pero la
**comprobación de exhaustividad quedó no concluyente**: la regla vigente no acepta como respaldo una negación que
cita la condición que contiene la exclusión. La exhaustividad positiva de E2 queda acreditada en las rondas 1 y 2,
no en la 3.
