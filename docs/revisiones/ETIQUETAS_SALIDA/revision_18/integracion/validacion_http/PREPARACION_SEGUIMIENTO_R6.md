# Validación del seguimiento por POST /api/query con referencia_r6: preparada, NO ejecutada

Fecha: 2026-11-05. **Sin llamadas de pago:** requiere autorización expresa y coordinar el puerto 8001.

## Qué se valida

| Turno | Petición | Criterios (los existentes de C5a y C5b, sin cambios) |
|---|---|---|
| H2 | «Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.», en una conversación nueva | 5 filas de la referencia, ninguna REJECTED, columnas pedidas, respuesta HTTP publicada |
| H3 | «¿Y cuántas son en total?», en la conversación de H2; solo si H2 pasa y su historial queda persistido | 18, sin LIMIT, historial persistido, respuesta HTTP publicada |

**Código:** `referencia_r6`, con la corrección única de fragmentos SQL del planificador. `codigo.py` lo exige antes de
arrancar.

**Arnés:** `seguimiento_r6.py`.
- Es `validar_http.py` con el mismo registrador (no altera solicitudes ni añade reintentos) y la misma contabilidad
  conservadora, solo con H2 y H3.
- `prueba_validacion_http_offline.py`: 23/23.

**Diagnóstico** (no son criterios):
- si el planificador omite el fragmento, debe aparecer `[PLANNER SQL FRAGMENT CORRECTION]` con `corrected`;
- **lo más probable es que no aparezca:** la omisión ocurrió 1 vez entre unos 40 pasos SQL registrados;
- el mecanismo está probado offline con la ejecución grabada; esta validación comprueba que el seguimiento funciona y
  que no hay regresión con r6, no que la corrección se active.

## Presupuesto (pendiente de autorización)

| | |
|---|---|
| Ejecución | Una; H2 y H3 una vez cada uno; sin reintentos del arnés (los 2 del SDK se mantienen, como en el servidor) |
| Tope efectivo | **3,00 USD** y **30 intentos** a OpenAI, aplicados por el registrador antes de cada intento |
| Esperado | Como en `salida_h2h3/` (16 intentos, 0,1237 USD), más ≈ 0,003 USD si se activa la corrección. **Total ≈ 0,12-0,15 USD** |
| Reserva imputada | 0 USD salvo intentos sin `usage` (≈ 0,59 USD cada uno con mini, ≈ 1,5 USD con Sol); se informará aparte |
| Gasto real acumulado | ≈ 11,44 USD, más las pruebas manuales del frontend (sin registro) |
| Escrituras | 2 filas en `conversation_turns`; nada más |

## Antes de lanzar (coordinación)

- **El puerto 8001 está ocupado por tu servidor** (PID 2776), arrancado con `referencia_r5`, es decir, con código
  anterior a este cambio.
  - El arnés se detiene si el 8001 está ocupado: no prueba contra otro servidor.
  - **No lo reinicio ni lo detengo sin tu indicación.**
- **Opciones:** tú lo cierras, o me autorizas a detener solo ese proceso. El arnés arranca y detiene su propio
  servidor con r6.
- **Para tu interfaz con r6,** después: `../prueba_frontend/INSTRUCCIONES.md`, que ya exige r6.

## Comando (solo tras autorizar y con el 8001 libre)

```
python -X utf8 docs/…/e4/ejecucion/lanzar.py .env docs/…/integracion/validacion_http/seguimiento_r6.py ejecutar --autorizado docs/…/integracion/validacion_http/salida_seguimiento_r6
```

**Si falla:** se conserva la evidencia y se diagnostica antes de corregir o repetir.
