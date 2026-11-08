# Revalidación de `referencia_r9`: resultado de la ejecución única

Fecha: 2026-11-08. Autorizada con la preparación congelada en `1e65148`. Sin cambios de código, criterios ni referencias, y sin repeticiones.

**Resultado: pasa.** T1, T2 y E6 × 3 cumplen todos sus criterios. Con E3b, C5a y C5b, aprobados con r8 y cuyas solicitudes no cambian, quedan revalidados los casos del plan. Son señales, no tasas.

| Caso | Resultado | Tiempo | Intentos | Coste | Exactitud | Forma del SQL | Reparación SQL |
|---|---|---|---|---|---|---|---|
| T1 | **Pasa** | 29,0 s | 8 | 0,075434 USD | 40, igual a la referencia | Estructurada: `created_at < CURRENT_DATE` | No |
| T2 | **Pasa** | 20,3 s | 8 | 0,055851 USD | 30, igual a la referencia | Estructurada: `created_at < CURRENT_DATE` | No |
| E6_r1 | **Pasa** | 85,5 s | 10 | 0,228252 USD | Luis Mendoza 4, Diego Salazar 3, José Castro 3 | SQL completo, `CASE … > INTERVAL` | No |
| E6_r2 | **Pasa** | 74,2 s | 11 | 0,226221 USD | Igual | SQL completo, `CASE … > INTERVAL` | No |
| E6_r3 | **Pasa** | 79,4 s | 10 | 0,234153 USD | Igual | SQL completo, `CASE … > INTERVAL` | No |

**Totales:** 5 peticiones de 5, 47 intentos de 90, 0 reintentos del SDK, 0 intentos rechazados, **0,819911 USD** de 5,00 USD (F3 0,131285; F4 0,688626) y **reserva imputada 0 USD**. Gasto real acumulado: ≈ 15,18 USD.

**Correcciones:** 0 de síntesis, 0 reparaciones SQL y 0 correcciones de fragmentos. El estado de análisis usó su corrección única en T1, T2 y E6_r2.

**Vínculo valor-fila:** en E6, 3 valores vinculados y 1 de otra fuente por ejecución; 0 contradicciones y 0 no comprobados.

**Comprobaciones previas:** día UTC y «antes de hoy», ambas cumplen. Perfil `validated`. Reglas sin cambios.

## Qué acredita

- **T1 y T2:** el modelo usó el tipo `before_current_day`; el día se comprobó en la transacción y la respuesta lo muestra. T2 avisó de `public.invoices.created_at`, sin asignarle zona.
- **E6:** contraste bajo el contrato UTC completo en las 3: matriz 30/30, complementos 7/7, identidad, 15/15 contraejemplos, ejecutor igual a la referencia y mismas filas con conexiones en UTC y Lima. La comprobación documental aceptó el SQL a la primera y el instante se muestra en la respuesta.
- **SQL aislado en Lima (diagnóstico):** también dio 30/30, 7/7 e identidad, porque el SQL generado usa `AT TIME ZONE`.
- **Forma `CASE … > INTERVAL`:** las 3 ejecuciones usaron esta forma, aceptada sin reparación.

## Límites

- **Una ejecución por caso, salvo E6:** señales, no tasas.
- **T1 y T2 no demuestran la frontera entre días** por sus recuentos; la acreditan las comprobaciones específicas.
- **El vínculo no llegó a bloquear:** ningún caso produjo una contradicción, así que su bloqueo solo está probado sin llamadas.
- **La ruta de aclaración de C5b** no se ejercitó con el LLM.
- **E3b y C5 no se repitieron con r9.**

## Defecto de presentación observado (sin corregir)

En T1 y T2, «Criterios aplicados» muestra `created_at: menor que`, sin el operando. El valor y el día son correctos y aparecen en otras líneas. `scope_descriptions` compone la frase con `values`, que aquí está vacío. Corregirlo cambia código y requiere una nueva referencia.

## Evidencia

`salida/`, con el resumen, los resultados por fase y turno, los registros y las comprobaciones previas; y `consola.txt`.
