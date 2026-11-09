# Coherencia del estado actual: resultados offline de `referencia_r15`

Fecha: 2026-11-08. Sin llamadas de pago. La preparación está en `PREPARACION.md`.

| Comprobación | Resultado |
|---|---|
| Regresión encadenada (`verificar_periodos_robustez.py`) | 1559 pruebas, 37 omitidas, 0 fallos |
| Ejecución de cada `TestCase` una sola vez | También 1559: la cadena no pierde pruebas |
| Las dos salidas reales de P8 (`P8EstadoCoherenteTests`) | r13 (estado duplicado) y r14 (`answerable=false`) activan la corrección única; continúan si se quita la clave y se detienen sin SQL si vuelve |
| Salida de aclaración (`SalidaAclaracionTests`) | La síntesis real de r14 se publica como aclaración que se puede responder. Las respuestas reales de r13 no cambian; una imposibilidad sigue siendo explicación; con fallos no se aclara |
| Reproducción de P1 a P7 desde el estado (`RecorridoDesdeEstadoTests`) | Mismas llamadas, misma solicitud SQL, mismo SQL y mismos límites |
| Mutantes del flujo temporal (`../mutantes_d10_resultado.txt`) | 42 de 42 detectados. Dos sobrevivieron en la primera tanda y se detectan tras añadir pruebas directas |
| Mutantes de la ruta de P8 en el arnés (`mutantes_arnes_r15_resultado.txt`) | 9 de 9 detectados |
| Arneses offline | 141 de 141: r15 (16), periodos (32), HTTP (23), E3b (9), medición (6), r8 (46), r9 (9) |
| Comprobaciones de zona, solo lectura | Día UTC, «antes de hoy» y periodos cumplen |
| Referencia de P8, solo lectura (`referencia_p8.txt`) | Cumple: 16 `OPEN` + 16 `IN_PROGRESS` = 32 |
| Congelación (`congelado/indice.json`) | Sin diferencias en código, arnés, plan y datos |

**Ninguna de estas comprobaciones es una ejecución real de r15.** Los resultados de pago anteriores conservan su evidencia y su veredicto: r11 se detuvo en P2, r12 en P7, r13 y r14 en P8.
