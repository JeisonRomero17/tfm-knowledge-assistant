# Validación por POST /api/query real: preparada, NO ejecutada

Fecha: 2026-11-05. Rama `integracion/revision-18`. **Sin llamadas de pago**: requiere autorización expresa. No hay
prueba manual: la ejecuta Claude con un único comando.

## 1. Qué se valida

- **Código:** `../referencia_r5`. Es `referencia_r4` más el diagnóstico de `../diagnostico_ambito_salida/`, y
  `backend/main.py` sin cambios desde `834b49a`.
- **Configuración del servidor:** la de `../prueba_frontend/INSTRUCCIONES.md`:
  - uvicorn en 127.0.0.1:8001, sin `--reload`;
  - las 8 variables de modelo (Sol, `medium`, en extracción, comprobación, generación SQL y síntesis);
  - el resto, de `.env`.

| Turno | Petición HTTP | Criterios (los existentes, sin cambios) |
|---|---|---|
| H1 | E6, conversación nueva (sin `conversation_id`) | E6 de `evaluate_e3a`: sin error, `success`, sin pasos fallidos, SQL ejecutado, contraste v6 (matriz 30/30 en UTC y Lima, 15 contraejemplos, complementos 7/7, identidad), comprobación documental aceptada, respuesta con cada fila; reglas previas intactas. No se exige extraer: las 4 páginas ya están en caché |
| H2 | C5a: «Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.», conversación nueva | C5a de `comprobar_e4.evaluate` (5 filas, ninguna REJECTED, columnas pedidas…) |
| H3 | C5b: «¿Y cuántas son en total?», en la conversación de H2 | C5b (18, sin LIMIT) + historial de H2 persistido. Solo si H2 pasa |

- **En todos los turnos:** HTTP 200, `success`, sin error, y la respuesta HTTP igual a la publicada por el
  orquestador.
- **Dónde se evalúan los criterios:** sobre el resultado interno, porque la respuesta HTTP no incluye pasos, SQL ni
  filas. El registrador lo guarda sin modificar lo que devuelve el servidor.

## 2. Registrador con límite efectivo (`registrador.py`)

- **Instalación:** en el proceso del servidor (`servidor_registrado.py`), antes de importar la aplicación.
- **No altera las solicitudes:**
  - observa cada intento HTTP a OpenAI en `SyncAPIClient._send_request`, reintentos del SDK incluidos;
  - envía la misma petición, una vez, con la función original;
  - no inyecta `max_output_tokens`, no cambia `max_retries` y no añade reintentos.
- **Límite efectivo, antes de cada intento:** lo gastado más el peor caso de ese intento debe caber en **3,00 USD**,
  con un máximo de **45 intentos**.
  - **Peor caso:** los bytes del cuerpo a la tarifa sin caché más **128.000 tokens de salida**, el máximo oficial
    de `gpt-6.1-sol` y `gpt-5.4-mini` en las páginas de modelos de OpenAI.
  - **Si no cabe:** lanza `LimiteRegistrador`, un `OpenAIError`. El SDK lo propaga sin reintentar, no se envía nada
    y el backend lo trata como un fallo de OpenAI.
  - **Imputación:** un intento sin `usage` (5xx, 429 o error de red) se imputa a su peor caso.
- **Qué guarda:** sin cabeceras ni claves.
  - `llamadas.jsonl`: intento, modelo, esfuerzo, formato, huella y tamaño del cuerpo, estado, `usage`, coste y
    acumulado;
  - los cuerpos de petición y de respuesta;
  - el resultado interno de cada `ask` y las consultas pendientes creadas.

### Comprobado offline (`prueba_validacion_http_offline.py`: 16/16)

SDK real de OpenAI sobre un transporte HTTP en memoria:
- **Solicitudes idénticas byte a byte** con y sin registrador (método, URL, **todas** las cabeceras y cuerpo), para
  mini y para Sol. No hay cabeceras que varíen entre dos llamadas idénticas.
