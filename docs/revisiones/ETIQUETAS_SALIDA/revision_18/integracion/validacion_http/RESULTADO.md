# Validación por POST /api/query (referencia_r5), 2026-11-05: resultado

**Autorización:** una ejecución de H1, H2 y H3, con un tope efectivo conjunto de 3,00 USD y como máximo 45 intentos a
OpenAI, reintentos del SDK incluidos. H3 solo si H2 pasaba y quedaba persistido.

**Sin cambios:** código, solicitudes y criterios. Nada se repitió.

**Antes de ejecutar:**
- código = `referencia_r5` (huella `d3a74cee…`) y modelos previstos: `codigo.problems` sin problemas;
- **el puerto 8001 estaba ocupado** por el uvicorn de la prueba manual del frontend (PID 4544 y su hijo 16272,
  `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001`, arrancado a las 12:02, con código anterior al
  diagnóstico);
- no se probó contra él. Con tu decisión, se detuvieron solo esos dos procesos; su log ya estaba conservado;
- el puerto 8000 ya no tenía ningún proceso escuchando y no se tocó.

**Evidencia:** `salida/`:
- por turno: `respuesta_http.json`, `resultado_interno.json` (pasos, SQL y filas), `log.txt` y `llamadas.jsonl`;
  en H1, además, `sql_ejecutado.sql`, la matriz, los contraejemplos y los complementos;
- `registro/`: todas las peticiones y respuestas de OpenAI, los resultados internos y `listo.json`;
- `servidor.log`, `resumen.json` y `consola.txt`.

## Resultado: H1 pasa; H2 falla por un corte de conexión externo; H3 no se ejecuta

| Turno | Resultado | Intentos | Coste real | Coste imputado |
|---|---|---|---|---|
| H1, E6 | **pasa**: todos los criterios | 14 | 0,4295 USD | 0,4295 USD |
| H2, C5a | **falla**: `external_service_error` (`APIConnectionError`) | 6: 3 completados y 3 sin conexión | 0,0059 USD | 1,7721 USD |
| H3, C5b | no ejecutado: H2 no pasa (regla autorizada) | 0 | 0 | 0 |
| **Total** | | **20 de 45** | **≈ 0,435 USD** | 2,2017 USD (tope 3,00) |

### H1, E6 por HTTP: aprobado

**Exactitud SQL** (contraste con la referencia independiente v6, solo lectura):
- datos actuales iguales a la referencia;
- matriz 30/30 en UTC y en America/Lima;
- 15 contraejemplos;
- complementos 7/7;
- identidad conservada;
- comprobación documental aceptada.

**Respuesta publicada:**
- HTTP 200, `success`, sin error, idéntica a la del orquestador;
- Luis Mendoza 4, Diego Salazar 3, José Castro 3; sin asignar, 0; SLA de 8 horas.

**Reglas:** desde la caché (524322, 524330, 98518) y sin extracción; las 4 filas siguen intactas.

**Intérprete del estado:**
- un único ámbito al primer intento, `support.cases`, con `agent_display` como `output`;
- sin rechazo, así que **el diagnóstico nuevo no llegó a ejercitarse en real**.

**Limitación conocida, repetida:**
- la primera comprobación por regla fue «no concluyente» (`review_errors: 7`, `sql_errors: 0`);
- consumió la única reparación (`ExplicitDocumentarySQLRepair`), y la segunda la aceptó;
- es lo mismo que en V2; no se corrige.

### H2, C5a: fallo externo de conexión, no del sistema validado

- **Plan, estado y revisión: correctos.**
  - Población `public.invoices` (`atlas.invoices`), aceptada por la revisión.
  - Los 3 primeros intentos de mini respondieron 200 (≈ 1-3 s cada uno).
- **El fallo:** la llamada siguiente, el plan de salida autorizado (`AuthorizedOutputPlan`, mini), falló **tres
  veces** con `httpx.ConnectError` (≈ 11 s cada una). Fueron el intento original y los **2 reintentos propios del
  SDK** (`x-stainless-retry-count` 0, 1 y 2); el registrador no añadió ninguno.
- **La conexión nunca se abrió:** no hubo estado HTTP ni `usage`.
- **El efecto:** el SDK lanzó `APIConnectionError` y el paso SQL quedó `external_service_error`
  («No se pudo conectar con OpenAI», `retryable: true`).
- **Resultado:**
  - no se generó ni se ejecutó SQL;
  - respuesta HTTP 200 con `status: failed`;
  - el turno quedó persistido, porque `conversation_turns` pasó de 385 a 387 con H1 y H2.
- **Diagnóstico:**
  - es un corte transitorio de red o del proveedor; no se debe a la validación, al código ni al registrador;
  - comprobación gratuita posterior: DNS de `api.openai.com` en 0,04 s y TCP 443 en 0,15 s, ambos correctos;
  - H1, por el mismo proceso, había funcionado minutos antes, y los 3 intentos anteriores de H2 también.

### Coste

- **Coste real ≈ 0,435 USD,** el `usage` de los 17 intentos completados. Un `ConnectError` no establece la conexión
  y no se factura.
- **Coste imputado 2,2017 USD:** el registrador imputa a peor caso (≈ 0,589 USD cada uno) los 3 intentos sin `usage`,
  como estaba previsto.
- **Efecto del tope:** con 2,20 imputados, cualquier intento posterior de Sol (peor caso ≈ 1,5) ya no habría cabido
  en los 3,00 USD. H3 tampoco se habría podido completar.
- **Gasto real acumulado:** ≈ 10,88 + 0,435 ≈ **11,32 USD**, más la prueba manual del frontend (sin registro).

## Estado

- **E6 por la API HTTP real:** validado en esta ejecución (una ejecución; no es una medida de estabilidad).
- **C5a y C5b por HTTP:** **no validados.** H2 falló por conexión y H3 no se ejecutó.
- **Diagnóstico de ámbito no ejecutado:** sin ejercitar en real.
- **No se cambió código ni se repitió nada.** Si se autoriza, la continuación natural es una única ejecución de H2 y
  H3, en una conversación nueva, con el mismo arnés.
- **Decisión pendiente, no aplicada:** la imputación a peor caso de los fallos sin conexión. Es conservadora y
  correcta como tope, pero un corte de red consume casi todo el margen. Las opciones son mantenerla y subir el tope,
  o tratarla de otra forma: sería un cambio del arnés, con pruebas.

Sin fusión con `main`.
