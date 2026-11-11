# Revalidación de la batería sobre `referencia_r16`: resultado de la ejecución única

Fecha: 2026-11-11, desde las 20:40 UTC. Autorizada sobre la congelación de `8880be2`, registrada en `9e06c83`, en el entorno activo. Durante la ejecución no se cambió el código, ni las preguntas, ni los criterios, ni los resultados esperados, y no hubo repeticiones.

**Resultado: incompleta. Se detuvo en R1, en C2, porque la cuenta de OpenAI se quedó sin saldo (`429 insufficient_quota`).** No es un fallo del sistema ni del ejecutor. Las comprobaciones previas (congelación, código, modelos, referencias, fuentes, puerto y zona) cumplieron todas.

## Por qué se detuvo

1. En C1, las tres peticiones al planificador (`QueryPlan`) devolvieron `429 insufficient_quota`. Eran el intento original y los dos reintentos internos del SDK de OpenAI; el arnés no añade reintentos.
2. El registrador anota un intento sin respuesta por su **peor caso** (0,60 USD cada uno), así que el gasto contable de la ronda subió a 2,68 USD.
3. En C2, el siguiente intento superaba el límite de 3,00 USD de la ronda y el registrador lo rechazó (`[REGISTRADOR LIMITE]`). La batería se detuvo, como estaba previsto.

| Medida | Valor |
|---|---|
| Peticiones HTTP | 18 de 75 |
| Intentos | 102 de 600: 99 con respuesta y 3 con 429 |
| **Gasto real** (con el uso declarado) | **0,8627 USD** |
| Gasto contable del registrador | 2,6774 USD: los 3 intentos con 429 cuentan 1,8147 USD por su peor caso, sin gasto real |
| Rondas | R1 parcial; R2 y R3 no se ejecutaron |

**Para continuar hace falta recargar el saldo de la cuenta de OpenAI.** No se inició otra ejecución.

## Resultados de R1 (sobre 3 planificadas, solo R1 tiene datos)

| Caso | R1 | Ruta | Tiempo (s) | Coste (USD) | Batería anterior (`f10781d`), R1 · total |
|---|---|---|---|---|---|
| E3b | pasa | directa | 34,1 | 0,086 | pasa · 3/3 |
| C5a | pasa | directa | 30,0 | 0,062 | pasa · 3/3 |
| C5b | pasa | tras aclaración | 29,4 | 0,067 | pasa · 3/3 |
| P1 | **no pasa** | directa | 11,6 | 0,006 | pasa · 3/3 |
| P2 | pasa | directa | 22,6 | 0,054 | pasa · 3/3 |
| P3 | pasa | directa | 22,5 | 0,055 | pasa · 3/3 |
| P3b | pasa | tras aclaración | 26,0 | 0,064 | pasa tras aclaración · 2/3 |
| P4 | pasa | directa | 23,9 | 0,055 | pasa · 3/3 |
| P5 | pasa | directa | 21,4 | 0,055 | pasa · 3/3 |
| P6 | pasa | tras aclaración | 25,0 | 0,063 | pasa tras aclaración · 2/3 |
| P7 | **no pasa** | directa | 15,0 | 0,008 | no pasa · 0/3 |
| P8 | pasa | directa | 26,6 | 0,057 | pasa · 2/3 |
| E6 | pasa | directa | 105,2 | 0,231 | pasa · 3/3 |
| C1 | no pasa (429, sin saldo) | — | 8,0 | 0 real | pasa · 3/3 |
| C2 | no pasa (rechazado por el registrador) | — | 2,7 | 0 | pasa · 3/3 |
| C3, C4 | no ejecutados (parada) | — | — | — | pasa · 3/3 |

