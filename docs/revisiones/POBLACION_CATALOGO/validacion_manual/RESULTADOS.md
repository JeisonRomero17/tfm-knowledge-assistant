# D13: resultados de la validación manual

Plan y criterios en `../VALIDACION_MANUAL.md`. Ejecuciones reales hechas por
el usuario desde el chat, una vez cada una.

## Pregunta 1 (conversación A): "¿Cuántas facturas tiene Atlas?"

Evidencia: `pregunta1.log`. Ruta: **SQL estructurado**
(`[SQL GENERATION MODE] structured`, `[SQL STRUCTURED INPUT]`).

| Criterio | Observado | Resultado |
|---|---|---|
| Un ámbito `atlas` / `public.invoices` | `scope_id=atlas.invoices.count`, `entity=public.invoices` | Cumple |
| `criteria` solo con `population` | `criteria = {population}` | Cumple |
| Texto de `population` (solo se registra) | "Facturas electrónicas procesadas por Atlas.": la descripción del registro, usada como identificación y aceptada por la protección léxica | Registrado |
| Binding de `population` | `{"key": "population", "conditions": []}` | Cumple |
| SQL sin condición de estado | `SELECT COUNT(*) AS count FROM public.invoices;`, sin `WHERE` ni `PROCESSED` | Cumple |
| Explicación | "…(Facturas electrónicas procesadas por Atlas.). Criterios aplicados: ninguno además de la entidad." | Cumple |
| Bloque del chat | "sin filtros adicionales" | Cumple |

**Veredicto: cumple.** La descripción del catálogo, incluida la palabra
"procesadas", que coincide con el estado `PROCESSED`, solo identificó la
entidad y no añadió restricciones al SQL.

### Qué no acredita esta ejecución

- **La protección estructural no se activó.** El generador no intentó
  ninguna condición dentro de `population`, así que no hay
  `[SQL COMPILE FAILURE]`. El resultado es correcto, pero no demuestra que la
  protección funcione en real.
- **La descripción sí viaja en el contrato SQL** (`[SQL ENTRADA]`): el
  generador la recibió y no la convirtió en un filtro. En la ruta SQL
  completa, ese mismo texto lo revisarían solo los LLM, y esta pregunta no lo
  ejerce.
- **Una sola ejecución:** no es una garantía general.

## Pregunta 2 (conversación B): "Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado."

Evidencia: `pregunta2.log`, con las filas sustituidas por sus estados. Ruta:
**SQL estructurado**.

| Criterio | Observado | Resultado |
|---|---|---|
| `criteria` = `population` + exclusión | `population` + `status_exclusion` (`origin=user`, cita "que no estén rechazadas") | Cumple |
| Límite y campos fuera de `criteria` | `output_limit` y `output_columns` en `request_output` | Cumple |
| Binding de `population` | `conditions: []` | Cumple |
| Binding de la exclusión | `status` `ne` `['REJECTED']` | Cumple |
| SQL ejecutado | `WHERE ("status" <> 'REJECTED') LIMIT 5`; sin `= 'REJECTED'` ni `= 'PROCESSED'` | Cumple |
| Filas | 5 filas: PROCESSED ×4 y PENDING ×1; ninguna REJECTED | Cumple |
| Explicación | "Criterios aplicados: Facturas que no estén rechazadas." (sin la descripción) | Cumple |
| Respuesta | `status=failed`, `synthesis_validation_error` | **No cumple** (fallo de síntesis, ajeno a D13) |

**Veredicto D13: selección SQL comprobada en esta ejecución.** La exclusión se
conservó en su propia key y en el SQL. La respuesta completa **no** se
entregó: la síntesis se rechazó tras su corrección (value_undeclared y luego
claim_not_single_value). Se investiga aparte, sin modificar D13:
`../../SINTESIS_IDENTIFICADORES/`.

La protección estructural de `population` tampoco se activó aquí, porque el
generador no puso condiciones en `population`.

## Pregunta 2, repetición (conversación nueva)

- **Resultado:** `failed` por `sql_compilation_error`, antes de la síntesis.
  **No valida ni invalida D20.**
- **Causa:** el intérprete mezcló la exclusión en population. El compilador
  la rechazó pidiendo una key que la reparación no puede crear, y la
  reparación inventó `user_filter_1`, que la conservación rechazó.
