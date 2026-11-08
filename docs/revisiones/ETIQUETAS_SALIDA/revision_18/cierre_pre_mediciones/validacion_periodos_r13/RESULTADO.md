# Validación real de los periodos (`referencia_r13`): resultado de la ejecución única

Fecha: 2026-11-08. Autorizada sobre la congelación del commit `77b4f35`. Sin cambios de código, criterios ni referencias durante la ejecución, y sin repeticiones.

**Resultado: no pasa, por un criterio mal definido en el arnés.** Pasan P1, P2, P3, P3b, P4, P5, P6 y P7. P8 no pasa el criterio congelado, pero la respuesta del sistema coincide con la definición autorizada del esquema. `referencia_r13` no queda validada formalmente mientras no se decida cómo cerrar P8.

| Caso | Resultado | Tiempo | Intentos | Coste | Condición del SQL |
|---|---|---|---|---|---|
| P1 | **Pasa** | 29,0 s | 8 | 0,075453 USD | `("created_at" >= CURRENT_DATE AND "created_at" < CURRENT_DATE + 1)` |
| P2 | **Pasa** | 22,4 s | 8 | 0,054239 USD | `("created_at" >= CURRENT_DATE - 1 AND "created_at" < CURRENT_DATE)` |
| P3 | **Pasa** | 20,5 s | 7 | 0,053527 USD | `("created_at" >= date_trunc('week', CURRENT_DATE)::date AND "created_at" < date_trunc('week', CURRENT_DATE)::date + 7)` |
| P3b (aclaración) | **Pasa** | 5,6 s | 1 | 0,002781 USD | `(sin SQL)` |
| P3b | **Pasa** | 19,0 s | 7 | 0,059391 USD | `("created_at" >= date_trunc('week', CURRENT_DATE)::date AND "created_at" < date_trunc('week', CURRENT_DATE)::date + 7) AND ("priority" = 'HIGH')` |
| P4 | **Pasa** | 19,9 s | 7 | 0,053566 USD | `("created_at" >= CURRENT_DATE - 6 AND "created_at" < CURRENT_DATE + 1)` |
| P5 | **Pasa** | 18,0 s | 7 | 0,053665 USD | `("created_at" < CURRENT_DATE)` |
| P6 (aclaración) | **Pasa** | 4,4 s | 1 | 0,002754 USD | `(sin SQL)` |
| P6 | **Pasa** | 18,6 s | 7 | 0,060536 USD | `("created_at" < CURRENT_DATE) AND ("priority" = 'HIGH')` |
| P7 | **Pasa** | 20,8 s | 7 | 0,057182 USD | `("created_at" < CURRENT_DATE) LIMIT 3` |
| P8 | **No pasa** | 27,6 s | 7 | 0,059184 USD | `("status" IN ('OPEN', 'IN_PROGRESS')) AND ("status" IN ('OPEN', 'IN_PROGRESS'))` |

**Totales:** 11 peticiones de 11, 67 intentos de 110, 0 reintentos del SDK, 0 intentos rechazados y **0,532278 USD** de 2,50 USD. Acumulado aproximado del proyecto: 16,32 USD.

Las comprobaciones de `salida/comprobar_*.txt` (día UTC, «antes de hoy» y periodos) cumplen.

## Por qué no pasó P8

**Clasificación: limitación del evaluador.** El criterio se escribió al preparar el arnés y no se contrastó con el registro. No es un fallo del prototipo en el conteo.

**Pregunta:** «¿Cuántos casos de Cobalto están abiertos hoy?»

**Criterios incumplidos:** `sql_forma_exacta`, `filtros_conservados`, `resultado_igual_referencia`, `respuesta_contiene_el_valor`. Todos derivan de exigir `status = 'OPEN'`, con referencia 16.

**Qué dice la fuente autorizada:** `core/schema_registry.py`, línea 313, define «'Casos abiertos' incluye OPEN e IN_PROGRESS». El generador recibió esa definición.

**Qué hizo el sistema:** contó `status IN ('OPEN', 'IN_PROGRESS')`, obtuvo 32 y publicó «Hay **32** casos de Cobalto abiertos hoy.», sin filtro de fecha, sin periodo tipado y sin intervalo. `sin_filtro_temporal` se cumple: **«hoy» se trató como estado actual.**

## Observación secundaria: condición repetida

El intérprete creó además una key `date_scope` («Casos vigentes hoy.», cita `hoy`). Como la lectura es de estado, el backend no ofreció el periodo tipado, y el generador asoció a esa key la misma condición de estado:

`("status" IN ('OPEN', 'IN_PROGRESS')) AND ("status" IN ('OPEN', 'IN_PROGRESS'))`

No cambia el resultado, y «Criterios aplicados» muestra el estado una sola vez. Es un SQL redundante que puede volver a aparecer o no.

## Qué acredita esta ejecución

Son pocas observaciones por caso: señales, no tasas.

- **P7, el defecto de r12:** el listado llegó a SQL real con el periodo tipado, `LIMIT 3`, y pasó todos sus criterios.
- **D1:** ningún SQL usó literales especiales.
- **Límites:** los periodos se publicaron con sus límites UTC.
- **Seguimientos:** P3b y P6 conservaron el periodo.

## Qué no acredita

- **La corrección de D3 no se activó en real.** Ningún caso llegó a ese rechazo: P3, P4, P5 y P7 trajeron el periodo en su key a la primera, y P1 y P2 se corrigieron por la palabra no acreditada. D3 solo está probada offline.
- `referencia_r13` no está validada formalmente: P8 no pasa el criterio congelado.

## Evidencia

`salida/` contiene el resumen, las llamadas, el registro y los logs de cada caso. La congelación está en `congelado/indice.json`.
