# Ronda real de filtros Monday (E3, E4, R5 y regresión)

- **Fecha:** 2026-10-28.
- **Backend:** puerto local 8001, con el código de `FILTROS_MONDAY.diff`. El
  código no cambió durante la ronda.
- **Ejecución:** una petición por caso, cada una en una conversación nueva,
  sin reintentos ni correcciones. Tableros y tareas no se modificaron.
- **Escrituras:** las únicas fueron las del flujo normal: el historial de cada
  turno y la consulta pendiente del caso 2 (`assistant_config`). La pendiente
  no se confirmó ni se ejecutó.

## Preparación (solo lectura)

- `metadata_monday.json` (generado por `probe_monday_metadata.py`): columnas,
  tipos, etiquetas y recuentos agregados por etiqueta de los tableros
  atlas, boreal y cobalto. No contiene tareas.
- **Tipos de columna disponibles:**
  - de opciones: `Estado` (status), `Prioridad` (status) y, solo en atlas,
    `Canal de atención` (dropdown);
  - no soportados: `Vencimiento` (date), `Cronograma` (timeline),
    `Depende de` (dependency) y `Descripción` (long_text);
  - no hay columnas de persona.
- **Reglas empresariales:** atlas y boreal no tienen configuración; cobalto
  la tiene, pero sin conceptos.
- **Columnas ambiguas:** `r5_tableros.json` (generado por
  `probe_r5_boards.py`) revisa los 7 tableros de la cuenta. Ninguno tiene
  columnas que coincidan tras normalizar.

## Resultados

| Caso | Pregunta | HTTP | Tiempo | Plan | Resultado | Clasificación |
|---|---|---|---|---|---|---|
| 1. Tipo no soportado | En el proyecto Atlas, ¿qué tareas tienen Vencimiento en noviembre de 2026? | 200 | 13,54 s | `monday_search` atlas, `query=null`, filtro `Vencimiento` / "noviembre de 2026" | `status=failed`; detalle `unsupported_filter`, `service=monday`: "El filtro sobre la columna 'Vencimiento' (tipo date) no está soportado…". El paso no consultó Monday (0,00 s); sin resultados ni respuesta. | **Ejercitado y aprobado** |
| 2. Requiere confirmación | ¿Qué tareas del proyecto Atlas no están terminadas? | 200 | 8,08 s | `monday_search` atlas, filtro `Estado` / "no están terminadas" | `status=confirmation_required`. El payload (`caso2_pending.json`, leído por GET) tiene la columna `color_mm7rsq9j` (`Estado`, status) y 4 opciones, ninguna sugerida. | **Ejercitado y aprobado** (flujo de confirmación) |
| 3. Etiqueta literal | ¿Qué tareas del proyecto Boreal tienen prioridad Alta? | 200 | 16,85 s | `monday_search` boreal, filtro `Prioridad` / "Alta" | El filtro se ejecutó con `search_by_column_filters`: 5 tareas recuperadas, 3 coincidencias, igual que el recuento de `Alta` en la metadata. La síntesis se rechazó tras su corrección: `status=failed`, `synthesis_validation_error`. | **Filtro aprobado; petición no satisfecha** (defecto D19, ajeno a los filtros) |
| R5 | — | — | — | — | No existe ningún tablero con columnas ambiguas. | **No ejercitado**: solo pruebas locales |

### Matices

- **Caso 1:** el filtro no se ignoró. El plan tenía `query=null` y solo ese
  filtro, y el paso falló antes de consultar items.
  - El plan solo tenía un paso, así que no se observó en real que los pasos
    restantes se ejecuten ni el motivo concreto en "Información pendiente"
    (D17). Eso sigue cubierto solo localmente.
- **Caso 2:** el planner usó el nombre exacto `Estado`. El defecto E3 en
  sentido estricto (grafía distinta entre el plan y la metadata) **no se
  ejercitó en real**.
  - Se valida que el flujo de confirmación sigue funcionando con la resolución
    única de columnas.
- **Caso 3:** la correspondencia se comprueba por recuento (3 = 3) con la
  metadata leída antes de la ronda.
  - La respuesta no contiene las tareas, porque la síntesis se rechazó; no se
    pudo contrastar la identidad de cada una.
  - Los recuentos de la consulta previa usan un análisis de valores
    equivalente al del servicio, así que no son una comprobación
    independiente.

## Defecto nuevo: D19 (síntesis de un listado de Monday)

Registro `[SYNTHESIS CORRECTION]` del caso 3:

- **Intento 1:**
  - `operation_unknown_evidence`: la operación citó `step_1` como evidencia
    en lugar de `step_1_monday_N`;
  - `reference_invalid`: un `value_claim` hacía referencia a
    `step_1.result_summary.total_count`.
- **Intento 2:** `claim_not_single_value` en los tres `value_claims` (cada
  texto contenía cero o varios valores).

Sin el diagnóstico local activo no se registran los textos, así que la causa
exacta del segundo intento no se puede confirmar.

No se corrigió ni se repitió, según las condiciones de la ronda. Queda
**pendiente** en `CIERRE_BACKEND.md`.

## Archivos

- `casoN.json`: respuesta de la API.
- `casoN.meta.json`: pregunta, código HTTP y tiempo total.
- `casoN.log`: log del backend de esa petición, sin las líneas de acceso de
  uvicorn.
- `casoN.plan.json`: plan generado.
- `caso2_pending.json`: resolución del filtro pendiente de confirmación.
- `metadata_monday.json` y `r5_tableros.json`: consultas previas de solo
  lectura.
- `probe_monday_metadata.py`, `probe_r5_boards.py` y `run_case_t.ps1`:
  herramientas usadas.

Se buscaron credenciales en los archivos y no se encontró ninguna. La única
coincidencia fue el aviso público de Hugging Face sobre `HF_TOKEN`, sin ningún
valor.
