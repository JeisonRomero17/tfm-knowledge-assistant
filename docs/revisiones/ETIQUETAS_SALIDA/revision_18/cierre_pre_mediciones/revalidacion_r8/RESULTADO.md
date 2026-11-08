# Revalidación de `referencia_r8`: resultado de la ejecución única

Fecha: 2026-11-08. Autorizada con la preparación congelada en `1f7c4c9`. Sin cambios de código, criterios ni referencias durante la ejecución, y sin repeticiones.

**Resultado: no pasa.** Se detuvo en T1, como estaba previsto. E3b, C5a y C5b pasaron. **T2 y E6 no se ejecutaron**, así que `referencia_r8` no está revalidada.

| Caso | Resultado | Tiempo | Intentos | Coste | Exactitud | Reparación SQL | Vínculo valor-fila |
|---|---|---|---|---|---|---|---|
| E3b | **Pasa** | 29,5 s | 8 | 0,084035 USD | CLOSED 2, IN_PROGRESS 4, OPEN 4 | no | 3 vinculados, 0 contradicciones |
| C5a | **Pasa** | 24,7 s | 7 | 0,059445 USD | 5 facturas de la referencia, ninguna REJECTED | no | 5 vinculados, 0 contradicciones |
| C5b, ruta directa | **Pasa** | 20,6 s | 8 | 0,062071 USD | 18 | no | una fila: fuera de alcance |
| **T1** | **No pasa** | 29,7 s | 7 | 0,053093 USD | Sin valor: no respondida | no se llegó a generar SQL | sin evidencia |
| T2 | No ejecutado | | | | | | |
| E6 × 3 | No ejecutado | | | | | | |

**Totales:** 4 peticiones de 9, 30 intentos de 135, 0 reintentos del SDK, 0 intentos rechazados, **0,258644 USD** de 5,00 USD y **reserva imputada 0 USD**. Correcciones de síntesis: 0. Contradicciones detectadas: 0. No comprobados: 0.
Gasto real acumulado: ≈ 14,36 USD.

**Estado tras la ejecución:** reglas sin cambios y servidores detenidos. Comprobación previa del día UTC: cumple. Perfil `validated` en `[LLM CONFIG]`.

## Diagnóstico de T1

**Clasificación: fallo del prototipo (límite funcional).** No es un fallo externo: las 7 llamadas devolvieron 200 y no hubo errores de fuentes. No es una limitación del evaluador: los criterios detectaron bien que no había respuesta y la referencia de 40 es correcta.

**Qué ocurrió:**
1. La planificación y el estado de análisis fueron correctos: `sql_query` en `cobalto` y un criterio «Casos creados antes de hoy». El estado necesitó su corrección única, porque `population` incluía «creados».
2. El recuento es una consulta simple, y estas deben usar `structured_query` (`[SQL GENERATION MODE] structured`).
3. La representación estructurada solo admite valores `literal`, `derived` o `documentation`. **No puede expresar un límite relativo al instante actual** como `CURRENT_DATE`.
4. El generador lo declaró y no produjo SQL: «El conteo requiere filtrar created_at < CURRENT_DATE… el modo estructurado obligatorio solo admite valores literales y no permite representar este límite temporal dinámico; se necesita habilitar el modo SQL».
5. La síntesis respondió que no se podía determinar, con `evidence_sufficient = false`. No inventó ningún valor.

**Consecuencia:** un recuento simple relativo a «hoy» no se puede responder hoy. El comportamiento es controlado, pero el usuario recibe «no se pudo determinar» aunque el dato exista. Fijar la sesión y comprobar el día no llegó a ejercitarse con el LLM, porque no se ejecutó ningún SQL con instante actual.

## Qué acredita y qué no esta ejecución

- **Acredita (señal, una ejecución por caso):** con r8, E3b y el listado de Atlas con su seguimiento pasan con el prompt de Q4 ya limpio, y el vínculo valor-fila no rechazó ninguna respuesta correcta.
- **C5b tomó la ruta directa:** la ruta con aclaración sigue probada solo sin llamadas.
- **No acredita:** E6 ni la revisión documental con los nuevos hechos de zona; la referencia temporal y el día actual con el LLM; T2 y su aviso de columna sin zona.

## Evidencia

`salida/` contiene el resumen, los resultados por fase y turno, los registros y la comprobación previa. `consola.txt` guarda la salida de la ejecución.
