# 2.ª secuencia C5a → C5b (2026-11-03): resultado y diagnóstico

**Autorización:** una ejecución con `../congelado_r2`, según `../PREPARACION_2.md`. Límites: ≤ 15 llamadas por
turno, ≤ 30 en total y ≤ 1,00 USD. C5b solo si C5a pasaba, en la misma conversación. Sin repeticiones ni cambios de
criterios.

**Verificaciones previas:** todas pasaron (código igual a `congelado_r2`, páginas en su versión, las dos referencias
SQL iguales).

**Evidencia** (`salida/`): `C5a_seguimiento_listado/` (entradas y respuestas completas sin claves, `log.txt`,
`respuesta.json`) y `resumen.json`; la consola está en `consola.txt`.

## Resultado: no pasa; C5b no se ejecutó

| Turno | Resultado | Llamadas | USD |
|---|---|---|---|
| C5a listado | **no pasa**: SQL correcto, síntesis rechazada (`synthesis_validation_error`) | 8 (1 Sol, 7 mini) | 0,0642 |
| C5b total | **no ejecutado**: C5a no pasa | 0 | 0 |

**Coste real: 0,0642 USD.** Gasto real acumulado: **9,46 USD**.

**Criterios de C5a:**

| Criterio | Resultado |
|---|---|
| sin error | sí |
| estado `success` | **no** |
| sin paso fallido | sí |
| herramienta y dominio esperados | sí |
| sin llamadas documentales | sí |
| sin consulta pendiente | sí |
| respuesta publicada | **no** |
| 5 filas | sí |
| filas de la referencia | sí |
| ninguna REJECTED | sí |
| la respuesta contiene cada fila | **no**, porque no se publicó |

**SQL ejecutado** (vía estructurada, sin reparación):

```sql
SELECT "invoice_number", "status"
FROM public.invoices
WHERE ("status" <> 'REJECTED')
LIMIT 5;
```

Filas: INV-1001 PROCESSED, INV-1002 PROCESSED, INV-1004 PENDING, INV-1006 PROCESSED e INV-1007 PROCESSED. Son
iguales a filas de la referencia y ninguna es REJECTED. La revisión de la operación fue `valid=true` al primer
intento.

**Respuesta:** ninguna publicada. El cuerpo generado era correcto («Aquí tienes 5 facturas…» con las 5 filas),
pero no superó la validación de procedencia.

## Ramas nuevas: ninguna se activó

- **`[SQL REPAIR FIELD REMOVAL ALLOWED]`: no se activó.** Esta vez el plan de salida no añadió `invoice_id` y no
  hubo reparación. **No está validada con el modelo real.**
- **`[ANALYSIS STATE REVIEW INCONCLUSIVE]`: no se activó.** C5b no se ejecutó, y C5a es una petición nueva que usa
  el contrato anterior. **No está validada con el modelo real.**

## Diagnóstico de C5a (sin corregir)

1. **Síntesis, 1.er intento** (mini):
   - el cuerpo era correcto;
   - declaró bien «5» (`result_summary.returned_count`), una declaración **válida**;
   - citó cada identificador y estado con `field: "rows.invoice_number"` / `"rows.status"`, lo que da
     `reference_invalid`;
   - además declaró los estados como valores, lo que da `claim_not_single_value`.
2. **Corrección única:** recibió `sql_reference_fields` con `available_columns: ["invoice_number", "status"]`
   (opción 1, segunda vez en real) y, en `value_claim_issues`, que los estados no son valores.
3. **Síntesis, 2.º intento:** corrigió todos los identificadores (`field: "invoice_number"`, filas 0-4) y los
   estados. Pero **retiró la declaración válida de «5»**, aunque el cuerpo seguía diciendo «5 facturas». Resultado:
   `value_undeclared` para `answer_values[0]` y síntesis rechazada. No se publicó ninguna cifra sin verificar.

**Clasificación:**
- **Fallo de regresión** de C5a, que pasó en E4 y el 2026-10-29, causado por un **error del modelo de síntesis**
  (gpt-5.4-mini): al corregir, perdió una declaración que ya era válida. La instrucción de la corrección ya decía
  «conserva las declaraciones válidas» y `answer_values` listaba el «5».
- **La ayuda de columnas (opción 1) funcionó:** las referencias del 2.º intento a columnas reales son válidas. El
  defecto restante es otro.
- **No lo causan los cambios recientes:** el SQL y la revisión fueron correctos, no hubo reparación, y la rama del
  estado no intervino.

**Debilidad de diseño visible:** la corrección regenera todas las declaraciones, y una ya verificada puede
perderse. El backend la había verificado en el 1.er intento contra la misma evidencia.

## Opciones (no aplicadas; requieren tu decisión)

1. **Conservar declaraciones ya verificadas** (determinista, sin llamadas). Tras la corrección, una declaración del
   1.er intento que el backend validó se reutiliza para un valor del 2.º cuerpo que quede sin declarar, solo si:
   - ese valor aparece literalmente en el nuevo cuerpo;
   - la declaración vuelve a superar la validación contra la misma evidencia: misma referencia y mismo valor.

   No se acepta nada que el backend no verifique de nuevo. Se prueba offline con estas dos respuestas grabadas.
2. Incluir en la corrección la lista explícita de declaraciones válidas que deben copiarse literalmente. Es
   orientación al modelo, sin garantía.
3. Modelo de síntesis configurable y comparación sobre la petición grabada (con coste).

Recomiendo la 1, sin llamadas.

## Qué queda validado y qué no

- **Validado una vez en real en este turno:**
  - el SQL de C5a (vía estructurada, filtro y límite correctos);
  - que la ayuda de columnas lleva a referencias válidas (segunda observación real, tras E4).
- **No validados en real:**
  - el seguimiento C5b;
  - la rama `INCONCLUSIVE`;
  - la rama `FIELD REMOVAL`;
  - la respuesta publicada de C5a con este código.

Sin repeticiones automáticas, sin cambios de código ni de criterios, sin integración. La base activa y Confluence
solo se leyeron, y el historial quedó en memoria.
