# Validación real de D19

- **Fecha:** 2026-10-28.
- **Backend:** puerto local 8001, con el código de `LISTADO_MONDAY.diff`. El
  código no cambió durante la ronda.
- **Diagnóstico de cuerpos:** el proceso se arrancó sin
  `SYNTHESIS_DEBUG_DIR`. No hay líneas `[SYNTHESIS DEBUG]` en el log.
- **Ejecución:** una sola petición, en una conversación nueva, sin
  reintentos.
- **Datos:** no se modificaron datos de negocio ni hubo peticiones
  pendientes. La única escritura fue la del historial del turno (flujo
  normal).

## Referencia previa (solo lectura)

`referencia_tablero.json` (generado por `reference_d19.py`): lectura del
tablero del proyecto antes de la petición.

- Considera las tareas cuya columna `Prioridad` muestra el texto visible
  `Alta`; no usa índices ni `label_ids`.
- Resultado: 3 de las 5 tareas: `13197483532`, `13197484812` y `13197485158`.

## Resultado

Pregunta: "¿Qué tareas del proyecto Boreal tienen prioridad Alta?"
Respuesta: HTTP 200 en 14,6 s.

| Comprobación | Resultado |
|---|---|
| Filtro aplicado | Plan: `monday_search` boreal, `query=null`, filtro `Prioridad` / "Alta". Log: 5 tareas recuperadas, 3 coincidencias. `[RESULT SIZE]`: 3 de 3, `truncated=false`. |
| `success` con las tareas, sin contingencia | `status=success`, `error=null`, `evidence_sufficient=true`. El cuerpo enumera las tres tareas, seguido del bloque de criterios del backend. No hay `partial_synthesis`. |
| Fuentes = referencia | Las 3 fuentes Monday tienen `item_id` `13197483532`, `13197484812` y `13197485158`: el mismo conjunto que la referencia. |
| Conteo | **No aplica:** el cuerpo no afirma ninguna cifra (el extractor del backend detecta 0 valores) y no hubo `value_claims` que validar. |
| Correcciones de síntesis | **Ninguna:** no hay `[SYNTHESIS CORRECTION]`. Una sola llamada de síntesis (1,42 s), que citó las tres evidencias reales en `operations` y no usó `step_id`. |

## Observaciones

- **Operación de listado declarada como `requires_full_tool_result=false`:**
  según el contrato, enumerar todos los elementos exige el resultado completo.
  - No tuvo efecto, porque el resultado estaba completo.
  - Con un resultado truncado, el backend no habría reducido la suficiencia
    por esa operación.
  - Es un juicio del modelo que el backend no verifica. Queda registrado, sin
    cambios.
- **Una sola ejecución:** demuestra que el contrato corregido **puede**
  producir un listado válido sin corrección, pero no que lo haga siempre.

## Archivos

- `respuesta.json`: respuesta de la API.
- `tiempos.json`: pregunta, código HTTP y tiempo.
- `backend.log`: log de la petición, sin las líneas de acceso de uvicorn.
- `plan.json`: plan generado.
- `referencia_tablero.json`: lectura previa del tablero.
- `reference_d19.py` y `run_case_t.ps1`: herramientas usadas.

Se buscaron credenciales en los archivos y no se encontró ninguna.
