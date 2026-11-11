# Segunda revalidación sobre `referencia_r17`: resultado de la ejecución única

Fecha: 2026-11-11, de 22:21 a unos 23:00 UTC. Autorizada sobre la congelación de `2ea8102`, registrada en `460553e`, en el entorno activo y con el saldo recargado. Durante la ejecución no se cambió el código ni los criterios, y no hubo repeticiones ni reintentos.

**Resultado: completa, sin paradas. 47 de 51** (la batería sobre `f10781d` dio 45 de 51).

| Medida | Valor | Límite |
|---|---|---|
| Comprobaciones previas | Todas cumplen: código, congelación, modelos, referencias, reglas, fuentes, puerto y zona | |
| Rondas | 3 de 3, el mismo día UTC | |
| Peticiones HTTP | 58 | 75 |
| Intentos a OpenAI | 354 (R1 116, R2 127, R3 111); 0 reintentos del SDK y 0 rechazados | 600; 200 por ronda |
| **Coste** | **3,0625 USD** (R1 1,035; R2 1,139; R3 0,889) | 5,50 USD; 3,00 por ronda |

## Resultados por caso (sobre 3)

| Caso | Éxitos | Directos | Tras aclaración | Fallos | Tiempos (s) | Coste (USD) | Antes (`f10781d`) |
|---|---|---|---|---|---|---|---|
| E3b | 3/3 | 3 | 0 | 0 | 31,8 · 38,6 · 42,2 | 0,174 | 3/3 |
| C5a | 3/3 | 3 | 0 | 0 | 25,6 · 26,9 · 27,4 | 0,182 | 3/3 |
| C5b | 3/3 | 2 | 1 | 0 | 24,8 · 25,0 · 30,4 | 0,188 | 3/3 |
| **P1** | **2/3** | 2 | 0 | 1 (R2) | 10,8 · 22,0 · 25,7 | 0,119 | 3/3 |
| P2 | 3/3 | 3 | 0 | 0 | 22,4 · 24,5 · 25,8 | 0,167 | 3/3 |
| P3 | 3/3 | 3 | 0 | 0 | 20,5 · 23,3 · 24,6 | 0,169 | 3/3 |
| **P3b** | **3/3** | 0 | 3 | 0 | 24,5 · 27,8 · 30,7 | 0,198 | 2/3 |
| P4 | 3/3 | 3 | 0 | 0 | 23,1 · 24,6 · 26,5 | 0,169 | 3/3 |
| P5 | 3/3 | 3 | 0 | 0 | 21,2 · 22,9 · 24,3 | 0,169 | 3/3 |
| **P6** | **1/3** | 0 | 1 | 2 (R1, R3) | 9,3 · 9,9 · 30,0 | 0,079 | 2/3 |
| **P7** | **3/3** | 3 | 0 | 0 | 26,1 · 26,4 · 27,3 | 0,182 | **0/3** |
| **P8** | **2/3** | 2 | 0 | 1 (R3) | 10,9 · 25,4 · 26,0 | 0,120 | 2/3 |
| E6 | 3/3 | 3 | 0 | 0 | 87,7 · 95,2 · 158,0 | 0,794 | 3/3 |
| C1 | 3/3 | 3 | 0 | 0 | 24,4 · 24,6 · 47,5 | 0,162 | 3/3 |
| C2 | 3/3 | 3 | 0 | 0 | 20,6 · 21,8 · 22,5 | 0,155 | 3/3 |
| C3 | 3/3 | 3 | 0 | 0 | 14,9 · 16,2 · 16,6 | 0,020 | 3/3 |
| C4 | 3/3 | 3 | 0 | 0 | 9,2 · 9,3 · 10,8 | 0,016 | 3/3 |
| **Total** | **47/51** | **42** | **5** | **4** | | | 45/51 (39 + 6) |

Fallos del prototipo: 4 (P1 en R2, P6 en R1 y R3, P8 en R3). Errores del evaluador: 0. Error de cuota: ninguno. No ejecutados: ninguno.

**Seguimientos:**
- **C5b:** 3/3, dos directos y uno tras aclaración.
- **P3b:** 3/3, los tres tras aclaración.
- **P6:** 1/3. Las tres veces pidió aclarar, y las dos fallidas fallaron después de la respuesta fijada.
- **P8:** 2/3.

**E6, latencia, coste y reparaciones:**

| Ronda | Tiempo (s) | Llamadas | Coste (USD) | Reparación de SQL |
|---|---|---|---|---|
| R1 | 95,2 | 10 | 0,229 | No |
| R2 | 158,0 | 14 | 0,355 | Sí, una: la revisión por regla fue no concluyente («condición documental indeterminada» sobre fechas que faltan). El SQL reparado pasó y dio la referencia |
| R3 | 87,7 | 10 | 0,210 | No |

