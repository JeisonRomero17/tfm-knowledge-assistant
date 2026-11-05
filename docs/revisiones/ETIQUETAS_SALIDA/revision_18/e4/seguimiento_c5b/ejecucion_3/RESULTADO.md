# 3.ª secuencia C5a → C5b (2026-11-03), síntesis en Sol medium: resultado

**Autorización:** una ejecución con `../congelado_r3`, ≤ 15 llamadas por turno, ≤ 30 en total y ≤ 1,00 USD. Sol
medium en la síntesis y la generación SQL; los demás modelos y parámetros, congelados. C5b solo si C5a pasaba todos
sus criterios, en la misma conversación. Sin cambios de código ni de criterios durante la ejecución.

**Verificaciones previas:** todas pasaron (código igual a `congelado_r3`, páginas en su versión, las dos referencias
SQL iguales).

**Evidencia** (`salida/`): por turno, entradas y respuestas completas sin claves (revisado), `log.txt` y
`respuesta.json`; además `resumen.json`. La consola está en `consola.txt`. Historial en memoria: 2 turnos de una
misma conversación.

## Resultado: **la secuencia pasa** (C5a y C5b, todos los criterios)

| Turno | Resultado | Llamadas | USD (Sol / mini) |
|---|---|---|---|
| C5a listado | **pasa** 11/11 | 8 (2 Sol, 6 mini) | 0,0600 (0,0483 / 0,0117) |
| C5b total | **pasa** 10/10 | 8 (2 Sol, 6 mini) | 0,0617 (0,0445 / 0,0172) |

**Coste real: 0,1217 USD**, en 16 llamadas. Gasto real acumulado: **9,67 USD**.

### C5a: «Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.»

**SQL** (vía estructurada, sin reparación; revisión de la operación válida al primer intento):

```sql
SELECT "invoice_number", "status"
FROM public.invoices
WHERE ("status" <> 'REJECTED')
LIMIT 5;
```

**Filas:** INV-1001 PROCESSED, INV-1002 PROCESSED, INV-1004 PENDING, INV-1006 PROCESSED e INV-1007 PROCESSED. Todas
son filas de la referencia y ninguna es REJECTED.

**Respuesta publicada** (`success`, `evidence_sufficient=true`):
> Facturas de Atlas no rechazadas, con su número y estado:
> - **INV-1001** — PROCESSED
> - **INV-1002** — PROCESSED
> - **INV-1004** — PENDING
> - **INV-1006** — PROCESSED
> - **INV-1007** — PROCESSED
>
> **Criterios aplicados** — Registros de Atlas: Estado distinto de REJECTED

**Correcciones:**
- **Síntesis (Sol medium): ninguna.** Declaró los 5 identificadores con `field=invoice_number`, filas 0-4, y fue
  aceptada al primer intento.
- **Estado: una corrección.** Se activó la barrera determinista existente (`assert_population_without_exclusion`):
  la exclusión estaba dentro de `population` y se separó en su propia key. Es el comportamiento previsto de
  producción.

**Criterios (11/11):**
- sin error;
- `success`;
- sin paso fallido;
- herramienta y dominio esperados;
- sin llamadas documentales;
- sin consulta pendiente;
- respuesta publicada;
- 5 filas;
- filas de la referencia;
- ninguna REJECTED;
- cada número y estado en la respuesta.

### C5b: «¿Y cuántas son en total?» (misma conversación)

**Historial:** se cargó 1 turno. La revisión del alcance devolvió `same_selection` (`explicit_reference`).

**SQL** (vía estructurada, sin reparación): conserva `"status" <> 'REJECTED'` y **no hereda `LIMIT 5`**.

```sql
SELECT COUNT(*) AS count
FROM public.invoices
WHERE ("status" <> 'REJECTED');
```

**Filas:** `count = 18`, igual a la referencia congelada.

**Respuesta publicada** (`success`, `evidence_sufficient=true`):
> Son **18 facturas** en total.
>
> **Criterios aplicados** — Registros de Atlas: Estado distinto de REJECTED

**Correcciones:**
- **Síntesis (Sol medium): ninguna.** «18» se declaró con `field=count`, fila 0: evidencia válida.
- **Estado: ninguna.** El intérprete devolvió `changes=[]`. El revisor recibió el contrato tipificado
  (`SameSelectionStateReview`) y lo aprobó sin objeciones (`inherited_criterion_objections: []`).

**Criterios (10/10):**
- sin error;
- `success`;
- sin paso fallido;
- herramienta y dominio esperados;
- sin llamadas documentales;
- sin consulta pendiente;
- respuesta publicada;
- resultado igual a la referencia (18);
- la respuesta contiene el valor;
- historial del turno anterior cargado.

## Ramas nuevas

| Rama | ¿Se activó? | Estado |
|---|---|---|
| `[SQL REPAIR FIELD REMOVAL ALLOWED]` | **no**: no hubo reparación | **no validada con el modelo real** |
| `[ANALYSIS STATE REVIEW INCONCLUSIVE]` | **no**: el revisor no objetó | **no validada con el modelo real** |
| Contrato `SameSelectionStateReview` | sí: el modelo lo respondió con el formato tipificado | ejercitado una vez; la regla de resolución no se aplicó |
| Síntesis configurable, Sol medium | sí: las dos síntesis, sin corrección | validada una vez en este flujo |

## Qué queda validado y qué no

- **Validado una vez,** con estos datos y este código:
  - el seguimiento conversacional C5a → C5b completo, con el listado de 5 filas y el total 18;
  - el filtro conservado y el límite no heredado;
  - las respuestas publicadas con evidencia válida;
  - la síntesis en Sol medium;
  - la barrera de la exclusión en `population`.
- **No validado:**
  - las dos ramas nuevas, que no se activaron;
  - la variabilidad (una ejecución);
  - el frontend;
  - la integración.

**Estado de E4 con el código actual:**
- C1-C4 aprobados con el código de la congelación de E4. C2 y C4 son casos nuevos.
- C5a y C5b aprobados en esta secuencia, con Sol en la síntesis.
- Con todo, **no hay una ejecución única de los 6 turnos con el código final.**

Sin repeticiones, sin cambios de código ni de criterios y sin integración. La base activa, Monday y Confluence solo
se leyeron.
