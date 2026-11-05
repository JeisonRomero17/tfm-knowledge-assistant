# Comparación de modelos de síntesis (2026-11-03): resultado

**Autorización:** una ejecución, ≤ 12 llamadas y ≤ 1,50 USD, con las peticiones y validaciones congeladas
(`../congelado`, `../PREPARACION.md`). Producción sin cambios. Sin reutilización automática de declaraciones. C5a y
C5b no se repiten.

**Verificaciones previas:** código y entradas grabadas iguales a la congelación; ambas peticiones reconstruidas,
idénticas byte a byte a las grabadas (llamadas 7 y 8).

**Evidencia** (`salida/`):
- `entradas.jsonl`: las 12 peticiones completas;
- `llamadas.jsonl`: las respuestas completas, con tokens y coste;
- `resultados.json`: la evaluación por llamada;
- `resumen.json`; la consola está en `consola.txt`.

Sin claves (revisado).

## Resultado por modelo y petición

| Petición | gpt-5.4-mini (control) | gpt-6.1-sol medium |
|---|---|---|
| **Generación inicial** (llamada 7) | **3/3 correctas** | **3/3 correctas** |
| **Corrección** (llamada 8) | **2/3 correctas**; 1 incorrecta | **3/3 correctas** |

**Llamadas:** 12 de 12, sin paradas ni errores del proveedor.

**Coste real: 0,0940 USD**, de los que 0,0190 son de mini (6 llamadas, 0,0030-0,0038 cada una) y 0,0750 de Sol (6
llamadas, 0,0056-0,0328 cada una; las primeras sin caché de entrada). Gasto real acumulado: **9,55 USD**.

**Detalle por criterio** (todas las salidas):
- **Respuesta correcta y cobertura:** 12/12 con las 5 filas (5/5) y sin identificadores ajenos.
- **Aceptada por producción:** 11/12. Solo falla la corrección 2 de mini.
- **Referencias válidas:** 11/12. Solo falla la corrección 2 de mini.
- **Conservación** (correcciones): Sol 3/3; mini 2/3.

### La salida incorrecta (mini, corrección, repetición 2)

Reproduce **exactamente** el fallo grabado:
- corrigió todas las referencias de identificadores y estados (`invoice_number` y `status`, filas 0-4);
- **perdió la declaración válida de «5»**, aunque el cuerpo seguía diciendo «5 facturas»;
- resultado: `value_undeclared` y rechazo de producción.

### La generación inicial

Ninguna de las 6 salidas repitió el defecto del 1.er intento grabado (`field: "rows.invoice_number"`). Con mini,
la misma petición dio 1 fallo en la ejecución grabada y 0 en 3 repeticiones aquí.

## Conclusiones (limitadas a este caso y a estas dos configuraciones)

1. **En la corrección de este caso, Sol medium no reprodujo el fallo** (0 de 3). Mini lo reprodujo 1 vez de 3, a
   la que se suma el fallo grabado.
2. **En la generación inicial de este caso, ambos modelos dieron salidas válidas 3/3.** El defecto grabado de mini
   no se repitió, así que su aparición depende de la variabilidad del modelo, no de la petición.
3. **Tres repeticiones no bastan para estimar tasas:**
   - 0/3 fallos de Sol es compatible con una tasa de fallo no nula;
   - la diferencia en la corrección (2/3 frente a 3/3) es una sola salida;
   - la comparación no mide el flujo completo, porque la corrección que recibió Sol fue la construida a partir del
     1.er intento de mini.
4. **Sobre el objetivo:** en este caso, cambiar mini por Sol medium en la síntesis eliminó el fallo observado en
   las 6 llamadas de Sol. No demuestra que lo resuelva en general.

## Lo que quedaría por decidir (no aplicado)

- **Si se adopta Sol para la síntesis:** hacer configurable la etapa de síntesis en `llm_config`, con mini por
  defecto, como ya se hizo con la generación SQL. Después, validar el flujo completo C5a → C5b en una ejecución
  autorizada. Coste por llamada de síntesis: ≈ 0,006-0,033 USD con Sol, frente a ≈ 0,003-0,007 con mini.
- **Alternativa o complemento, sin cambiar de modelo:** la reutilización determinista de declaraciones ya
  verificadas. Queda en espera, por tu decisión.

Producción no cambió. No se reutilizaron declaraciones. No se repitieron C5a ni C5b. No se integró nada.
