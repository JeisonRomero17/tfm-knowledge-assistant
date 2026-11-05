# Opciones 1 y 3 tras la repetición de E3b (sin llamadas)

Fecha: 2026-11-01. Cambios en prototype_r18, sin integrar. Diff: `CAMBIOS.diff`. Bases en `base/`: el código tal
como estaba en la congelación de la repetición (`repeticion_e3b/congelado`). Se reconstruyeron aplicando el diff
anterior a las bases de `congelado_2` y coinciden por sha256 con esa congelación. Desde la repetición solo
cambian `text_to_sql_service.py` y `synthesis_service.py`; `sql_service.py` no cambia.

Diagnóstico de partida: `repeticion_e3b/ejecucion/DIAGNOSTICO.md`.

## Opción 1: la corrección de síntesis nombra las columnas reales (`synthesis_service.py`)

`_sql_field_corrections` es nueva. Para cada referencia a una evidencia SQL rechazada por **fila o columna
inexistente**, la corrección recibe `sql_reference_fields` con:
- la declaración (`value_claims[i]`, o el operando de una derivación);
- `evidence_id`, `rejected_field` y `rejected_row`;
- `available_columns`: las columnas reales de esa evidencia;
- `row_count`.

También recibe `sql_field_format`, el formato esperado: `field` exacto de `available_columns`, `row` desde 0 y
menor que `row_count`, y que el backend no sustituye ni deduce la columna.

**La validación no cambia:**
- `rows` no se sustituye y la columna no se infiere;
- una fila fuera de rango sigue rechazada aunque la columna exista;
- se mantiene una sola corrección.

Solo se envían nombres de columnas, nunca valores. El registro `[SYNTHESIS CORRECTION]` no cambia. Sin errores
de columna, la corrección es la misma que antes (sin claves nuevas).

## Opción 3: una cita amplia no acredita un filtro (`grouping_dimensions`)

- **Tramos que no discriminan.** Un tramo de un criterio de pertenencia (distinto de la población) se descarta
  si:
  - cubre toda la pregunta;
  - es igual a la cita de la población o la contiene;
  - es ambiguo o no es literal.

  Si la población no tiene un tramo único, no se puede comprobar y no se acredita ningún filtro.
- **La población ya no cubre caracteres:** su cita puede incluir también la dimensión, y nada genérico distingue
  «casos de» de «por estado» dentro de ella.
- **Un campo es solo filtro** cuando su cita es un tramo único, no es la pregunta entera, y cada carácter
  alfanumérico está dentro de tramos de filtro discriminantes. Si no, es dimensión y va a SQL completo.

**Consecuencia, justificada:** «casos de prioridad HIGH» ya no se acredita como filtro, porque «casos de» solo lo
cubre la población.
- En E3b de la 2.ª E3, las dimensiones pasan a ser `priority` y `status`. La vía no cambia: SQL completo.
- Un conteo filtrado que lista ese campo pasa a SQL completo, lo conservador.
- **Siguen en la vía estructurada:** el conteo filtrado con `fields=[]` (la forma que pide el prompt del plan) y
  con un campo cuya cita está dentro del filtro («prioridad HIGH», «HIGH»), con o sin población en el contrato.
- El conteo simple tampoco cambia.

Las pruebas que fijaban lo anterior se ajustaron con esta justificación, escrita en cada una:
- `test_e3b_dimension_is_status_and_priority_is_only_a_filter`;
- `test_recorded_e3b_request_now_selects_full_sql`;
- `test_filtered_count_stays_structured_and_compiles`;
- `test_doubtful_filter_counts_as_dimension`;
- `test_generation_records_its_mode`: su caso estructurado usa ahora `fields=[]`.

## Pruebas (`verificar_reglas_automaticas.py`)

**`ReglasCorreccionColumnasSinteticasTests` (6).** Reproducen la síntesis de la repetición con su evidencia
grabada.
- **Las dos respuestas grabadas siguen rechazadas** (`SynthesisEvidenceError`):
  - la 1.ª petición reconstruida es idéntica a la grabada;
  - la corrección incluye, para `value_claims[1..3]`, `rejected_field=rows`, filas 0-2,
    `available_columns=["status","total_casos"]` y `row_count=3`;
  - el resto de la corrección es idéntico al grabado;
  - el log no incluye columnas.
- **Aceptación:** referencias correctas (`total_casos`) se aceptan sin corrección, y también tras una corrección
  (`outcome: corrected`).
- **Validación estricta:** una fila fuera de rango sigue rechazada. Los operandos de una derivación también
  reciben la ayuda. Una referencia válida no genera ayuda.
- Sin errores de columna, la corrección no lleva claves nuevas.
- **E3a:** su petición de síntesis grabada es idéntica (`input`, porque el arnés no registró `instructions`) y se
  acepta en una llamada.

**`ReglasCitasAmpliasTests` (3).**
- **Los planes de ambas ejecuciones de E3b, sin `group_by`,** se detectan como agrupación (`status`) y van a SQL
  completo. En la repetición, ambas citas de los criterios son la pregunta entera.
- **Casos que van a SQL completo:**
  - filtro igual a toda la pregunta;
  - filtro igual a la población;
  - filtro que contiene a la población;
  - población sin tramo único;
  - campo de toda la pregunta, aunque dos filtros precisos lo cubran.
- **Control:** un filtro preciso sigue acreditando el filtro (vía estructurada), con y sin población.

**Se mantienen:** `ReglasCapacidadEstructuradaTests` (9, incluida la generación de E3a idéntica byte a byte) y
`ReglasReparacionCapacidadTests` (5, incluida la reparación de E3a idéntica byte a byte).

## Mutantes (`herramientas/mutantes18.py`)

Los dos mutantes que apuntaban al código sustituido se reapuntan al nuevo: `poblacion_cubre_caracteres` (antes
`poblacion_como_filtro`) y `cobertura_parcial_aceptada`.

Nuevos:
- opción 3: tramo de toda la pregunta aceptado, filtro compartido con la población aceptado, población sin tramo
  aceptada, campo de toda la pregunta aceptado;
- opción 1: corrección sin columnas, columnas sin filtrar por el error, operandos sin revisar.

Resultado (`mutantes_resultado.txt`): **19/19 detectados por su prueba**.
- **2026-11-01:** la ejecución conjunta se detuvo por falta de memoria del sistema y no se relanzó. De los 15
  mutantes que terminaron, 14 quedaron detectados (en registros anteriores figuraba por error «15 de 16») y
  sobrevivió uno, `tramo_de_toda_la_pregunta_aceptado`. Era un hueco de la prueba: el caso «filtro = toda la
  pregunta» también contenía la población. Se añadió el subcaso sin población.
- **2026-11-03:** se completaron los 5 pendientes, **uno por uno**, sin repetir los completados: los 3 de la
  opción 1 (que no se habían iniciado), `reparacion_estructurada_ejecutada` (interrumpido) y el superviviente.
  Todos quedan detectados.

## E3a

No se repite y no cambia su recorrido; comprobado offline con sus respuestas grabadas:
- su plan ya declaraba `group_by`;
- sus peticiones de generación, reparación y síntesis son idénticas a las validadas;
- su síntesis no tuvo corrección, así que la opción 1 no le afecta.

## Regresión

- Completa: **1256 pruebas, 1219 aprobadas, 37 archivadas, 0 fallidas** (antes 1247).
- `prueba_e3_offline.py` 9/9; `prueba_repeticion_offline.py` 4/4.