- **Corrección:** `../revision_3/`. Sin validación real todavía.

## Pregunta 2, segunda repetición (conversación nueva, tras la revisión 3)

Ejecutada por el usuario, una vez. Evidencia: informe del usuario; el log no
está guardado en el repositorio.

- **D13: selección recuperada correctamente en esta ejecución.** La
  exclusión se separó en su propia key y el SQL se ejecutó correctamente.
  Vale para esta ejecución; no es una garantía general.
- **Respuesta:** `failed` por `synthesis_validation_error` (D20).
  - Intento 1: `value_undeclared` en `answer_values[1..5]:identifier`.
  - Intento 2: solo `value_undeclared` en `answer_values[0]:number`.
- Diagnóstico: `../../SINTESIS_IDENTIFICADORES/diagnostico_declaraciones/`.

## Pregunta 2, ejecución diagnóstica (conversación nueva, 2026-10-29)

Ejecutada por el usuario, una vez, en el puerto 8001 con
`SYNTHESIS_CLAIMS_DEBUG_DIR`. Respuesta: `failed`, `synthesis_validation_error`
(conversación `66eac394-e310-431f-a149-30ad7a61908c`). Log de la instancia no
entregado.

- **D20:** causa observada: se declararon los estados con su campo exacto
  (cero valores), y se rechazaron aunque todos los valores estaban respaldados.
  Detalle y corrección: `../../SINTESIS_IDENTIFICADORES/declaraciones_palabras/`.
- **D13:** sin log de esta ejecución; no se registra nada nuevo sobre la
  selección.

## Secuencia validada (conversación nueva, 2026-10-29): preguntas 2 y 3

Evidencia: `secuencia_2026-10-29.log` (identificadores sustituidos).
Conversación `eb188caa-ff02-4d20-9fd9-045e9bc2aa9c`. Ejecutada por el usuario
en el puerto 8001, una vez cada pregunta, tras la corrección de palabras de
D20.

### Pregunta 2: listado

| Criterio | Observado | Resultado |
|---|---|---|
| `criteria` = `population` + exclusión | `population` (`conditions: []`) + `status_exclusion` (cita "que no estén rechazadas") | Cumple |
| Salida fuera de `criteria` | `output` en `request_output` | Cumple |
| SQL | `WHERE ("status" <> 'REJECTED') LIMIT 5`, estructurado, sin reparación | Cumple |
| Filas | 5: PROCESSED ×4, PENDING ×1 | Cumple |
| Respuesta | `success`; los cinco números con su estado; `evidence_sufficient=true` | Cumple |
| Síntesis | Sin `[SYNTHESIS CORRECTION]` | Cumple |

### Pregunta 3 (misma conversación): "¿Y cuántas son en total?"

| Criterio | Observado | Resultado |
|---|---|---|
| Alcance | `same_selection`, `explicit_reference`; decisión `follow_up`, `changes=[]` | Cumple |
| Selección conservada | `criteria` y `selection_contract` con `status_exclusion` (`ne REJECTED`) | Cumple |
| Límite no heredado | Sin `request_output`; `limit=null` | Cumple |
| SQL | `SELECT COUNT(*) AS count FROM public.invoices WHERE ("status" <> 'REJECTED');` | Cumple |
| Respuesta | "**18** en total." (el valor de la fila, no `returned_count=1`); `evidence_sufficient=true` | Cumple |
| Síntesis | Sin `[SYNTHESIS CORRECTION]` | Cumple |

**Veredicto:** secuencia validada en ejecución real. D20, validado en esta
ejecución; D13, seguimiento comprobado.

### Qué no acredita

- **No es una garantía general:** una ejecución por pregunta; el
  cumplimiento depende del modelo.
- **No explica los fallos anteriores:** el número sin declarar de la segunda
  repetición sigue sin observarse.
- **No observa la regla de palabras:** sin corrección no se escribió el
  diagnóstico, así que no se sabe si se declararon estados.
- **El 18 no se contrastó** con una consulta de referencia independiente;
  coincide con la fila del SQL validado.
- **Cobertura:** solo la vía estructurada, una exclusión y una entidad.
  Siguen abiertas las limitaciones de D13: condición omitida sin key, vía SQL
  completa, valores categóricos y detección léxica de exclusiones.
