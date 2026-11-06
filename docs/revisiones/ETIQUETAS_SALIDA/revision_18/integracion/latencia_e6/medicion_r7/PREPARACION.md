# Medición de E6 completo por POST /api/query con referencia_r7: preparada, NO ejecutada

Fecha: 2026-11-05. **Sin llamadas de pago:** requiere autorización expresa y liberar el puerto 8001.

**Por qué:** la comparación M1 v2 y el control de fechas solo probaron la llamada de comprobación por regla. Falta saber si
en el flujo completo, con r7, desaparece el 2.º intento y cuánto tarda E6 de verdad.

## Qué se mide

- **Batería:** E6 en **3 conversaciones nuevas** (`E6_r1`, `E6_r2`, `E6_r3`), en un mismo servidor, cada una solo si la
  anterior pasa todos sus criterios. Una vez cada una, sin reintentos del arnés.
- **Servidor:** el de `validacion_http/` (`servidor_registrado.py`): uvicorn en 127.0.0.1:8001, sin `--reload`, los 8 modelos
  validados, código `referencia_r7` (huella `43fbdd40…`). El registrador no altera las solicitudes ni añade reintentos; los
  2 reintentos del SDK se mantienen, como en el servidor normal.
- **Criterios, sin cambios (los de H1):** los de E6 (`evaluate_e3a`): sin error, `success`, sin pasos fallidos, SQL ejecutado,
  contraste v6 (matriz 30/30 en UTC y Lima, contraejemplos, complementos 7/7, identidad), comprobación documental aceptada,
  respuesta con cada fila; reglas previas intactas; respuesta HTTP 200 idéntica a la publicada.

**Por qué 3 y no 1:** la forma del SQL la elige el generador en cada ejecución. M1 solo se puede evaluar cuando el 1.er
candidato es `CASE … > INTERVAL` (4 de 5 ejecuciones grabadas: E3a, V2, H1 y la manual 2; V1 usó la booleana); una forma
booleana ya se aceptaba antes de M1. Una sola ejecución puede no decir nada sobre M1.

## Cómo se leerá (fijado antes de ejecutar)

Se informa por ejecución (`analizar_medicion.py`): total, LLM secuencial, fuera del LLM, intentos, coste con uso y reserva
imputada, tiempos por fase, 2.º intento y su coste, forma del 1.er SQL, `null_propagation`, resultado de cada comprobación,
extracción de reglas, reintentos del SDK y activación de la corrección de fragmentos.

| Observación | Lectura |
|---|---|
| 1.er candidato `CASE … > INTERVAL`, aceptado sin 2.º intento | **Evidencia a favor de M1 en el flujo completo.** Referencia sin reparación: ≈ 103-119 s |
| 1.er candidato `CASE … > INTERVAL`, no concluyente, con 2.º intento | M1 no basta en el flujo completo; se diagnostica antes de seguir |
| Otra forma | **No evalúa M1**; solo mide la latencia y la exactitud de esa forma |
| Ejecución que no pasa sus criterios | Se detienen las siguientes y se conserva la evidencia |

La latencia se mide, no es un criterio de aprobado. 3 ejecuciones dan una señal, no una tasa.

**Referencias de comparación** (`../DIAGNOSTICO.md`): con 2.º intento 167-186 s y +59-74 s, +0,13-0,17 USD.

## Comprobado sin llamadas

- **Estado (solo lectura):** `documentary_rules` = las 4 filas esperadas; datos de Atlas iguales a los congelados; código = r7;
  `backend/` sin cambios.
- **`prueba_medicion_offline.py`, 6/6:** plan, límites y referencia; 3 conversaciones nuevas en un servidor; un fallo detiene
  las siguientes; un límite del registrador también; negativa sin autorización; **el analizador reproduce la grabación real de
  H1** (186,4 s; LLM 177,3 s; 14 intentos; 2.º intento +73,6 s y +0,1646 USD; forma CASE; `unknown`; 7 → 0).
- **`prueba_validacion_http_offline.py`, 23/23,** tras añadir a `validar_http.py` la condición opcional `requires_passed`, que
  no afecta a los turnos existentes.

## Presupuesto (pendiente de autorización)

| | |
|---|---|
| Ejecuciones | **3** (se detiene antes si una no pasa) |
| **Tope efectivo** | **3,50 USD** y **60 intentos** HTTP a OpenAI, reintentos del SDK incluidos |
| Peor caso de un intento | Sol ≈ 1,54 USD; mini ≈ 0,61 USD (sin tope de salida, como en producción). Sol cabe mientras lo gastado sea ≤ 1,96 USD |
| Esperado por ejecución | Sin reparación ≈ 0,27-0,32 USD; con reparación ≈ 0,36-0,43 USD |
| **Esperado total** | **≈ 0,8-1,3 USD** |
| Latencia | ≈ 105-185 s por ejecución → **≈ 6-10 min** |
| Escrituras en la base activa | 3 filas en `conversation_turns`; `documentary_rules` solo si se recupera una página sin reglas en caché |
| Gasto real acumulado | ≈ 13,32 USD, más las pruebas manuales (sin registro) |

Un intento sin `usage` (5xx, 429, red) se imputa a su peor caso: un corte de red puede agotar el margen y dejar la medición
incompleta, que se informará como tal, separando uso registrado y reserva imputada.

## Antes de lanzar (coordinación)

**El puerto 8001 lo ocupa tu servidor con r6** (PID 26572). El arnés se detiene si está ocupado y no prueba contra otro servidor.
Lo cierras tú o autorizas que detenga solo ese proceso, comprobando antes que sigue siendo el mismo.

## Comando (solo tras autorizar y con el 8001 libre)

```
python -X utf8 docs/…/e4/ejecucion/lanzar.py .env docs/…/latencia_e6/medicion_r7/medir_e6_r7.py ejecutar --autorizado docs/…/latencia_e6/medicion_r7/salida
```

**Si falla:** se conserva la evidencia y se diagnostica antes de corregir o repetir.
