# Continuación H2 → H3 por POST /api/query (referencia_r5), 2026-11-05: resultado

**Autorización:** una ejecución de H2 y H3 en una conversación nueva, con el mismo arnés HTTP, un tope conjunto de
3,00 USD y como máximo 30 intentos a OpenAI, reintentos del SDK incluidos. H1 no se repite: E6 queda aprobado en
`salida/` (ver `RESULTADO.md`).

**Sin cambios:** código, modelos, criterios ni la contabilidad conservadora. `continuar_h2h3.py` solo restringe los
turnos y fija los límites; `prueba_validacion_http_offline.py` pasa 20/20 (4 pruebas nuevas del envoltorio).

**Antes de ejecutar** (gratuito):
- 3/3 sondas DNS + TCP 443 a `api.openai.com` correctas (0,08-0,15 s);
- puerto 8001 libre;
- código = `referencia_r5` (huella `d3a74cee…`) y modelos previstos;
- registrador, arnés y lanzador sin cambios desde H1.

**Evidencia:** `salida_h2h3/`:
- por turno: `respuesta_http.json`, `resultado_interno.json` (pasos, SQL y filas), `log.txt` y `llamadas.jsonl`;
- `registro/` (peticiones y respuestas de OpenAI), `servidor.log`, `resumen.json` y `consola.txt`.

## Resultado: H2 y H3 pasan todos sus criterios

| Turno | Resultado | Intentos | Coste con uso registrado | Reserva imputada (intentos sin uso) |
|---|---|---|---|---|
| H2, C5a (conversación nueva `e0fbbb91…`) | **pasa 12/12** | 8 | 0,0613 USD | 0 |
| H3, C5b (misma conversación) | **pasa 11/11** | 8 | 0,0624 USD | 0 |
| **Total** | | **16 de 30**, sin reintentos ni rechazos | **0,1237 USD** | **0 USD** |

### H2: «Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.»

**SQL:**
`SELECT "invoice_number", "status" FROM public.invoices WHERE ("status" <> 'REJECTED') LIMIT 5;`
- Ruta estructurada; Sol en la generación.
- **Filas:** INV-1001 PROCESSED, INV-1002 PROCESSED, INV-1004 PENDING, INV-1006 PROCESSED, INV-1007 PROCESSED.
  Son 5, de la referencia, sin REJECTED.

**Respuesta HTTP:** 200 y `success`, idéntica a la publicada, con las 5 facturas y «Criterios aplicados».

**Diagnóstico** (no es criterio):
- el intérprete usó la **única corrección**: su primera propuesta ponía la negación en `population`, y la regla
  existente lo rechazó (`assert_population_without_exclusion`);
- la corrección separó la exclusión en una clave propia;
- la revisión del estado la aceptó.

### H3: «¿Y cuántas son en total?» (misma conversación)

- **Historial:** el turno de H2 quedó persistido antes de H3 (1 fila en la conversación).
- **Revisión del ámbito:** la misma selección (`ScopeReview`, `SameSelectionStateReview`).
- **SQL:** `SELECT COUNT(*) AS count FROM public.invoices WHERE ("status" <> 'REJECTED');`. Sin LIMIT y con la
  selección conservada. **Resultado: 18**, igual a la referencia.
- **Respuesta HTTP:** 200 y `success`, idéntica a la publicada: «Son **18** facturas en total.».
- **Historial:** tras H3, la conversación tiene 2 filas.

### Coste

- **Uso registrado:** 0,1237 USD (16 intentos con `usage`).
- **Reserva imputada:** 0 USD; no hubo intentos sin uso.
- **Gasto real acumulado:** ≈ 11,32 + 0,12 ≈ **11,44 USD**, más la prueba manual del frontend (sin registro).
- **Ejecución anterior (`salida/`), separada del mismo modo:**
  - uso registrado 0,4354 USD;
  - reserva imputada 1,7662 USD, por 3 intentos `ConnectError` sin conexión a ≈ 0,589 cada uno, que no se facturan.

### Escrituras en la base activa

- `conversation_turns`: de 387 a 389, los turnos de H2 y H3.
- `documentary_rules`: sin cambios (4 filas, mismas huellas).
- Datos de negocio y Confluence: solo lectura.

## Estado de la validación HTTP con `referencia_r5`

| Caso | Estado | Ejecución |
|---|---|---|
| E6 (H1) | aprobado | `salida/` |
| C5a (H2) | aprobado | `salida_h2h3/` (la ejecución anterior falló solo por conexión) |
| C5b (H3) | aprobado, con el historial persistido | `salida_h2h3/` |

**Limitaciones:**
- es una ejecución por caso, no una medida de estabilidad;
- el diagnóstico de ámbito no ejecutado sigue sin ejercitarse en real;
- la revisión documental «no concluyente» de E6 sigue documentada y sin corregir.

Sin fusión con `main` ni commit.
