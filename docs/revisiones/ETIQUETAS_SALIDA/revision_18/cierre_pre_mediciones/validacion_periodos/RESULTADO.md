# Validación real de los periodos (`referencia_r11`): resultado de la ejecución única

Fecha: 2026-11-08. Autorizada con la preparación congelada. Sin cambios de código, criterios ni referencias, y sin repeticiones.

**Resultado: no pasa.** Se detuvo en P2, como estaba previsto. P1 pasó. **P3 a P8 no se ejecutaron**, así que `referencia_r11` no está validada.

| Caso | Resultado | Tiempo | Intentos | Coste | Esperado / obtenido | SQL |
|---|---|---|---|---|---|---|
| P1 | **Pasa** | 23,6 s | 8 | 0,085034 USD | 0 / 0 | `created_at >= CURRENT_DATE AND created_at < CURRENT_DATE + 1` |
| **P2** | **No pasa** | 26,2 s | 8 | 0,084802 USD | 0 / 0 | `created_at >= 'yesterday' AND created_at < 'today'` |

**Totales:** 2 peticiones de 11, 16 intentos de 110, 0 reintentos del SDK, 0 intentos rechazados, **0,169836 USD** de 2,50 USD y **reserva imputada 0 USD**. Reparaciones SQL: 0. Correcciones de síntesis: 0. Corrección única del estado: en P1 y P2. Comprobaciones previas de fronteras: cumplen. Reglas sin cambios. Gasto real acumulado: ≈ 15,35 USD.

P1 mostró el intervalo real: `created_at, hoy: desde 2026-11-08 00:00 UTC (incluido) hasta 2026-11-09 00:00 UTC (excluido)`.

## Por qué falló P2

**Clasificación: fallo del prototipo.** No es externo: las 8 llamadas devolvieron 200. No es una limitación del evaluador: el recuento de 0 era igual a la referencia, pero el SQL no usó el periodo tipado, y esto es justo lo que exigían los criterios.

**Criterios incumplidos:** `sql_forma_exacta`, `periodo_tipado_en_la_seleccion`, `limites_aplicados_correctos`, `dia_utc_comprobado`, `limites_visibles_en_la_respuesta` y `aviso_de_columna_coherente`.

**Cadena de hechos:**
1. El intérprete escribió «Facturas de Atlas creadas ayer» en `population`. La validación rechazó la palabra «creadas» y pidió poner las condiciones en claves propias.
2. La corrección única dejó `population` como «Facturas de Atlas» y **perdió el criterio de ayer**; la revisión del estado lo aceptó como válido.
3. Sin criterio, el backend no acreditó el periodo y no ofreció el tipo.
4. El generador puso la fecha dentro de `population` con `value_source=literal`, `values=['yesterday']` y `['today']`, y `value_quote='ayer'`.
5. El compilador lo aceptó: no comprueba que un valor literal sobre una columna temporal sea una fecha. PostgreSQL interpreta `'yesterday'` y `'today'` como palabras especiales.

**Respuesta publicada:** «Ayer se crearon 0 facturas de Atlas», con `created_at: mayor o igual que yesterday` en «Criterios aplicados», sin intervalo, zona ni aviso de columna.

## Defectos encontrados

| # | Defecto | Dónde | Efecto |
|---|---|---|---|
| D1 | Un literal como `'yesterday'` o `'today'` se acepta en una columna temporal | `compile_structured_query` | Un periodo relativo entra sin tipo ni límites comprobados, saltándose la garantía del cambio A |
| D2 | Una corrección del estado puede perder el criterio temporal y la revisión lo acepta | `AnalysisStateService` | La petición pierde el periodo antes de acreditarlo |

**D1 es el importante:** las garantías del cambio A dependían de que los periodos entraran solo por el tipo. El resultado numérico habría sido el mismo en una sesión UTC, pero quedó sin trazabilidad.

## Qué acredita esta ejecución

- **P1:** el flujo completo funciona para «hoy»: periodo tipado, SQL compilado, límites de la transacción y presentación.
- **No acredita:** los demás periodos, los seguimientos, el listado ni el control P8.

## Evidencia

`salida/`, con el resumen, los resultados de P1 y P2, los registros y las comprobaciones previas; y `consola.txt`.
