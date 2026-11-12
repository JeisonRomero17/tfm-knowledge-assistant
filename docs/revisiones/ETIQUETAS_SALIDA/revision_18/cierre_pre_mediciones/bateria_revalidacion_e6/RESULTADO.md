# Revalidación centrada en E6 sobre `referencia_r20`: resultado de la ejecución única

Fecha: 2026-11-12, desde las 02:57 UTC. Autorizada sobre la congelación de `b73f7b6`, registrada en `30f0cda`. Durante la ejecución no se cambió el código ni los criterios, y no hubo repeticiones.

**Resultado: completa, sin paradas. 7 de 7 (E3b 1/1 y E6 6/6), todos directos y sin reparaciones.**

**La forma afectada por r20 no apareció en ninguna de las 6 ejecuciones de E6.** La comprobación nueva no se activó, así que esta ejecución **no la valida en real**.

| Medida | Valor | Límite |
|---|---|---|
| Comprobaciones previas | Todas cumplen: congelación (plan, código y arnés), código igual a `referencia_r20`, modelos validados, reglas, referencias, puerto 8001 libre y zona. 21 h de margen hasta el cambio de día UTC | |
| Peticiones HTTP | 7 | 10 |
| Intentos a OpenAI | 68; 0 reintentos del SDK y 0 rechazados | 110 |
| Coste | **1,4409 USD** | 3,50 USD |

## Cada E6

| Caso | Forma del SQL | ¿Comparación con CASE? | `null_propagation` recibida por el revisor | Comprobación nueva | Revisión por regla (errores de SQL / de revisión) | Revisión de operación | Reparaciones | Resultado | Tiempo | Llamadas | Coste |
|---|---|---|---|---|---|---|---|---|---|---|---|
| E6_1 | Booleana: `(abiertos … > INTERVAL '8 hours') OR (cerrados … > INTERVAL '8 hours')`, sin CASE de filtro | No | No aplica (sin CASE con residuo) | No activada | 0 / 0 | Válida | 0 | Pasa | 102,7 s | 10 | 0,223 USD |
| E6_2 | `CASE … ELSE NULL END > INTERVAL '8 hours'` | No | `verified`, `interval_literal` (forma de M1, r7) | No activada | 0 / 0 | Válida | 0 | Pasa | 114,0 s | 10 | 0,242 USD |
| E6_3 | Booleana con OR | No | No aplica | No activada | 0 / 0 | Válida | 0 | Pasa | 106,5 s | 10 | 0,223 USD |
| E6_4 | `CASE … ELSE NULL END > INTERVAL '8 hours'` | No | `verified`, `interval_literal` | No activada | 0 / 0 | Válida | 0 | Pasa | 124,3 s | 10 | 0,223 USD |
| E6_5 | `CASE … ELSE NULL END > INTERVAL '8 hours'` | No | `verified`, `interval_literal` | No activada | 0 / 0 | Válida | 0 | Pasa | 116,0 s | 10 | 0,220 USD |
| E6_6 | Booleana con OR | No | No aplica | No activada | 0 / 0 | Válida | 0 | Pasa | 107,2 s | 10 | 0,222 USD |

- **E6 en conjunto:** 6/6, sin reparaciones y sin «Condición documental indeterminada». Tiempos de 102,7 a 124,3 s (mediana de unos 110 s), coste total 1,354 USD.
- **Contraste:** las 6 respuestas coinciden con la referencia v6 en los datos actuales (Luis Mendoza 4, Diego Salazar 3, José Castro 3) y en la matriz 30/30 en UTC.
- **E3b:** pasa directo, sin reparación (36,0 s, 8 llamadas, 0,087 USD).

## Activación y efecto

- **Activación** (que el revisor reciba `compared_with: case_of_…`): **0 de 6.** El modelo no generó la comparación con un CASE de objetivos.
  - En las 9 ejecuciones de E6 de las baterías anteriores había aparecido en 3.
  - Aquí, las 6 ejecuciones se repartieron entre la forma booleana (3) y la comparación con `INTERVAL '8 hours'` (3). Esta última ya la acreditaba M1 desde r7 y r20 no la cambia; las pruebas de conservación lo comprueban.
- **Efecto:** no medible en esta ejecución. Que las 6 pasaran sin reparación **no se puede atribuir a r20**, porque ninguna usó la forma nueva.
- **Lo que no acredita, en ningún caso, la comprobación:** un `null_propagation` `verified` solo acredita que las filas sin rama aplicable no pasan el filtro. No acredita que las constantes de SLA ni las condiciones WHEN sean las documentadas; eso lo decide la revisión por regla, unidad por unidad. Aquí esa revisión no encontró defectos en ninguna de las 6 (0 errores de SQL y 0 de revisión), y el contraste con la referencia v6 lo confirma para los datos actuales y la matriz.
- No se añadieron llamadas para forzar la forma.

## Estado

- La corrección r20 está probada offline (1689 pruebas; mutantes 15/16, más 1 equivalente) y en solo lectura sobre los SQL reales de la tercera revalidación, pero **no está validada en real**.
- La corrección del planificador (r19) sigue sin validar en real.
- La reparación innecesaria de E3b en la tercera revalidación sigue documentada como limitación de eficiencia. En esta ejecución, E3b no la repitió.

## Evidencia

- `salida/resumen.json`: registros, recuento y contabilidad.
- `salida/R1/<caso>/`: respuesta HTTP, resultado interno, log, llamadas, SQL y contraste.
- `salida/R1/registro/`: entradas y respuestas de cada intento.
- `salida/R1/servidor.log`.
- `analisis_e6.json`: tabla por E6 generada por `analizar_e6.py`, solo lectura sobre `salida/`.
- `consola.txt`.
