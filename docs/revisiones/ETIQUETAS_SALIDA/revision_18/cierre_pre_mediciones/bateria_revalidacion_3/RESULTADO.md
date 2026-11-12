# Tercera revalidación sobre `referencia_r19`: resultado de la ejecución única

Fecha: 2026-11-12, desde las 01:02 UTC. Autorizada sobre la congelación de `90197e7`, registrada en `be9a949`, en el entorno activo. Durante la ejecución no se cambió el código ni los criterios, y no hubo repeticiones; solo actuaron las correcciones y reparaciones previstas en el código congelado.

**Resultado: completa, sin paradas. 50 de 51.** Batería original: 45/51. Segunda revalidación: 47/51.

| Medida | Valor | Límite |
|---|---|---|
| Comprobaciones previas | Todas cumplen: congelación, código, modelos, referencias, reglas, fuentes, puerto y zona. Unas 23 h de margen hasta las 00:00 UTC | |
| Rondas | 3 de 3, el mismo día UTC | |
| Peticiones HTTP | 57 | 75 |
| Intentos a OpenAI | 376 (R1 128, R2 125, R3 123); 0 reintentos del SDK y 0 rechazados | 600; 200 por ronda |
| **Coste** | **3,5937 USD** (R1 1,295; R2 1,242; R3 1,057) | 5,50 USD; 3,00 por ronda |

El coste supera el previsto (3,1–3,4 USD) por E6: dos de sus tres rondas necesitaron reparación, unos 0,41 USD cada una.

## Resultados por caso (sobre 3)

| Caso | Ahora | Directos | Tras aclaración | Fallos | Tiempos (s) | Coste (USD) | Rev. 2 | Batería |
|---|---|---|---|---|---|---|---|---|
| E3b | 3/3 | 3 | 0 | 0 | 31,2 · 42,7 · 44,8 | 0,211 | 3/3 | 3/3 |
| C5a | 3/3 | 3 | 0 | 0 | 26,2 · 27,9 · 28,4 | 0,182 | 3/3 | 3/3 |
| C5b | 3/3 | 3 | 0 | 0 | 23,9 · 24,9 · 24,9 | 0,183 | 3/3 | 3/3 |
| **P1** | **3/3** | 3 | 0 | 0 | 23,4 · 24,1 · 24,7 | 0,170 | 2/3 | 3/3 |
| P2 | 3/3 | 3 | 0 | 0 | 23,6 · 24,3 · 24,6 | 0,169 | 3/3 | 3/3 |
| P3 | 3/3 | 3 | 0 | 0 | 23,1 · 23,2 · 28,2 | 0,168 | 3/3 | 3/3 |
| P3b | 3/3 | 0 | 3 | 0 | 27,1 · 27,1 · 29,0 | 0,199 | 3/3 | 2/3 |
| P4 | 3/3 | 3 | 0 | 0 | 21,1 · 22,1 · 26,6 | 0,169 | 3/3 | 3/3 |
| P5 | 3/3 | 3 | 0 | 0 | 24,5 · 25,5 · 26,4 | 0,170 | 3/3 | 3/3 |
| **P6** | **3/3** | 0 | 3 | 0 | 27,0 · 27,2 · 28,6 | 0,195 | 1/3 | 2/3 |
| P7 | 3/3 | 3 | 0 | 0 | 26,5 · 27,6 · 28,1 | 0,182 | 3/3 | 0/3 |
| **P8** | **3/3** | 3 | 0 | 0 | 23,8 · 24,0 · 29,9 | 0,168 | 2/3 | 2/3 |
| **E6** | **2/3** | 2 | 0 | 1 (R1) | 114,7 · 205,9 · 207,0 | 1,069 | 3/3 | 3/3 |
| C1 | 3/3 | 3 | 0 | 0 | 22,3 · 22,9 · 23,5 | 0,162 | 3/3 | 3/3 |
| C2 | 3/3 | 3 | 0 | 0 | 22,0 · 23,1 · 23,2 | 0,156 | 3/3 | 3/3 |
| C3 | 3/3 | 3 | 0 | 0 | 13,7 · 14,5 · 15,3 | 0,021 | 3/3 | 3/3 |
| C4 | 3/3 | 3 | 0 | 0 | 8,0 · 9,3 · 9,4 | 0,020 | 3/3 | 3/3 |
| **Total** | **50/51** | **44** | **6** | **1** | | | 47/51 | 45/51 |

