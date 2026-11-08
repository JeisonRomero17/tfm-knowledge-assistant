# Validación real de los periodos (`referencia_r12`): resultado de la ejecución única

Fecha: 2026-11-08. Autorizada sobre la congelación del commit `a6f8349`. Sin cambios de código, criterios ni referencias durante la ejecución, y sin repeticiones.

**Resultado: no pasa.** Se detuvo en P7, como estaba previsto. P1 a P6 pasaron. **P8 no se ejecutó**, así que `referencia_r12` no está validada.

| Caso | Resultado | Tiempo | Intentos | Coste | Condición del SQL |
|---|---|---|---|---|---|
| P1 | **Pasa** | 26,4 s | 8 | 0,076927 USD | `("created_at" >= CURRENT_DATE AND "created_at" < CURRENT_DATE + 1)` |
| P2 | **Pasa** | 19,7 s | 8 | 0,054172 USD | `("created_at" >= CURRENT_DATE - 1 AND "created_at" < CURRENT_DATE)` |
| P3 | **Pasa** | 18,5 s | 7 | 0,053912 USD | `("created_at" >= date_trunc('week', CURRENT_DATE)::date AND "created_at" < date_trunc('week', CURRENT_DATE)::date + 7)` |
| P3b (aclaración) | **Pasa** | 4,9 s | 1 | 0,002796 USD | `(sin SQL)` |
| P3b | **Pasa** | 18,3 s | 7 | 0,06462 USD | `("created_at" >= date_trunc('week', CURRENT_DATE)::date AND "created_at" < date_trunc('week', CURRENT_DATE)::date + 7) AND ("priority" = 'HIGH')` |
| P4 | **Pasa** | 19,9 s | 8 | 0,057285 USD | `("created_at" >= CURRENT_DATE - 6 AND "created_at" < CURRENT_DATE + 1)` |
| P5 | **Pasa** | 19,5 s | 8 | 0,059693 USD | `("created_at" < CURRENT_DATE)` |
| P6 (aclaración) | **Pasa** | 5,3 s | 1 | 0,002775 USD | `(sin SQL)` |
| P6 | **Pasa** | 17,9 s | 7 | 0,059283 USD | `("created_at" < CURRENT_DATE) AND ("priority" = 'HIGH')` |
| P7 | **No pasa** | 7,5 s | 3 | 0,005345 USD | `(sin SQL)` |

**Totales:** 10 peticiones de 11, 58 intentos de 110, 0 reintentos del SDK, 0 intentos rechazados y **0,436808 USD** de 2,50 USD. Acumulado aproximado del proyecto: 15,79 USD.

Las comprobaciones de `salida/comprobar_*.txt` (día UTC, «antes de hoy» y periodos) cumplen.

## Por qué falló P7

**Clasificación: fallo del prototipo, por exceso de rechazo.** No es externo: las 3 llamadas devolvieron 200. No hubo resultado incorrecto: el paso falló de forma controlada, sin SQL y sin publicar ningún dato.

**Pregunta:** «Muéstrame 3 facturas de Atlas creadas antes de hoy, con su número y su estado.»

**Criterios incumplidos:** `estado_success`, `sin_paso_fallido`, `sql_forma_exacta`, `filtros_conservados`, `respuesta_http_publicada`, `resultado_igual_referencia`, `respuesta_contiene_el_valor`, `periodo_tipado_en_la_seleccion`, `limites_aplicados_correctos`, `dia_utc_comprobado`, `limites_visibles_en_la_respuesta`, `aviso_de_columna_coherente`. Todos derivan de que el paso no se ejecutó.

**Cadena de hechos:**
1. El intérprete escribió «Facturas de Atlas creadas antes de hoy.» en `population`, con la cita «facturas de Atlas creadas antes de hoy», y ningún criterio propio para el periodo.
2. La guarda léxica de `population` lo aceptó, porque «creadas» sí aparece en la pregunta. La revisión del estado también (`valid=true`).
3. Al no haber rechazo, **no hubo corrección** y la orientación de D2 no llegó al intérprete.
4. La guarda final de D2, en `_prepare_sql_steps`, vio que ningún criterio del usuario citaba «antes de hoy» y detuvo el paso.

## Defecto encontrado

| # | Defecto | Dónde | Efecto |
|---|---|---|---|
| D3 | La falta de una clave propia para el periodo solo se detecta después de agotar la fase que admite la corrección | `_prepare_sql_steps`, fuera de `AnalysisStateService.resolve` | Una pregunta legítima falla sin que se use la corrección única disponible |

**La corrección se activaba por casualidad.** En P1, P2, P4 y P5 el primer intento también dejó el periodo en `population`. Solo se corrigió porque el intérprete escribió «creados» o «creadas» y la pregunta decía «se crearon», y esa palabra no acreditada provocó el rechazo. En P7 la pregunta contiene «creadas», y no hubo rechazo.

## Qué acredita esta ejecución

- **D1:** ningún SQL generado usó literales especiales; los periodos entraron por el tipo en los casos que llegaron a compilar.
- **D2:** las cuatro correcciones (P1, P2, P4 y P5) conservaron el periodo en una clave propia, frente a la pérdida observada en r11. Cuatro observaciones: señales, no tasas.
- **La guarda protege:** ante un periodo sin clave propia no se publicó ningún resultado.
- **Seguimientos:** P3b y P6 conservaron el periodo tras su aclaración.

## Qué no acredita

- `referencia_r12` no queda validada: P7 no pasa y P8 («están abiertos hoy») no se ejecutó.
- Ningún listado con periodo tipado se ha validado aún con el LLM.

## Evidencia

`salida/` contiene el resumen, las llamadas, el registro y los logs de cada caso. La congelación está en `congelado/indice.json`.
