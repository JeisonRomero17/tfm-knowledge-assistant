# E7: `proposed_concept` sin consumidores

Estado: **corregido y probado localmente**. Solo se eliminó código muerto
demostrado.

## Consumidores (comprobación antes de editar)

- **Llamadas a `resolve_hybrid_concept`** (análisis AST del backend y de las
  pruebas `verificar_*`):
  - el único llamador de producción es `resolve_monday_plan_filters`, con
    `context`, `requested_term` y `column_name`;
  - las pruebas pasan como mucho tres argumentos posicionales;
  - nadie pasa `proposed_concept`.
- **Modelo del Planner:** `MondayFilter` solo tiene `column_name` y
  `requested_term`, así que el LLM no puede proponer un concepto.
- **Referencias:** ningún archivo de producción menciona `proposed_concept`
  ni `llm_proposal` fuera del propio resolutor. Tampoco el frontend.
- **Consecuencias:**
  - la rama "4. propuesta del LLM" era inalcanzable, y era el único productor
    de `status=confirmation_required` a nivel de filtro;
  - `_get_labels` solo se usaba en esa rama;
  - la agregación `elif "confirmation_required"` de
    `resolve_monday_plan_filters` era también inalcanzable. Si se hubiera
    alcanzado, el orquestador no la trataba y habría terminado en un error
    genérico.

`reproduccion_antes.txt`: con el código previo pasan las pruebas de
consumidores y de flujo; solo fallan las que exigen la retirada.

## Eliminado

`backend/app/services/monday_hybrid_resolver.py`:

- el parámetro `proposed_concept`;
- la rama de propuestas del LLM;
- `_get_labels`;
- en la docstring, el punto "Propuestas semánticas del LLM".

`backend/app/services/monday_plan_filter_service.py`: la agregación
`confirmation_required`, inalcanzable.

## Conservado

El flujo real de confirmación no depende de lo eliminado:

1. `clarification_required` del resolutor;
2. `build_monday_pending_payload`;
3. `create_pending_query`;
4. respuesta `confirmation_required` de `/api/query`;
5. `/confirm` y `/execute`.

Tampoco se modificó `monday_confirmation_service.py`, que pertenece a ese
flujo.

## Pruebas (`verificar_concepto_propuesto.py`, nueva hoja; 7)

- **Sin consumidores:**
  - ninguna referencia en producción;
  - todas las llamadas usan como mucho término y columna (AST);
  - el modelo del Planner no tiene el campo.
- **Retirada:**
  - firma del resolutor;
  - `_get_labels` eliminado;
  - ningún `confirmation_required` en el resolutor ni en la agregación.
- **Flujo conservado:**
  - un término no literal sigue llegando a `confirmation_required` por
    `/api/query`, con la consulta pendiente creada y la columna resuelta;
  - los resultados del resolutor no cambian: literal, aclaración, regla
    empresarial, filtro no soportado y columna ambigua.

**Resultados:**

- antes: 4 fallos, solo los de la retirada (`reproduccion_antes.txt`);
- después: 7 de 7 (`resultado_despues.txt`);
- regresión completa: 848 de 848 (`regresion.txt`).

Diff aislado: `CONCEPTO_PROPUESTO.diff` (232 líneas).

## Límites

Si en el futuro se quiere que el LLM proponga conceptos registrados, habrá
que implementarlo de punta a punta:

- campo en el plan;
- estado tratado por el orquestador;
- payload de confirmación;
- pruebas.