Recuento de R1 (corregido el 2026-11-11: la primera versión decía «9 éxitos directos», pero son 8):
- **8 éxitos directos:** E3b, C5a, P2, P3, P4, P5, P8 y E6.
- **3 éxitos tras aclaración:** C5b, P3b y P6. En total, 11 éxitos de 15 casos con resultado.
- **2 fallos del prototipo:** P1 y P7.
- **Error de cuota:** C1 recibió `429 insufficient_quota`. C2 no llegó a enviar nada: el registrador lo rechazó porque los 429 de C1 se contabilizaron por su peor caso. Es una consecuencia de la cuota, no un fallo del prototipo.
- **0 errores del evaluador.**
- **No ejecutados:** C3 y C4 en R1, y los 34 pares de R2 y R3 (`no_ejecutado_parada`).

**E6:** pasó sin reparación de SQL, con 10 llamadas, 105,2 s y 0,231 USD. En la batería anterior: R1 91,4 s y 0,225 USD sin reparación; R2 y R3 con reparación, unos 190 s y 0,39 USD.

## Lo que muestra R1 sobre las correcciones (una ronda: señales, no tasas)

| Corrección | Se activó en real | Efecto observado |
|---|---|---|
| D10, keys nuevas frente a heredadas (P8) | Sí | El primer intento metió «hoy» en `status`. El mensaje nuevo indicó que era una key nueva, y la corrección quitó el periodo del statement. Pasa directa |
| `request_kind` (C5a, P7) | Sí, dos veces | En C5a se retiró `invoice_id` («Identificadores por defecto retirados») y el caso pasó. En P7 el plan también lo marcó como `default_identifier`, pero el paso falló antes (ver abajo) |
| Pasos previos como `previous_turn_step` (P3b, P6) | Sí, en las entradas del planificador | P3b y P6 pasaron tras aclaración, sin autodependencias |
| Revisor de la operación con `aspect_checks`, orden acreditado, agrupación degenerada | No se activaron en R1 | Ningún revisor rechazó y ningún caso necesitó reparación de SQL |

## Diagnóstico de los fallos del sistema (con la evidencia de `salida/R1/`)

**P7: cita no literal en el plan de salida (fallo nuevo en este caso).**
- El plan de salida citó un campo como «con su estado», pero la pregunta dice «… con su número y su estado».
- `plan_requested_output` exige que cada cita sea literal y, si no lo es, falla sin corrección. Es una validación anterior a r18 que no se tocó: «Un campo de salida no tiene una cita literal de la pregunta actual».
- El paso falló antes de llegar al filtro de campos, aunque el plan había marcado bien `invoice_id` como `default_identifier`.
- **Causa:** paráfrasis del modelo, que cosió «con su» a «estado», contra una validación literal sin corrección. P7 sigue sin pasar, ahora por otro motivo.

**P1: el revisor del estado del análisis rechaza con un motivo que dice que no hay defecto (fallo nuevo).**
1. El primer intento metió «creados» en `population`, y la guarda léxica lo rechazó con su corrección única.
2. El segundo intento fue revisado por `AnalysisStateReview` (`gpt-5.4-mini`), que devolvió `valid=false` con un único error: «… este criterio restringe correctamente la selección, pero no debe evaluarse como filtro independiente incorrecto; **no hay error de selección en este criterio**».
3. La corrección ya estaba consumida, así que el paso no se preparó.

Es el mismo patrón que se corrigió en el revisor de la operación (comprobaciones superadas anotadas como errores en un campo de texto libre), pero en otro revisor, cuyo esquema no se cambió (`errors: list[str]`).

**C1 y C2:** sin saldo en la cuenta de OpenAI; no dicen nada del sistema.

## Qué no se puede concluir

- R2 y R3 no se ejecutaron. Los resultados de P3b, P6 y P8 (1/1) y de P7 (0/1) son una sola observación por caso.
- El bloque B (C1–C4) no tiene ningún dato válido.
- Las correcciones del revisor de la operación, del orden acreditado y de la agrupación degenerada no se ejercitaron.

## Evidencia

- `salida/resumen.json`: registros, recuento y contabilidad.
- `salida/R1/<caso>/`: respuesta HTTP, resultado interno, log y llamadas de cada turno.
- `salida/R1/registro/` y `salida/R1/servidor.log`: entradas, respuestas y el log del servidor.
- `consola.txt` y las comprobaciones de zona.
