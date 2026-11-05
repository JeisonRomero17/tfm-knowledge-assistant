# E5/R1 — Conteos y truncamiento de resultados

Estado: implementación local terminada y probada con servicios simulados.
Validación real parcial (ver `COMPROBACIONES.md`):

- **Validado en real:**
  - **B, listado con `LIMIT 3`:** `[RESULT SIZE]` 3/3/false y respuesta sin
    total de la población.
  - **Conteo agregado sin filtro (seguimiento de B):** `COUNT(*)=30`, con
    `[RESULT SIZE]` 1/1/false (filas del resultado) y sin heredar el límite.
  - **D, resultado vacío:** `[RESULT SIZE]` 0/0/false, `empty_result=true` y
    `evidence_sufficient=true`.
  - **E, truncamiento del backend (en `public.movement_attempts`):** las 100
    filas, `[RESULT SIZE]` 100/null/true y el bloque determinista "Resultados
    limitados o no confirmados" con el texto esperado.
- **Defectos de redacción del modelo en la primera ejecución de E:**
  - confundió truncado con indeterminado;
  - presentó las filas recuperadas como elementos listados.

  Se corrigieron las reglas generales de síntesis, con pruebas simuladas en
  `verificar_sintesis_truncado.py`. **Validado en real** al repetir E: la
  respuesta afirma que hay más registros, que el total es desconocido y
  atribuye 100 a lo recuperado. El conteo de seguimiento (`COUNT(*)=101`)
  respondió 101 desde su propia evidencia.
- **Abierto:** `evidence_sufficient` dio `false` y luego `true` para el mismo
  listado truncado. Análisis y propuesta en
  `docs/revisiones/EVIDENCE_SUFFICIENT/`, sin cambios de código.
- **Pendiente en real:**
  - **C:** conteo agregado con estado rechazado.
  - **A, truncamiento de Monday:** no se ha confirmado ningún tablero con más
    de 5 coincidencias.
  - Las constantes semánticas del compilador estructurado
    (`docs/revisiones/VALORES_SEMANTICOS/`).

Las garantías del modelo enumeradas abajo siguen sin estar garantizadas por
código. La ejecución real de E mostró que pueden fallar.

## Problema corregido

- **E5:** `MondayService.search` recortaba las búsquedas textuales a `top_k`
  sin devolver el total de coincidencias. La síntesis recibía
  `total_matching_items = len(items)`, de modo que un resultado con más
  coincidencias que `top_k` se describía con el número de elementos devueltos.
- **R1:** el ejecutor SQL marcaba `truncated`, pero `row_count` significa filas
  devueltas y no existía un campo que indicara un total desconocido. El prompt
  de síntesis no explicaba cómo interpretar ningún dato de tamaño.

## Contrato de tamaño

| Productor | Campos declarados |
|---|---|
| `MondayService.search` | `count` (total de coincidencias del tablero completo), `returned_count`, `truncated` |
| `MondayService.search_by_column_filters` | `count = returned_count`, `truncated=False` |
| `execute_confirmed_monday_query` | transmite `count`, `returned_count`, `truncated` |
| `execute_read_only_sql` | `row_count` y `returned_row_count` (filas devueltas), `total_row_count` (`None` si truncó), `truncated` |
| `SQLService.ask` | transmite los campos del ejecutor; nunca añade un `COUNT` |

- Los límites `top_k` y `max_rows` deben ser enteros mayores o iguales a 1
  (booleanos excluidos). Un límite inválido se rechaza antes de consultar
  Monday o la base de datos.
- `execution_scope_service.result_size(tool, data)` es el único punto de
  interpretación. Devuelve `measures` (`population_matches` en Monday,
  `result_rows` en SQL), `unit`, `returned_count`, `total_count`,
  `total_known`, `truncated` y `metadata_consistent`.
  - La completitud solo procede de lo que declara el productor. `truncated`
    debe ser exactamente `True`, `False` o `None`, comprobado por identidad.
  - Un resultado vacío sin metadatos no se considera completo.
  - Los metadatos contradictorios dejan `total_count` y `truncated` en `None`
    y `metadata_consistent` en `False`.
