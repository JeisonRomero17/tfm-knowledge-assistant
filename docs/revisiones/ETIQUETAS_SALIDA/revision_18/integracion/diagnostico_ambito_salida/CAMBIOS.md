# Diagnóstico de ámbito no ejecutado con salidas (2026-11-05)

**Origen:** la prueba desde el frontend (trace `176fb1838898`). Diagnóstico en
`../prueba_frontend/ejecucion_1_fallida/DIAGNOSTICO.md`.

**Código:** solo `backend/app/services/analysis_state_service.py`; diff en `CAMBIOS.diff`, con base = `referencia_r4`
por sha256. Nueva referencia de código: `../referencia_r5/indice.json`.

## Cambio

1. **`unexecuted_output_scope_error(change)`,** nueva:
   - en un `mode` distinto de `clarify`, detecta los ámbitos **no ejecutados** que declaran claves `kind=output`;
   - nombra cada uno: «ámbito 'step_2' (entidad support.agents), claves output: agent_name»;
   - explica las dos alternativas:
     1. salida de la población ejecutada: las claves pasan como `kind=output` al ámbito ejecutado, con su cita
        literal, y el ámbito sobrante se elimina;
     2. consulta independiente que requiere otro paso SQL: no se convierte en salida; se devuelve como población
        propia y el paso se detiene.
   - Solo describe: no mueve claves ni fusiona ámbitos.
2. **En el ciclo de `resolve`:**
   - el diagnóstico se añade, en la **misma y única corrección**, al error existente de `merge_analysis_change`
     («Se declaró una salida para una población que no se ejecuta.», ahora también en
     `OUTPUT_SCOPE_MERGE_ERROR`), igual que `SINGLE_POPULATION_ERROR`;
   - si los dos aplican, van juntos;
   - el texto de `merge_analysis_change` no cambia.
3. **Instrucción de la corrección:**
   - para este error estructural, «Corrige la extracción de la cita; …» se sustituye por «Corrige la estructura de
     ámbitos con una de las dos alternativas indicadas; no cambies a clarify por este error ni inventes umbrales.
     Si mueves una clave, conserva su cita literal.»;
   - si en el mismo intento hubo otro defecto (por ejemplo, una cita), se añade «Corrige también el otro defecto
     rechazado; si es una cita, corrige su extracción.»;
   - la regla de citas literales (`evidence_quote` literal y `QUOTE_RULE`) se mantiene siempre;
   - en el resto de errores, el texto es idéntico byte a byte al anterior.

## Lo que no cambia

- Una única corrección, el prompt del intérprete (la primera petición grabada es idéntica), la revisión del estado,
  `merge_analysis_change` y la barrera del orquestador (`len(selected) != 1`).
- Sin fusiones automáticas ni validaciones relajadas.
- Si la corrección repite la estructura, el paso falla igual que antes.

## Pruebas

**`verificar_diagnostico_ambito_salida.py`** (nueva hoja de la cadena), `DiagnosticoAmbitoSalidaTests`, 9 pruebas:
- **Ejecución grabada** por el flujo real `_prepare_sql_steps → resolve → merge`:
  - la corrección nombra `step_2`, `support.agents` y `agent_name`, el ámbito ejecutado `step_1` y las dos
    alternativas;
  - no contiene la instrucción genérica de citas, y sí la regla de citas literales;
  - sigue bloqueada, con 2 llamadas;
  - la primera petición es igual a la grabada.
- **Corrección válida:** un ámbito con el agente como salida pasa por la revisión existente.
- **Pérdida de criterio:** la decide la revisión existente, que ve exactamente la pérdida.
- **Poblaciones independientes:** diagnóstico y después `SINGLE_POPULATION_ERROR`; bloqueada y sin fusión.
- **Dos ámbitos ejecutados (V1 grabada):** la instrucción genérica no cambia.
- **Sin diagnóstico:** un ámbito no ejecutado sin salidas y `clarify`.
- **Otro defecto en el mismo intento:** se conserva la orientación sobre citas.
- **El texto de `OUTPUT_SCOPE_MERGE_ERROR`** es el que lanza `merge`.

**Resultados:**
- **Regresión completa** (cadena por la hoja nueva): **1286 pruebas, 1249 OK, 37 archivadas y 0 fallos**, las 1277
  anteriores más 9.
- **Mutantes, uno a uno** (restaurado y comprobado con `cmp`):

| Mutante | Resultado |
|---|---|
| M1, sin diagnóstico | matado (3) |
| M2, instrucción genérica también aquí | matado (2) |
| M3, diagnóstico también en ámbitos ejecutados | matado (6, incluidas 3 de `ReglasPoblacionUnicaPasoTests`) |
