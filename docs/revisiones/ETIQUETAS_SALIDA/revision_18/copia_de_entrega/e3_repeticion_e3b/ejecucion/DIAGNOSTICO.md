# Repetición única de E3b (2026-11-01): resultado y diagnóstico

Autorización: una ejecución de E3b con `repeticion_e3b/congelado`, ≤ 15 llamadas y ≤ 1,00 USD; mismos criterios,
modelos, aislamiento y reglas de parada; sin reintentos del SDK; solo la reparación de producción. E3a no se repite.
Antes de llamar: código igual a la congelación (84 ficheros), páginas en su versión y referencia sin cambios.

Evidencia, en `salida/`:
- `e3b/entradas.jsonl`: peticiones completas, sin claves;
- `e3b/llamadas.jsonl`: respuestas completas;
- `e3b/log.txt` y `e3b/respuesta.json`;
- `resumen.json`; la consola está en `consola.txt`.

Sin cambios de código ni de criterios durante la prueba.

## Resultado: no pasa (4 de 6 criterios)

| Criterio | |
|---|---|
| sin error | sí |
| estado `success` | **no**: `failed`, `synthesis_validation_error` |
| sin paso fallido | sí |
| sin llamadas documentales | sí |
| resultado igual a la referencia | **sí**: CLOSED 2, IN_PROGRESS 4, OPEN 4 |
| la respuesta contiene cada fila | **no**: no se publicó respuesta |

9 llamadas (1 Sol, 8 mini), **0,0616 USD**. Gasto real acumulado: **9,09 USD**.

## Recorrido

1. **Plan de salida** (mini): un campo con columnas `support.cases.status`, y esta vez **declaró `group_by`**.
   La vía SQL completa salió de esa declaración; la comprobación de capacidades no registró nada (ver la segunda
   observación).
2. **Generación** (Sol, `RelatedSQLGenerationResult`):
   `SELECT c.status, COUNT(*) AS total_casos FROM support.cases AS c WHERE c.priority = 'HIGH' GROUP BY c.status;`
   Las revisiones de criterios y de operación lo aceptaron. Se ejecutó **sin reparación** y el resultado es igual
   a la referencia.
3. **Síntesis** (mini): el cuerpo era correcto («3 estados»; CLOSED: 2, IN_PROGRESS: 4, OPEN: 4). Pero cada
   cifra de fila se declaró con `field: "rows"` y `row: n`, en lugar de la columna `total_casos`. El contrato
   (`ValueReference.field`) pide «columna de las filas SQL».
   - El backend rechazó las tres declaraciones: `reference_invalid`, «fila o columna inexistente: rows».
   - **Única corrección:** mini devolvió exactamente las mismas declaraciones.
   - Resultado: `SynthesisEvidenceError`, la respuesta no se publica y el estado es `failed`. **No se publicó
     ninguna cifra sin verificar.**

## Clasificación

- **Causa directa:** error del modelo de síntesis (gpt-5.4-mini). Incumplió un contrato documentado (`field` es
  una columna SQL) y repitió el error tras la corrección. El backend actuó como está diseñado: rechazó la
  procedencia no verificable y no publicó.
- **Debilidad de diseño que contribuye:** el mensaje de corrección nombra el campo rechazado (`rows`) pero no las
  columnas que la evidencia citada sí tiene (`status`, `total_casos`). El modelo recibe qué está mal, pero no
  cuál es el campo válido. No está demostrado que con esa información lo habría corregido.
- **No es un efecto de la opción 1 ni de la reparación:** el SQL fue correcto y no hubo reparación. La síntesis
  es la misma que validó E3a.

## Segunda observación: debilidad de la opción 1, visible en este plan

- En este recorrido, los dos criterios citan **la pregunta entera**:
  - `population`: «¿Cuántos casos de prioridad HIGH hay en Cobalto por estado?»;
  - `priority`: la misma cita.
- El campo de salida (`status`) también cita la pregunta entera. Con la regla implementada, la cita del campo
  queda «cubierta por criterios», así que se clasifica como solo filtro y `grouping_dimensions` devuelve `[]`.
  Reproducido offline con el plan y el ámbito grabados.
- **Consecuencia:** si mini no hubiera declarado `group_by`, el backend habría vuelto a elegir la vía
  estructurada, como en la 2.ª E3.
- **La cobertura no es una prueba de filtro** cuando las citas de los criterios no discriminan: son el texto
  entero, o el mismo tramo compartido por varios criterios y por el campo. La comprobación sigue siendo correcta
  para E3b de la 2.ª E3, donde las citas eran precisas, pero no es robusta frente a citas amplias.

## Opciones (no aplicadas; requieren tu decisión)

1. **Corrección de síntesis más informativa** (determinista, genérica): para `fila o columna inexistente`,
   incluir las columnas de esa evidencia (por ejemplo, `available_fields`: `status`, `total_casos`) y el formato
   `field=<columna>, row=<n>`. No añade llamadas; sigue habiendo una sola corrección. Se prueba offline con las
   respuestas grabadas, pero eso solo muestra el mensaje, no lo que haría el modelo.
2. **Modelo de síntesis configurable** (como `sql_generation`) y una comparación sobre la petición grabada, igual
   que la comparación de generación. Tiene coste, aunque pequeño.
3. **Reforzar la opción 1:** la cobertura solo cuenta como filtro cuando la cita del criterio de filtro
   discrimina. No discrimina si coincide con la de la población o con la de otro campo, ni si es la pregunta
   entera. En los demás casos, dimensión y SQL completo. Se verifica offline con este plan grabado y con el de la
   2.ª E3.

Mi recomendación es 1 y 3, ambas sin llamadas. Después, una nueva repetición única de E3b, si la autorizas.

E3a, E4 y la integración: sin cambios. La base activa y Confluence, solo leídas.
