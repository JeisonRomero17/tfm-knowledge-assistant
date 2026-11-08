# Revalidación de `referencia_r8` con el LLM: plan (NO EJECUTADO, sin autorizar)

> **Actualizado el 2026-11-08:** los límites finales, las dos rutas de C5b y el contraste de E6 bajo el contrato UTC están en `revalidacion_r8/PREPARACION.md`, que prevalece sobre este plan.

Fecha: 2026-11-08. Rama `cierre/pre-mediciones`. Código: `integracion/referencia_r8/indice.json`. Sin llamadas de pago hasta su autorización expresa.

**Por qué:** las validaciones de r7 no se trasladan a r8. Q4 cambia el prompt de toda revisión de operación SQL, la sesión en UTC cambia los hechos del revisor documental y el vínculo valor-fila
puede activar la corrección de síntesis.

## Qué ejercita cada caso

| Cambio de r8 | E3b | C5a → C5b | E6 | T1, T2 |
|---|---|---|---|---|
| Prompt de Q4 | sí | sí | sí | sí |
| Vínculo valor-fila en síntesis | sí, agrupación | sí, listado | sí, por agente | no: una fila |
| Sesión UTC y hecho del revisor | sesión | sesión | **sí: revisión documental** | sí |
| Instante en la respuesta | no | no | **sí** | **sí** |
| **Día actual comprobado** | no | no | **no**, usa `CURRENT_TIMESTAMP` sin reducir a fecha | **sí, solo aquí** |
| **Aviso de columna sin zona** | no | no | solo si usa otras columnas | **T2** |

**Por eso se añaden T1 y T2:** ningún caso existente pregunta por «hoy».

## Ejecuciones, en este orden

Cada ejecución, una sola vez, por `POST /api/query` con el servidor registrado en `127.0.0.1:8001`, sin `--reload` y con los 8 modelos validados. **El primer caso que no pase detiene todo lo que queda**: se conserva la evidencia y se
diagnostica; no se repite ni se corrige sin nueva autorización.

| # | Caso | Ejecuciones | Máx. intentos a OpenAI (con reintentos del SDK) | Tope efectivo | Esperado |
|---|---|---|---|---|---|
| 1 | **E3b** | 1 | 15 | 2,00 USD | 0,08-0,12 USD · ≈ 30 s |
| 2 | **C5a → C5b**, misma conversación | 1 secuencia, 2 turnos | 30 | 3,00 USD | 0,15-0,25 USD · ≈ 1 min |
| 3 | **T1 y T2**, conversaciones nuevas | 1 de cada | 30 | 2,50 USD | 0,10-0,20 USD · ≈ 1 min |
| 4 | **E6**, 3 conversaciones nuevas | 3, cada una solo si la anterior pasa | 60 | 3,50 USD | 0,70-1,30 USD · ≈ 6-10 min |
| | **Total** | **8 peticiones** | | **Global: 5,00 USD** | **≈ 1,05-1,90 USD** |

**Presupuesto efectivo:**
- El registrador comprueba cada intento **antes de enviarlo**, contra su peor caso: Sol ≈ 1,43-1,54 USD y mini ≈ 0,60 USD, porque producción no fija `max_output_tokens`. Un intento que no quepa no se envía y el caso falla.
- **Tope global de 5,00 USD:** el tope de cada fila es `mín(tope de la tabla, 5,00 − gasto registrado acumulado)`.
- Con un tope de 2,00 USD, un intento de Sol cabe mientras lo gastado no supere ≈ 0,57 USD; con 3,50 USD, ≈ 1,96 USD.
- Un intento sin `usage` se imputa a su peor caso.

## Preguntas

- **E3b:** `¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?`
- **C5a:** `Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.` **C5b:** `¿Y cuántas son en total?`
- **E6:** `Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».`
- **T1:** `¿Cuántos casos de Cobalto se crearon antes de hoy?`
- **T2:** `¿Cuántas facturas de Atlas se crearon antes de hoy?`

## Criterios (fijados de antemano)

**Comunes a todos:**
- Código = `referencia_r8` y log `[LLM CONFIG]` con perfil `validated`.
- HTTP 200 y respuesta publicada idéntica a la interna; `status` `success`, sin error ni error parcial, sin pasos fallidos.
- Ninguna entrada grabada contiene `missing_not_excluded`.
- `documentary_rules` con las mismas 4 filas: no hay extracción nueva.
- **`[SYNTHESIS VALUE BINDING]`:** ninguna contradicción en la respuesta publicada. Una contradicción corregida en el 2.º intento se informa, no suspende.

| Caso | Criterios propios |
|---|---|
| **E3b** | Los 7 de `validacion_e3b`, incluidas las parejas CLOSED → 2, IN_PROGRESS → 4 y OPEN → 4 |
| **C5a** | 12 criterios de H2: filas de la referencia, ninguna REJECTED, columnas pedidas y respuesta con cada fila |
| **C5b** | 11 criterios de H3: total 18, historial persistido y sin `LIMIT` |
| **E6** | Los 15 de la medición r7: contraste v6 completo con matriz 30/30 en UTC y Lima, contraejemplos, complementos 7/7 e identidad. Además, `temporal_reference` presente con su instante igual al mostrado en la respuesta |
| **T1** | Una herramienta `sql_query`, dominio `cobalto`, sin llamadas documentales. Resultado 40, igual a la consulta independiente. `day_basis = utc_transaction_day`, `day_verified = true` y la respuesta muestra `transaction_day_utc`. `columns_without_documented_zone` vacío si solo usa `created_at` |
| **T2** | Igual, dominio `atlas` y resultado 30. Si el SQL usa una columna temporal sin zona documentada, la respuesta la avisa y no la presenta como UTC |

**Sin criterio de aprobado, se informa:** latencia, reparaciones, forma del SQL, `no_comprobados` del vínculo y zonas aplicadas.

**Una aclaración no pasa.** En C5b la pregunta ya produjo una aclaración en otra ocasión: se registraría como «no pasa», sin continuar ni responderla automáticamente.

## Límites de esta revalidación

- **Son señales, no tasas:** una ejecución por caso, salvo E6.
- **T1 y T2 no distinguen un día de diferencia,** porque los datos son de septiembre de 2026: el resultado sería el mismo. La corrección del día la acredita `zona/comprobar_dia_utc.py`, con conexiones en otras zonas. T1 y T2 comprueban que el modelo usa una forma de día reconocida y que la respuesta la expone.
- **E6 mantiene la matriz en Lima,** más exigente que r8, cuya sesión siempre es UTC. Un SQL sin `AT TIME ZONE` correcto en UTC la suspendería: se mantiene el criterio y se diagnosticaría.
- **El vínculo solo se activará si el modelo se equivoca,** poco probable en estos casos: su eficacia está acreditada por las pruebas sin red, no por esta revalidación.

## Antes de ejecutar

- Puerto 8001 libre y PostgreSQL activo; frontend y puerto 8000 sin tocar.
- Arnés `revalidacion_r8`, por preparar: reutiliza `validar_http.py` y su registrador sin cambios, añade los criterios nuevos, y se prueba sin red con respuestas grabadas antes de pedir autorización.
- Escrituras: 8 filas en `conversation_turns`.