- **Éxitos:** 44 directos y 6 tras aclaración (P3b ×3 y P6 ×3).
- **Fallos del prototipo:** 1 (E6 en R1).
- Sin errores del evaluador, de cuota ni casos no ejecutados.

## E6: latencia, coste y reparaciones

| Ronda | Resultado | Tiempo (s) | Llamadas | Coste (USD) | Reparación de SQL |
|---|---|---|---|---|---|
| R1 | **No pasa** | 207,0 | 14 | 0,414 | Sí; el SQL reparado se rechazó por el mismo motivo |
| R2 | Pasa | 205,9 | 14 | 0,417 | Sí; el SQL reparado pasó y dio la referencia |
| R3 | Pasa | 114,7 | 11 | 0,237 | No (forma `CASE … END > INTERVAL '8 hours'`) |

Reparaciones de E6 por ejecución: batería 2 de 3, segunda revalidación 1 de 3, ahora 2 de 3.

## Activaciones de las correcciones

| Corrección | Activaciones |
|---|---|
| **Corrección del planificador** (identidad y dependencias) | **0.** Ninguno de los 54 planes tuvo autodependencias, así que no hubo ninguna llamada adicional |
| Periodo acreditado para el revisor del estado | Llegó en las revisiones con periodo (8 por ronda). **P1 3/3**, sin rechazos del revisor |
| D10 con keys mixtas | 0 paradas por la guarda («La corrección eliminó…»). **P8 3/3** |
| Retirada del campo de selección | 2 (P7 y C5a); P7 3/3 con la proyección exacta |
| Agrupación degenerada, orden acreditado, revisión contradictoria | 0 |
| Reparaciones de SQL | 3: E6 en R1 y R2, y E3b en R1 (ver abajo) |

## Diagnóstico del fallo (E6, R1) con la evidencia de `salida/R1/E6/`

Sin cambios de código ni otra ejecución.

1. **SQL generado.** Comparó el tiempo transcurrido, un `CASE` con ramas por estado y `ELSE NULL`, con **otro `CASE`**: el objetivo de SLA por prioridad (`> CASE WHEN c.priority = 'CRITICAL' THEN INTERVAL '2 hours' … END`).
2. **Revisión documental por regla** (`gpt-6.1-sol`): 7 errores de revisión, todos «Condición documental indeterminada» sobre las fechas ausentes o inconsistentes. La exclusión de esos casos depende del NULL residual, y `filter_contexts` daba `null_propagation: unknown`. La verificación solo acredita `valor <op> constante` (un número o `INTERVAL '<literal>'`), no la comparación con otro `CASE`.
3. **Reparación única** (plantilla explícita): mantuvo la misma forma, `(__formula_1__ > __formula_2__) IS TRUE`. Se rechazó por el mismo motivo y el paso falló («respuesta parcial»).

**Clasificación:** limitación ya conocida de la acreditación documental. El código de hechos, reglas y reparación explícita no ha cambiado desde r15. Ninguna de las correcciones de r16 a r19 interviene. R3 usó la forma verificable y pasó sin reparación; R2 la alcanzó con la reparación.

## Hallazgo sin fallo: E3b en R1

El revisor de la operación declaró `requested_entity` con `status=defect` en `aspect_checks` y como issue, con el motivo «Agrupar por c.status es correcto…; **no hay defecto** de entidad solicitada». La coherencia tipada no lo detecta, porque el estado y el issue coinciden y no se lee el texto. Bloqueó, la reparación única reenvió el SQL y la nueva revisión lo aceptó. Coste: una reparación (unos 13 s).

Es el mismo patrón de contradicción, ahora en el **valor del estado**: la estructura reduce el problema, pero no lo elimina.

## Evidencia

- `salida/resumen.json`: registros, recuento y contabilidad.
- `salida/R{1,2,3}/<caso>/`: respuesta HTTP, resultado interno, log y llamadas.
- `salida/R*/registro/` y `salida/R*/servidor.log`: entradas, respuestas y logs.
- `consola.txt`.