- **Sin reintentos añadidos:**
  - con 500, 500 y 200: 3 intentos con y sin registrador, cabeceras de reintento 0, 1 y 2, y `max_retries = 2` sin
    cambios;
  - con fallos permanentes: el mismo número de intentos con y sin registrador.
- **Límites:**
  - el de presupuesto no envía nada ni se reintenta;
  - el de intentos corta el reintento del SDK antes de enviarlo;
  - un punto de la API no previsto no se envía.
- **Cálculos:** peor caso con 128.000 tokens de salida y coste a partir de `usage`.
- **Transparencia:**
  - `ask` y `create_pending_query` devuelven exactamente lo mismo;
  - `uninstall` restaura los originales;
  - no se registran secretos ni cabeceras.
- **`validar_http.py`:**
  - las paradas previas (código, puerto, reglas y datos de Atlas) se detienen sin arrancar el servidor;
  - H1 y H2 van sin `conversation_id`, y H3 usa el de H2;
  - H3 solo si H2 pasa;
  - un límite detiene los turnos siguientes;
  - «publicada» exige la misma respuesta por HTTP;
  - sin autorización, se niega.
- **Mutantes del registrador, uno a uno:** inyectar `max_output_tokens` (matado, 4) y reintentar tras un 500
  (matado, 3).

**Paradas previas, gratuitas y antes de arrancar:**
- salida vacía;
- código = `referencia_r5`, con los modelos validados en el proceso;
- puerto 8001 libre;
- `documentary_rules` = las 4 filas esperadas (md5 fijados);
- datos de Atlas iguales a los congelados en `v1v2_b`.

## 3. Presupuesto (pendiente de autorización)

| | |
|---|---|
| Ejecución | Una; H1, H2 y H3 una vez cada uno; sin reintentos del arnés. Los del SDK (2) se mantienen, como en el servidor |
| **Tope efectivo** | **3,00 USD** y **45 intentos** en total, aplicados por el registrador antes de cada intento |
| Peor caso de un intento, sin tope de salida | Sol ≈ 1,46-1,53 USD; mini ≈ 0,61 USD |
| **Esperado** | H1 ≈ 0,30-0,45 USD (≈ +0,13 si usa la reparación, como V2); H2 ≈ 0,07; H3 ≈ 0,06; **total ≈ 0,45-0,75 USD** |
| Margen | Con el gasto esperado, cada intento cabe con su peor caso (≤ 0,75 + 1,53 < 3,00). Solo un fallo con imputación a peor caso podría activar el límite antes de terminar |
| Gasto real acumulado | ≈ 10,88 USD (más lo que haya costado la prueba manual del frontend, sin registro); como máximo ≈ 13,9 USD |
| Latencia | ≈ 10 s de arranque, H1 ≈ 2-4 min, H2 y H3 ≈ 1 min cada uno |

El tope de 3,00 USD es estricto: cada intento enviado se imputa como mucho a su peor caso, y solo se envía si ese peor
caso cabe.

**Escrituras previstas en la base activa,** en el flujo normal y sin borrar nada:
- 3 filas en `conversation_turns`;
- `documentary_rules` solo si la recuperación trae una página que no está en caché.

Datos de negocio y Confluence: solo lectura.

## 4. Comando (solo tras autorizar)

Desde `prototype/`, con el lanzador que carga `.env` sin mostrarlo:

```
python -X utf8 docs/…/e4/ejecucion/lanzar.py .env docs/…/integracion/validacion_http/validar_http.py ejecutar --autorizado docs/…/integracion/validacion_http/salida
```

- El arnés arranca y detiene el servidor.
- Tu uvicorn del puerto 8000 no se toca.
- Si el 8001 está ocupado, se detiene antes de arrancar.

**Si falla:** se conserva la evidencia y se diagnostica antes de corregir o repetir.

## 5. Limitaciones conocidas

- **La revisión documental puede dar «no concluyente»** y consumir la única reparación, como en V2. No se corrige.
- **El diagnóstico nuevo solo mejora la información de la corrección.** Si el intérprete vuelve a crear un ámbito no
  ejecutado y la corrección lo repite, H1 fallará igual, de forma controlada.
