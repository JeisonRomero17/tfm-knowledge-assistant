# Cierre del flujo temporal: resultados offline de `referencia_r14`

Fecha: 2026-11-08. Sin llamadas de pago. La preparación está en `PREPARACION.md`.

| Comprobación | Resultado |
|---|---|
| Regresión encadenada (`verificar_periodos_robustez.py`) | 1536 pruebas, 37 omitidas, 0 fallos |
| Ejecución de cada `TestCase` una sola vez | 1536 pruebas en 274 clases: la cadena no pierde pruebas |
| Reproducción desde el estado de análisis (`RecorridoDesdeEstadoTests`) | P1 a P8, incluidos los seguimientos P3b y P6: mismas llamadas de estado, misma solicitud SQL, mismo SQL y mismos límites; P8 solo pierde su condición repetida |
| P8 frente a D5 (`P8FrenteAmbiguoTests`) | La forma con verbo se responde; la forma sin verbo pide aclaración con los mismos criterios |
| Mutantes del flujo temporal (`../mutantes_cierre_resultado.txt`) | 29 de 29 detectados |
| Mutantes del arnés de periodos | Ninguno sobrevive |
| Mutantes de la ruta de P8 en el arnés (`mutantes_arnes_r14_resultado.txt`) | 9 de 9 detectados |
| Arneses offline | 140 de 140: r14 (15), periodos (32), HTTP (23), E3b (9), medición (6), r8 (46), r9 (9) |
| Comprobaciones de zona, solo lectura | Día UTC, «antes de hoy» y periodos cumplen |
| Referencia de P8, solo lectura (`referencia_p8.txt`) | Cumple: 16 `OPEN` + 16 `IN_PROGRESS` = 32 |
| Congelación (`congelado/indice.json`) | Sin diferencias en código, arnés, plan y datos |

Los resultados de pago anteriores no cambian: r11 se detuvo en P2, r12 en P7 y r13 en P8. Cada uno conserva su evidencia y su veredicto original. **Ninguna de estas comprobaciones es una ejecución real de r14:** P1 a P7 son ejecución real de r13 más reproducción offline en r14.
