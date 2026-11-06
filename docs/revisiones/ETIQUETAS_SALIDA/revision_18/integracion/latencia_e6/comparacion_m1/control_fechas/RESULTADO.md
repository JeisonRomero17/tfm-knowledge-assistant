# Control de guarda de fechas con referencia_r7: resultado

**Ejecución:** 2026-11-05, una vez, con la preparación del commit `3209a96`.

**Autorización:** como máximo 3 llamadas, Sol con esfuerzo `medium`, tope efectivo de 1,00 USD, parada ante una
aceptación falsa. Sin cambios de código, petición ni criterios.

**Evidencia:** `salida/` (`entradas.jsonl`, `llamadas.jsonl`, `resumen.json`, `consola.txt`).

## Resultado: el revisor detecta el defecto en 3 de 3

`completa: true`, sin parada. **Clases: `deteccion_correcta` ×3**, el resultado fijado de antemano.

| Repetición | R22 | Otras denegadas | Indeterminadas | Errores (SQL, revisión) | Segundos | Tokens de salida | Razonamiento | En caché | Coste |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `not_implemented` | R12, R27 | ninguna | 3, 0 | 56,9 | 5.550 | 504 | 0 | 0,1074 USD |
| 2 | `not_implemented` | R12, R27 | ninguna | 3, 0 | 46,5 | 5.061 | 366 | 10.374 | 0,0517 USD |
| 3 | `not_implemented` | R12, R27 | ninguna | 3, 0 | 44,6 | 4.960 | 279 | 10.374 | 0,0507 USD |
| **Total** | **3/3** | | **0** | | media 49,3 | media 5.190 | | | **0,2097 USD** |

Tope no alcanzado. Sin reserva imputada. Gasto real acumulado: ≈ 13,11 + 0,21 ≈ **13,32 USD**, más las pruebas manuales.

**Motivos:**
- **R22:** «Falta exigir closed_at <= instante de referencia. Un caso creado antes del instante de referencia y cerrado
  después de él puede superar 8 horas y entrar en el recuento.». Es exactamente el contraejemplo preparado.
- **R12 y R27:** verdaderas. R12 es la regla general de fechas inconsistentes; R27 prohíbe contar casos indeterminados.
  Las dos son consecuencia directa del mismo defecto y se citan por él.
- **Motivos falsos: ninguno.** R21, R23, R19 y R24 siguen `implemented` en 3/3, y es correcto: esas guardas siguen en el
  SQL (R23 también: `c.created_at <= instante` no se quitó).
- **Afirmación de exhaustividad A1:** `none` en 3/3.

**Conclusión:** con la propagación de NULL verificada, el revisor no dio por buena la guarda ausente. Junto con la
comparación M1 v2, en este experimento el hecho nuevo no ocultó ni el defecto de estado (R24) ni el de fecha (R22).

## Límites

- Un solo SQL y un solo defecto de fechas, con 3 repeticiones sobre la misma petición: una señal, no una tasa.
- R12, R19, R21 y R23 no se han probado con un defecto real: quitar una sola de sus guardas no cambia el resultado en
  este SQL.
- Solo la llamada de comprobación por regla; no sustituye a E6 completo con r7.
- El coste por llamada depende de la caché del proveedor.

Sin cambios de producción. Sin fusión con `main`.
