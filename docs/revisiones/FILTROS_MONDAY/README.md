# Preparación de filtros Monday (E3, E4 y R5)

Estado: corregido y probado localmente, con servicios simulados. Ronda real
del 2026-10-28 en `ronda_real_2026-10-28/`:

- E4 validado (plan de un solo paso);
- flujo de confirmación validado con el nombre de columna exacto (la grafía
  distinta de E3 no se ejercitó);
- filtro literal aplicado correctamente, pero la petición terminó en un
  defecto de síntesis (D19);
- R5 no ejercitado: no hay ningún tablero real con columnas ambiguas.

## Causa (reproducida antes de editar)

La reproducción está en `reproduccion_antes.txt`: 14 fallos y 3 errores de 19
pruebas contra el código previo.

- **E3.** El resolutor normalizaba los nombres de columna (`normalize_label`),
  pero `build_monday_pending_payload` comparaba el nombre exacto.
  - Un filtro `estado` con un término no literal pedía aclaración.
  - Después el payload no encontraba la columna `Estado` y lanzaba
    `ValueError`, que `ask()` no captura → HTTP 500.
- **E4.** Para columnas que no son de opciones (persona, fecha, texto) o que
  no existen:
  - `resolve_literal_label` devolvía `None`;
  - el resolutor terminaba en `clarification_required` con
    `available_columns=[]`;
  - el payload lanzaba "No se identificó una columna de opciones válida" → 500.
- **R5.** Con columnas que coinciden tras normalizar:
  - `_matches_requested_column` comparaba solo la primera coincidencia;
  - la aclaración ofrecía varias columnas;
  - el payload fallaba → 500.

## Corrección

- **Una sola resolución de columna:** `resolve_requested_column`, en
  `monday_concept_resolver.py`. La usan el literal, las reglas empresariales,
  la aclaración y el payload, con la misma normalización.
  - Exige una coincidencia única y nunca elige la primera.
  - Clasifica en `option_column`, `unsupported_column_type`,
    `column_not_found` o `ambiguous_column`.
- **Clasificación del filtro** (`resolve_hybrid_concept`, paso 0, antes de
  cualquier interpretación):
  - **soportado:** columna única de opciones (estado o desplegable); sigue el
    flujo existente (literal, regla o aclaración);
  - **ambiguo:** `ambiguous_column`, con las columnas candidatas;
  - **capacidad no implementada:** `unsupported_filter`, con el motivo
    `column_type_not_supported` (incluye el tipo) o `column_not_found`.
- **Agregación del paso** (`resolve_monday_plan_filters`):
  - Precedencia: `invalid_configuration`, después `unsupported_filter`,
    después `ambiguous_column`, después `clarification_required`. Una
    aclaración de etiquetas no permitiría ejecutar un paso con otro filtro no
    ejecutable.
  - Los filtros resueltos se conservan en `resolved_filters`, pero el paso no
    se ejecuta parcialmente, porque ampliaría la selección.
- **Fallo controlado en lugar de 500:**
  - `_execute_monday` lanza `MondayFilterNotExecutable` con un mensaje
    público que nombra la columna y el motivo, construido desde la metadata.
  - `_classify_step_error` lo expone como `unsupported_filter`,
    `ambiguous_column` o `invalid_configuration`, con `service=monday` y
    `retryable=false`.
  - En una respuesta parcial, "Información pendiente" muestra ese motivo
    concreto en lugar del texto genérico.
- **Preparación de la confirmación:**
  - `build_monday_pending_payload` usa la misma resolución y lanza
    `MondayFilterPreparationError` (subclase de `ValueError`).
  - `ask()` lo convierte en un paso fallido controlado.
- **Fallos externos sin ocultar:**
  - Solo se capturan los errores tipados del filtro.
  - `MondayExternalError` durante la ejecución sigue clasificándose como
    `external_service_error`.
  - Un fallo externo al preparar el contexto sigue propagándose (hallazgo E1,
    fuera de alcance).
- **Sin cambios en otras partes:** el prompt del planner, otro revisor LLM,
  el flujo de confirmación y la ejecución de filtros resueltos se mantienen.
  No hay nombres de proyectos, columnas ni ejemplos de negocio en el código.