- La síntesis recibe `result_summary` en la evidencia de Monday y SQL. El
  bloque "TAMAÑO DE LOS RESULTADOS" de `SYNTHESIS_SYSTEM_PROMPT` explica cómo
  leerlo.
- `append_scope` añade de forma determinista el bloque
  **"Resultados limitados o no confirmados"** para resultados parciales,
  indeterminados o incoherentes. Describe lo que recuperó la herramienta, no
  lo que enumera la respuesta.
- Diagnóstico: `SynthesisService._log_result_size` imprime una línea
  `[RESULT SIZE]` por cada resultado de Monday o SQL que tenga resumen. La
  línea contiene `step_id`, `tool`, `domain` y el mismo `result_summary`
  enviado a la síntesis. No registra filas, elementos, documentos ni
  credenciales. Los resultados `not_answerable`, los pasos fallidos y RAG no
  generan entrada.

## Garantías

**Del productor** (deterministas y probadas):

- El total de Monday sale de recorrer el tablero completo.
- El total de SQL no se deduce cuando hay truncamiento.
- Los límites inválidos se rechazan antes de ejecutar.
- Los metadatos inválidos o contradictorios no se acreditan.
- El aviso del backend no depende de lo que redacte el modelo.

**Del modelo** (no verificado, el LLM está simulado en las pruebas):

- Que no presente las filas de un SQL con `LIMIT` o agregación como el total
  de registros. En ese caso no hay aviso del backend.
- Que redacte como parcial un listado truncado o indeterminado, y que los
  distinga entre sí:
  - **truncado:** existen más elementos y el total puede desconocerse;
  - **indeterminado:** no puede confirmarse si existen más.

  En la ejecución real de E, el modelo los confundió.
- Que no afirme mostrar más elementos de los que enumera, y que atribuya
  `returned_count` a lo recuperado por la herramienta. En la ejecución real de
  E, escribió "se listaron 100" cuando solo resumió un rango.

Las reglas de síntesis que cubren estas dos distinciones se añadieron después
de esa ejecución. No forman parte de `E5_R1.diff` y se prueban con servicios
simulados en `verificar_sintesis_truncado.py`.

**Supuesto por lectura de código:** la paginación por cursor de Monday recorre
el tablero completo.

## Archivos

- `E5_R1.diff`: diff completo, aislado de los cambios previos no confirmados
  del repositorio. En `synthesis_service.py`, `sql_service.py` y
  `verificar_resultado_sql_vacio.py` se compara contra una base reconstruida
  sin esos cambios. Se puede comprobar sin aplicarlo, desde `prototype/`:
  `git apply --check -R --ignore-whitespace docs/revisiones/E5_R1/E5_R1.diff`
- `COMPROBACIONES.md`: comprobaciones manuales con datos reales.
- `herramientas/run_offline.py`: ejecuta un script de pruebas sin cargar
  `.env` y bloqueando las conexiones de red no locales.
- `herramientas/run_all_verificar.py`: reúne una sola vez cada `TestCase` de
  los archivos `verificar_*.py`.

## Pruebas

Las pruebas usan servicios simulados: cursor de PostgreSQL, lectura del
tablero Monday y respuestas del LLM. No se ejecutó ninguna prueba contra
servicios reales.

Desde `prototype/`:

```powershell
..\.venv\Scripts\python.exe -I docs\revisiones\E5_R1\herramientas\run_offline.py . verificar_tamano_resultados.py
..\.venv\Scripts\python.exe -I docs\revisiones\E5_R1\herramientas\run_offline.py . docs\revisiones\E5_R1\herramientas\run_all_verificar.py
```

Resultado de E5/R1: 581 pruebas correctas en ambas ejecuciones. La línea base
antes de E5/R1 era de 559.

Con los ajustes posteriores (`SALIDA_PETICION`, `VALORES_SEMANTICOS` y las
reglas de truncado en la síntesis), la cadena completa desde
`verificar_sintesis_truncado.py` y todas las clases dan 617 pruebas correctas.
