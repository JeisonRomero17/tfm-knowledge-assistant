# Validación del seguimiento por POST /api/query con referencia_r6, 2026-11-05: resultado

**Autorización:** una ejecución de H2 (listado de Atlas) → H3 («¿Y cuántas son en total?») con `referencia_r6`, como
máximo 30 intentos y un tope efectivo de 3,00 USD.

**Sin cambios:** criterios, solicitudes, registrador y contabilidad. Nada se repitió.

**Antes de ejecutar** (gratuito):
- en el puerto 8001 seguía el proceso identificado: PID 2776 (hijo del lanzador 31932),
  `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001`, arrancado a las 14:50 con código r5;
- con tu autorización se detuvieron **solo** esos dos procesos; el 5173 (tu Vite) no se tocó;
- 3/3 sondas DNS + TCP 443 correctas; puerto 8001 libre;
- código = `referencia_r6` (huella `924d305c…`) y modelos previstos; árbol limpio (commit `4619d8f`).

**Evidencia:** `salida_seguimiento_r6/`:
- por turno: `respuesta_http.json`, `resultado_interno.json` (pasos, SQL y filas), `log.txt` y `llamadas.jsonl`;
- `registro/` (peticiones y respuestas de OpenAI), `servidor.log`, `resumen.json` y `consola.txt`.

## Resultado: H2 y H3 pasan todos sus criterios

| Turno | Resultado | Intentos | Coste con uso registrado | Reserva imputada |
|---|---|---|---|---|
| H2, listado (conversación nueva `561093e2…`) | **pasa**, todos los criterios | 7 | 0,0862 USD | 0 |
| H3, seguimiento (misma conversación) | **pasa**, todos los criterios | 8 | 0,0619 USD | 0 |
| **Total** | | **15 de 30**, sin reintentos ni rechazos | **0,1481 USD** | **0 USD** |

### H2: «Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.»

- **Fragmento del planificador:** la pregunta literal completa.
- **SQL:** `SELECT "invoice_number", "status" FROM public.invoices WHERE ("status" <> 'REJECTED') LIMIT 5;`
- **Filas:** INV-1001, INV-1002, INV-1004 (PENDING), INV-1006 e INV-1007 PROCESSED.
- **Respuesta HTTP:** 200 y `success`, idéntica a la publicada.
- **Intérprete:** sin corrección esta vez (7 llamadas, frente a 8 en `salida_h2h3/`).

### H3: «¿Y cuántas son en total?»

- **Revisión del ámbito:** `same_selection`, con el historial de H2 persistido.
- **Fragmento del planificador:** «cuántas son en total», un tramo literal válido de la pregunta.
- **SQL:** `SELECT COUNT(*) AS count FROM public.invoices WHERE ("status" <> 'REJECTED');`. **Resultado: 18.**
- **Respuesta HTTP:** «Son **18 facturas** en total.», con los criterios aplicados.

### ¿Se activó la corrección de fragmentos?

**No.**
- En los dos turnos, el planificador devolvió fragmentos literales válidos.
- No hay ninguna línea `[PLANNER SQL FRAGMENT CORRECTION]` ni ninguna llamada `SQLFragmentCorrection`.
- Los planes válidos no añadieron llamadas: el coste es el mismo que con r5.
- El mecanismo de corrección queda probado **offline** con la ejecución grabada (`verificar_fragmentos_planificador.py`),
  no en real. La omisión es poco frecuente: 1 caso en unos 40 pasos SQL registrados.

### Escrituras

- `conversation_turns`: 2 filas (394 en total).
- `documentary_rules`: sin cambios.
- Datos de negocio: solo lectura.

**Gasto real acumulado:** ≈ 11,44 + 0,15 ≈ **11,59 USD**, más las pruebas manuales del frontend (sin registro).

Sin fusión con `main`.
