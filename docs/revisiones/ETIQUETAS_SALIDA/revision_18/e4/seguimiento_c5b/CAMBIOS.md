# C5b de E4: objeción no concluyente en un seguimiento same_selection verificado (sin llamadas)

Fecha: 2026-11-03. Cambio en prototype_r18, sin integrar. Diff: `CAMBIOS.diff`. Bases en `base/`: la de
`analysis_state_service.py` es la de `prototype` y coincide por sha256 con la congelación de E4. Es el único
fichero de producción que cambia.

Diagnóstico de partida: `../ejecucion/RESULTADO.md`.

## Cambio (`analysis_state_service.py`)

**Cuándo se activa.** Solo si se cumplen todas estas condiciones:
- la política del turno es `same_selection`;
- la comprobación determinista (`validate_selection_preservation`) confirmó que el candidato conserva
  **exactamente** la selección y todos sus filtros heredados;
- no es una normalización de `population`;
- no es la retirada ya ausente validada.

En ese caso, la revisión del estado usa `SameSelectionStateReview`: es `AnalysisStateReview` más
`inherited_criterion_objections`, una lista de `{error_index, scope_id, key, claim}` con
`claim ∈ {presentation_not_membership, other}`. Lleva además una nota que dice que la selección ya se verificó y
que la presentación anterior está aparte (`previous_request_output`).

**Regla determinista** (`inherited_presentation_objections`). Un error se trata como **no concluyente** solo si
exactamente una objeción tipificada lo vincula con:
- `claim=presentation_not_membership`;
- una key **heredada**, del ámbito ejecutado del análisis anterior;
- una key distinta de `population`.

Lo que ocurre entonces:
- se registra `[ANALYSIS STATE REVIEW INCONCLUSIVE]`, solo con claves (`scope_id`, `key`, `claim`) y sin textos;
- el error se retira de los que bloquean;
- **no consume la corrección**: si no queda ningún otro defecto, el estado se acepta.

**Lo que no cambia:**
- Cualquier otra objeción sigue bloqueando y consume la única corrección: `claim=other`, key `population`, key no
  heredada, otro ámbito, índice fuera de rango, objeciones contradictorias sobre el mismo error o errores sin
  tipificar.
- Si quedan errores, la corrección recibe **solo** los que bloquean; el no concluyente no se le envía.
- `valid=false` sin errores sigue bloqueando.
- La composición de `population` (`uncertain`, `requires_normalization`, auditoría contradictoria, normalización
  que pierde restricciones) sigue bloqueando.
- **Añadir, quitar o modificar filtros sigue bloqueado** por la barrera determinista, antes de la revisión.
- **Las demás vías no cambian:** sin `same_selection`, la revisión usa `AnalysisStateReview` sin la nota, con la
  misma petición que antes. Afecta a E3a, E3b y C1-C5a de E4, que no tenían política de selección.

**Qué decide el modelo y qué el backend.** El modelo solo tipifica su propia objeción. El backend no interpreta
el texto ni usa palabras clave: comprueba que la selección es idéntica, que la key es heredada y distinta de
`population`, y que el vínculo es único. Si el modelo no tipifica la objeción, el comportamiento es el anterior.

**El límite y las columnas del listado no restringen el conteo.** Están en el `request_output` del turno anterior,
que solo llega como referencia (`previous_request_output`). El estado aceptado no tiene `request_output` para el
ámbito, y el contrato SQL vinculado contiene solo `population` y `status`, sin el límite 5.

## Pruebas (`verificar_reglas_automaticas.py`, `ReglasSeguimientoMismaSeleccionTests`, 6)

1. **Fallo grabado reproducido.** Con la salida del revisor tal como se grabó (sin objeción tipificada):
   - la petición del intérprete es **idéntica a la grabada**;
   - la revisión usa el contrato nuevo y la entrada de datos grabada;
   - se repite el recorrido: corrección que retira `status`, barrera, 3 llamadas.
2. **Objeción tipificada.** La misma salida grabada, con la objeción tipificada `presentation_not_membership`
   sobre `status`, lo que el texto del error afirma:
   - no concluyente y sin corrección (2 llamadas);
   - criterios iguales a los heredados;
   - sin `request_output` del ámbito;
   - el plan grabado del turno, vinculado, da un contrato SQL con `population` y `status` y sin límite;
   - el conteo estructurado compila a `"status" <> 'REJECTED'` **sin LIMIT**;
   - ejecutado en SQLite sobre las filas congeladas de E4 (18 no rechazadas y 12 rechazadas), devuelve **18**, la
     referencia.
3. **Otras objeciones siguen bloqueando y consumen la corrección** (8 casos): `claim=other`, `population`, key no
   heredada, otro ámbito, índice fuera de rango, objeciones duplicadas, `valid=false` sin errores y población
   `uncertain`.
4. **Un segundo error sin tipificar** sigue bloqueando, y la corrección recibe solo ese error.
5. **Cambios de selección bloqueados** antes de cualquier revisión: añadir, quitar y modificar.
6. **Sin `same_selection`:** contrato anterior (`AnalysisStateReview`) sin la nota.

**Ajuste justificado:** `verificar_auditoria_poblacion.test_legacy_exact_preservation_does_not_skip_new_audit`
fijaba el formato exacto en esta vía. Ahora comprueba que es una subclase con todos los campos de auditoría. Lo que
la prueba protege, que la auditoría completa se ejecuta, se conserva.

## Mutantes

**7/7 detectados por su prueba** (`mutantes_resultado.txt`, una invocación por mutante):
- objeción no resuelta;
- cualquier tipo resuelto;
- objeciones duplicadas aceptadas;
- `population` resoluble;
- clave no heredada resoluble;
- `valid=false` sin errores aceptado;
- contrato tipificado en todas las vías.

## Regresión

1262 pruebas: 1225 aprobadas, 37 archivadas, 0 fallidas. Arneses: `prueba_e4_offline.py` 11/11 y
`prueba_c5_offline.py` 5/5.

## Observación (sin cambiar)

La vía rápida de conservación exacta (`audit_reusable`) no se usa en real. El estado guardado del turno anterior
no conserva `population_composition_audit`, como se ve en el `analysis_state` de C5a en E4, así que el revisor LLM
siempre se consulta en los seguimientos. Corregirlo saltaría la revisión entera, que es más de lo pedido. Queda
anotado.

## Límites

- **Depende del modelo:** el revisor debe tipificar su objeción. Si no lo hace, C5b puede fallar igual que en E4
  (de forma controlada, sin cifra errónea).
- El contrato nuevo cambia la petición de la revisión **solo** en esta vía. No se ha validado con el LLM real.
