# E3b con referencia_r7: preparación de la ejecución única

> **Ejecutada una vez el 2026-11-06 y aprobada, 7/7:** `RESULTADO.md`. Este documento se conserva como la preparación vigente entonces.

Fecha: 2026-11-05. Requiere autorización expresa. C1 y C2 no se incluyen, por decisión. Por qué basta este caso:
`../afectacion_casos/AFECTACION.md`.

**Qué valida:** una consulta SQL agrupada, sin documentación, con el código vigente. E3b solo se ha ejecutado con `congelado_r3`, y su
única exposición a r4-r7 es el texto añadido al prompt del intérprete (+849 caracteres).

**Qué no valida:** una ejecución es una señal, no una tasa. No recorre la documentación, ni la comprobación por regla, ni M1.

## Solicitud exacta

Una sola petición, en una conversación nueva (sin `conversation_id`):

```http
POST http://127.0.0.1:8001/api/query
{"question": "¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?"}
```

## Criterios (fijados de antemano)

Pasa solo si se cumplen los 7. Los 5 primeros son `comprobar_e3.evaluate_e3b`, sin cambios.

| Criterio | Exige |
|---|---|
| `sin_error` | la petición termina sin error |
| `estado_success` | `status` es `success` |
| `sin_paso_fallido` | ningún paso falla |
| `sin_llamadas_documentales` | ninguna llamada de extracción o comprobación de reglas |
| `resultado_igual_referencia` | las filas son iguales a la referencia congelada: `CLOSED` 2, `IN_PROGRESS` 4, `OPEN` 4 |
| `respuesta_empareja_estado_total` | la respuesta empareja CLOSED → 2, IN_PROGRESS → 4 y OPEN → 4, sin formato fijo (lista, tabla o frase; número antes o después). Rechaza totales intercambiados. Sustituye a la comprobación de presencia de `evaluate_e3b` |
| `respuesta_http_publicada` | HTTP 200, `status` `success`, sin error, y la respuesta publicada no está vacía y coincide con la registrada |

**Emparejamiento conservador:** cada estado se une al número más cercano de su cláusula. Un empate, varios estados con números en una
cláusula (`CLOSED e IN_PROGRESS tienen 2 y 4`), una coma entre estado y total (`en OPEN, cuatro`) o menciones contradictorias no se aceptan: una respuesta correcta con esa redacción haría
fallar el criterio y se revisaría a mano, sin repetir la ejecución.

**La reparación no invalida el caso.** Si hay una, se informa como dato, pero no es un criterio.

## Límites

| Límite | Valor |
|---|---|
| Peticiones | **1**; sin repetición automática, también si falla |
| Intentos a OpenAI | **máximo 15**, contando los reintentos del SDK |
| Presupuesto | **tope 2,00 USD**, con la contabilidad conservadora del registrador |
| Esperado | **≈ 0,05-0,10 USD** y ≈ 30-60 s, más ≈ 10-15 s de arranque (grabación con `congelado_r3`: 8 llamadas, 0,0524 USD, 34,9 s) |

**Cómo actúa el tope:** antes de cada intento, el registrador reserva su peor caso (≈ 1,43 USD en `gpt-6.1-sol`, sin límite de salida en
producción; ≈ 0,60 USD en `gpt-5.4-mini`). Si no cabe, corta ese intento y el caso falla, sin gasto adicional. Con 2,00 USD, un intento de
Sol cabe mientras lo gastado no pase de ≈ 0,57 USD, muy por encima de lo esperado.

## Comprobaciones previas (si una falla, se detiene sin llamar a OpenAI)

- La referencia independiente da las filas congeladas (antes de arrancar el servidor).
- La carpeta de salida está vacía y el puerto 8001 está libre.
- El código coincide con `referencia_r7` (huella `43fbdd40…`).
- Las 8 variables de modelo están en el entorno del proceso del servidor (`DOCUMENTARY_EXTRACTION_*`, `DOCUMENTARY_CHECK_*`, `SQL_GENERATION_*`,
  `SYNTHESIS_*`, valores `gpt-6.1-sol` / `medium`). Las fija el arnés.
- Las tablas existen, la caché de reglas tiene sus 4 filas y los datos de Atlas siguen iguales a los congelados.

## Comando (solo tras la autorización)

Desde `prototype/`; el lanzador carga `.env` sin mostrarlo.

```powershell
python -X utf8 docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/ejecucion/lanzar.py .env docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion/validacion_e3b/validar_e3b_r7.py ejecutar --autorizado docs/revisiones/ETIQUETAS_SALIDA/revision_18/integracion/validacion_e3b/salida
```

Sin `ejecutar --autorizado <dir>`, el script se niega a arrancar. `prueba_e3b_offline.py` (9/9, sin red, LLM ni base) comprueba el plan
exacto, los criterios con la respuesta grabada, un fallo por cada defecto, los totales intercambiados, los formatos aceptados, la petición única y
las negativas a arrancar.

## Efectos

- **Escribe:** 1 fila en `assistant_config.conversation_turns` y los ficheros de `salida/`.
- **No toca:** datos operacionales, reglas, estructuras, Confluence ni Monday en escritura. Tampoco el uvicorn del puerto 8000 ni el frontend.
- **Lee en remoto:** el catálogo de Confluence y Monday, como toda petición.

## Si falla

Se conserva la evidencia y se diagnostica antes de corregir o repetir. Ninguna repetición sin nueva autorización.