En la batería anterior, E6 necesitó la reparación en 2 de 3 rondas; aquí, en 1 de 3.

## Efecto de las correcciones (3 observaciones por caso: señales, no tasas)

| Corrección | Observado |
|---|---|
| Citas por tramo (P7) | Todos los planes de salida usaron `request_span` y ninguno falló por la cita. **P7 3/3**, antes 0/3, con la proyección exacta `invoice_number, status` |
| Retirada del campo de selección | Retiró `invoice_id` en P7 (R2 y R3) y en C5a (R3) |
| `request_kind` | No hizo falta: ningún plan marcó un identificador por defecto junto a campos pedidos |
| Revisor del estado tipado (P1) | Lo usó en todas las revisiones (`criterion_checks` y `defects`). Ninguna revisión contradictoria |
| D10, keys nuevas | Actuó en P8; pasó en R1 y R2, y en R3 la corrección quitó la key entera (ver abajo) |
| Pasos previos como `previous_turn_step` | Ningún `step_id` de turnos previos en los contextos. Aun así, 2 de los 7 planes de respuesta fijada declararon una autodependencia |
| Orden acreditado, agrupación degenerada, revisor de la operación con `aspect_checks` | No se activaron: ningún revisor de la operación rechazó y solo hubo una reparación de SQL (E6 en R2, de origen documental) |

**Observación de calidad sin efecto en el resultado:** en R2 P7, el plan asignó la cita «número» (palabra 11) a la columna `status`. El SQL proyectó igualmente `invoice_number` y `status`, y el caso pasó. El tramo garantiza que la cita es literal, no que la columna sea la correcta.

## Diagnóstico de los cuatro fallos (evidencia en `salida/`)

No se cambió ningún código ni se inició otra ejecución.

| Ronda y caso | Etapa | Qué pasó | Clasificación |
|---|---|---|---|
| R1 P6 y R3 P6 | Planificador, tras la respuesta fijada (`PendingClarificationPlan`) | `step_1` con `depends_on: ["step_1"]`. El contexto ya no tenía ningún `step_id` de turnos previos (0; 3 `previous_turn_step`) y ningún dato de la petición menciona `depends_on`. La validación del plan lo rechazó | **Autodependencia del planificador (`gpt-5.4-mini`).** El rechazo actuó como se diseñó; la corrección del contrato no la evitó. Aparece en 2 de los 7 planes de respuesta fijada, y antes en 1 de 6 |
| R2 P1 | Revisor del estado, en la corrección única | El primer intento puso «creados» en `population` y la guarda léxica lo rechazó. En la corrección, el revisor marcó `date_scope` («Creados hoy») como `defect` en `criterion_checks` y en `defects`, con el motivo de que el periodo corresponde a la salida y no a la selección | **Juicio erróneo del revisor**, declarado de forma coherente con el contrato nuevo (no es una contradicción). La misma key pasó la revisión en R1 y R3 |
| R3 P8 | Intérprete del estado, en la corrección de D10 | El primer intento puso `status`: «Casos abiertos hoy.». El rechazo de D10 indicó que, si la key contiene otro criterio, se quite el periodo del statement. La corrección **eliminó la key `status` entera**, y el revisor marcó correctamente la restricción ausente «abiertos» | **Sobrecorrección del intérprete.** El revisor acertó: es un defecto real y se bloqueó |

**Posibles correcciones, para decidir (no implementadas):**
1. **Autodependencia (P6).**
   - Opción a: una corrección única del planificador ante un error de identidad del plan. Sería una llamada más a `gpt-5.4-mini` (unos 0,002 USD y 2–3 s), solo cuando ocurre.
   - Opción b: rechazarla en el esquema. No es posible directamente, porque los identificadores los crea el propio modelo.
2. **Juicio del revisor sobre el periodo (P1).** El revisor podría recibir los periodos que el backend acredita desde el texto del usuario (`accredited_temporal_bound`), igual que el de la operación recibe el orden acreditado, para que no los trate como salida. Sin llamadas adicionales.
3. **Sobrecorrección de D10 (P8).** El backend ya sabe si la cita de la key contiene algo más que el periodo («están abiertos hoy»). El mensaje podría decir, por key, «conserva `status` y quita solo «hoy» de su statement», en lugar de la regla condicional. Sin llamadas adicionales.

Cualquiera de ellas cambia el código medido y obliga a congelar de nuevo.

## Evidencia

- `salida/resumen.json`: registros, recuento y contabilidad.
- `salida/R{1,2,3}/<caso>/`: respuesta HTTP, resultado interno, log y llamadas de cada turno.
- `salida/R*/registro/` y `salida/R*/servidor.log`: entradas, respuestas y logs.
- `consola.txt`.