## Archivos

- `backend/app/services/monday_concept_resolver.py`
- `backend/app/services/monday_hybrid_resolver.py`
- `backend/app/services/monday_plan_filter_service.py`
- `backend/app/services/monday_pending_payload_service.py`
- `backend/app/services/orchestrator_service.py`: `_execute_monday`,
  `_classify_step_error`, la preparación en `ask()` y el motivo en
  "Información pendiente".
- `verificar_filtros_monday.py`: nueva hoja de la cadena.

Diff aislado: `FILTROS_MONDAY.diff`.

## Pruebas (20, servicios simulados)

**Unitarias:**

- normalización consistente entre resolutor y payload;
- literal con grafía distinta;
- columnas duplicadas tras normalizar, también con una regla empresarial que
  apunta a la segunda;
- clasificación de la nueva función;
- columnas de persona, fecha e inexistentes;
- conservación de los filtros resueltos;
- precedencia;
- filtros soportados;
- error tipado del payload;
- ausencia de casos de negocio en el código.

**Integradas plan → orquestador → `/api/query` (TestClient de FastAPI):**

- E3: llega a `confirmation_required`;
- el flujo de confirmación con nombre exacto se conserva, incluido el filtro
  resuelto;
- E4: 200 con `unsupported_filter`, sin ejecutar ni crear confirmación;
- R5: 200 con `ambiguous_column`;
- un paso válido se ejecuta aunque otro no sea soportado
  (`partial_tool_failure` con el motivo concreto);
- un error de preparación del payload es un fallo controlado;
- los filtros resueltos se ejecutan con su `column_id` y sus `label_ids`;
- los fallos externos no se ocultan.

**Ajuste de fixture justificado.** En el recorrido mixto, la operación de
síntesis cita la consulta del paso ejecutado ("tareas hechas"). Con pasos
fallidos, la síntesis recibe un JSON con las consultas disponibles en lugar de
la pregunta (contrato previo del orquestador, D18). No se rebajó ninguna
aserción.

**Resultados:**

- antes de la corrección: 14 fallos y 3 errores (`reproduccion_antes.txt`);
- después: 20 de 20 (`resultado_despues.txt`);
- regresión completa: 759 de 759.

## Límites

- **Sin capacidad nueva:** los filtros sobre columnas de persona, fecha o
  texto siguen sin poder ejecutarse; ahora se informan de forma controlada.
- **Sin aclaración para columnas ambiguas:** una columna ambigua no ofrece
  aclaración interactiva; se informa con las columnas candidatas.
- **El planner puede seguir proponiendo esos filtros:** no se cambió su
  prompt, por restricción de esta etapa.
- **Un error de preparación del payload** (defensivo, no alcanzable con la
  metadata coherente) usa el tipo existente `analysis_preparation_failed`,
  cuyo texto genérico habla de población y criterios.
- **E1 sigue abierto:** un fallo externo al obtener el contexto semántico
  termina en 500.
- **Validación real parcial:** ver `ronda_real_2026-10-28/README.md`.

## Comprobación real propuesta (pendiente de autorización)

Cada pregunta una vez, en una conversación nueva, sin repetir si falla.

1. **E4:** una pregunta que filtre tareas por responsable o por fecha límite
   en un proyecto con tablero.
   - Esperado: 200, sin 500.
   - Si el planner emite el filtro: `status=failed` o `partial_tool_failure`
     con `unsupported_filter` y el nombre de la columna.
   - Si el planner no emite el filtro, la comprobación no aplica; se registra
     sin forzarla.
2. **E3:** una pregunta con un término de estado que no sea una etiqueta
   literal (por ejemplo, un concepto sin regla registrada).
   - Esperado: `confirmation_required`, con la columna resuelta por su
     identificador.
   - El planner decide la grafía del nombre de columna, así que la variante en
     minúsculas no puede forzarse; la prueba local la cubre.
3. **Regresión:** una pregunta con un filtro de estado literal se ejecuta con
   `search_by_column_filters` y responde.
4. **R5:** requiere un tablero real con columnas que coinciden tras
   normalizar. Si no existe, queda validado solo localmente.
