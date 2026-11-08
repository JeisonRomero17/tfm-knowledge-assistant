# Cierre del flujo temporal: resultados offline de `referencia_r14`

Fecha: 2026-11-08. Sin llamadas de pago. La preparación está en `PREPARACION.md`.

| Comprobación | Resultado |
|---|---|
| Regresión encadenada (`verificar_periodos_robustez.py`) | 1527 pruebas, 37 omitidas, 0 fallos |
| Ejecución de cada `TestCase` una sola vez | 1527 pruebas en 272 clases: la cadena no pierde pruebas |
| Mutantes del flujo temporal (`../mutantes_cierre_resultado.txt`) | 29 de 29 detectados |
| Mutantes del arnés de periodos | Ninguno sobrevive |
| Arneses offline | 134 de 134: r14 (9), periodos (32), HTTP (23), E3b (9), medición (6), r8 (46), r9 (9) |
| Comprobaciones de zona, solo lectura | Día UTC, «antes de hoy» y periodos cumplen |
| Referencia de P8, solo lectura (`referencia_p8.txt`) | Cumple: 16 `OPEN` + 16 `IN_PROGRESS` = 32 |
| Congelación (`congelado/indice.json`) | Sin diferencias en código, arnés, plan y datos |

Los resultados de pago anteriores no cambian: r11 se detuvo en P2, r12 en P7 y r13 en P8. Cada uno conserva su evidencia y su veredicto original.
