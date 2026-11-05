# Opción 1 tras E3b: capacidades del modo estructurado contrastadas con el plan (sin llamadas)

Fecha: 2026-11-01. Cambio en prototype_r18, sin integrar. Diff: `CAMBIOS.diff`. Bases en `base/`: la de
`text_to_sql_service.py` se reconstruyó quitando el cambio y coincide por sha256 con `congelado_2`, igual que la
de `sql_service.py`. El resto del código de producción no cambió respecto a `congelado_2`.

## Problema (E3b, 2.ª E3)

- El plan de salida de gpt-5.4-mini tenía:
  - un conteo (`operation=count`, `count_target=rows`);
  - dos campos `derivation=none`: `support.cases.priority` («casos de prioridad HIGH») y `support.cases.status`
    («por estado»);
  - `unsupported_features=[]`.
- La elección de vía solo miraba lo que el modelo declaraba, así que eligió el modo estructurado.
- Ese modo no puede representar la pregunta: un conteo estructurado solo proyecta `COUNT(*)`, sin columnas ni
  agrupación (`structured_sql_service`: «El conteo estructurado no admite columnas ni ordenación»).
- Sol respondió `answerable=false`, correctamente.

## Cambio (producción: `text_to_sql_service.py`; la reparación también toca `sql_service.py`, ver más abajo)

`grouping_dimensions(output_plan, scope, question)` es una función nueva y determinista.
`initial_generation_format` elige SQL completo cuando esa función devuelve algún campo, aunque el modelo no haya
declarado `group_by`. Además registra `[SQL STRUCTURED CAPABILITY] agrupación requerida por columnas: [...]`
(solo columnas, nunca texto de la pregunta).

1. **Hay agregación** si se cumple alguna de estas condiciones:
   - `operation=count`;
   - `count_target` distinto de `none`;
   - algún campo es `aggregate`.

   Sin agregación no hay dimensiones: un listado de columnas sigue siendo estructurado.
2. **Es dimensión** todo campo resuelto con columnas físicas que no sea:
   - **métrica o alias de métrica:** `derivation=aggregate`, aunque declare una columna;
   - **constante o etiqueta sin columnas:** sin columnas físicas que agrupar;
   - **campo usado solo como filtro:** su cita es un tramo único de la pregunta, se solapa con el tramo único de
     un criterio de pertenencia distinto de la población, y cada carácter alfanumérico de la cita cae dentro de
     tramos de criterios del contrato (población incluida). Es decir, la cita no añade nada a la selección.
3. **Ante la duda, dimensión:** se elige SQL completo, que conserva todas sus revisiones. Cuentan como duda:
   - una cita no literal, repetida o ambigua;
   - una cita que solo coincide con la población;
   - una cita que añade texto a los criterios;
   - un criterio de salida;
   - una pregunta ausente.

No usa palabras de la pregunta, listas de términos ni reglas de Cobalto: solo posiciones de citas literales
(`literal_quote_service.find_literal`, `USER_TEXT`) y tipos de carácter.

En E3b, «casos de prioridad HIGH» contiene el tramo del criterio `priority` («prioridad HIGH»), y «casos de» está
dentro de la población, así que es solo filtro. «por estado» no está en ningún criterio, así que es dimensión. Por
tanto, se elige SQL completo.

## Qué no cambia

- **E3a:** su plan ya declaraba `group_by`, así que ya iba a SQL completo. Con el código nuevo, su petición de
  generación es **idéntica byte a byte** a la validada (prueba con las respuestas grabadas). Solo se añade una
  línea de log.
- **La reparación:** ver «Reparación: se conserva la vía exigida» más abajo.
- **Casos estructurados soportados, conservados:**
  - **conteo simple:** `fields=[]`, una métrica `aggregate` sin columnas o con un alias de columna; compila a
    `SELECT COUNT(*) AS count FROM support.cases;`;
  - **conteo filtrado:** `fields=[]` o el campo del filtro, con su cita igual, contenida o cubierta por los
    criterios; compila a `COUNT(*)` con `WHERE` y sin `GROUP BY`;
  - **listado simple** de columnas de la entidad.
- **Sin cambios, ni ampliado ni reducido:** una métrica más un campo de filtro ya iba a SQL completo, porque la
  métrica simple exige un único campo.

## Pruebas (`verificar_reglas_automaticas.py`, `ReglasCapacidadEstructuradaTests`, 9)

- **Reproducción offline de E3b con el código de producción:** la petición del plan sale igual que la grabada.
  Con la respuesta grabada de mini, el generador recibe `RelatedSQLGenerationResult` con
  `generation_mode=sql` (antes, según el log: `structured`). La dimensión detectada es solo
  `support.cases.status`.
- **Controles:**
  - conteo simple y conteo filtrado: estructurados, y compilados con el compilador de producción;
  - conteo por una dimensión (`none` y `null_label`, con y sin métrica, agregación reconocida por `count_target`
    o por la métrica): SQL completo;
  - casos dudosos: tratados como dimensión;
  - constantes, métricas, listados y plan nulo: no son dimensiones.
- **E3a:** misma vía con y sin la comprobación, y petición de generación idéntica byte a byte.
- **Mutantes** (`herramientas/mutantes18.py`), 8 nuevos:
  - sin la comprobación;
  - métrica como dimensión;
  - constante como dimensión;
  - filtro como dimensión;
  - población como filtro;
  - cobertura parcial aceptada;
  - agregación solo por `operation`;
  - cita repetida aceptada.

  Resultado: **8/8 detectados** (`mutantes_resultado.txt`). En la 1.ª ronda sobrevivió «cita repetida aceptada»:
  la prueba no aislaba la repetición. Se corrigió la prueba, no el código, y en la 2.ª ronda queda detectado.
- **Regresión completa:** ver el final del documento.

## Reparación: se conserva la vía exigida (2.º paso, sin llamadas)

**Reproducción previa al cambio** (`reparacion/reproducir_reparacion.py`, salida en `reparacion/antes.txt`).
- Recorrido de producción por `SQLService.ask` con el plan registrado de E3b:
  1. generación en SQL completo (`RelatedSQLGenerationResult`, con `GROUP BY`);
  2. rechazo simulado de la validación semántica;
  3. la única reparación.
- La reparación recibía `EntitySQLGenerationResult`, que admite `structured_query`, porque se construía sin plan.
- Con una respuesta estructurada (conteo sin columnas), producción la compilaba y **ejecutaba
  `SELECT COUNT(*) … WHERE priority = 'HIGH'`, sin agrupación**.
- `assert_repair_preserves_output` no la frena: solo se aplica cuando el intento fallido era estructurado. Lo
  único que podía detenerla era la revisión de operación del LLM, que la reproducción sustituye.
- Las respuestas del generador y del revisor son sustitutos: la reproducción examina el contrato y lo que
  producción acepta, no lo que haría el modelo.

**Cambio (genérico; no pasa el plan, solo la vía):**
- `text_to_sql_service.generate` registra en el resultado `_generation_mode` (`sql`, `structured`, o `None` sin
  ámbito).
- `sql_service` lo pasa a `repair(generation_mode=…)`.
- Con `generation_mode == "sql"` y sin regla documental (`requires_full_sql`), la reparación:
  - usa el mismo formato de SQL completo que la generación (`full_sql_generation_format`, extraído sin cambios
    de `initial_generation_format`);
  - fija `generation_mode=sql`;
  - añade a la instrucción que debe seguir en SQL completo, conservando filtros, campos, agrupaciones, orden y
    límite.
- Además, `sql_service` **no ejecuta** una reparación estructurada de una generación en SQL completo («La
  reparación volvió a la vía estructurada; no se ejecutará»). Es una barrera determinista por si el contrato no
  bastara.
- Sin llamadas ni reintentos nuevos; sin reglas de Cobalto.

**Después del cambio** (`reparacion/despues.txt`):
- la reparación recibe `RelatedSQLGenerationResult`;
- el contrato rechaza la respuesta estructurada;
- la reparación en SQL completo se ejecuta con `GROUP BY c.status`.

**Qué no cambia:**
- **Vía estructurada (conteos simples y filtrados):** la reparación recibe `EntitySQLGenerationResult` y una
  petición **idéntica** a la anterior (`generation_mode` `structured` o ausente).
- **E3a** (reparación documental explícita, `requires_full_sql`): su petición de reparación grabada es
  **idéntica byte a byte** con el código nuevo, igual que su petición de generación.
- La conversión de un SQL de conteo simple en estructurado (`_execute_checked`) no cambia. Solo actúa si el SQL
  completo es un conteo simple sin agrupación, y una consulta agrupada nunca lo es.

**Pruebas:** `ReglasReparacionCapacidadTests` (5):
- recorrido de E3b;
- contrato según la vía (y petición sin cambios en la vía estructurada);
- la generación registra su vía;
- barrera de `sql_service`, que no ejecuta nada;
- reparación de E3a idéntica byte a byte.

**Mutantes:** 4 nuevos, **4/4 detectados**:
- reparación sin la vía exigida;
- vía sin registrar;
- vía sin transmitir;
- reparación estructurada ejecutada.

## Regresión (código final)

- Completa (`run_all_verificar.py` bajo `run_offline.py`): **1247 pruebas, 1210 aprobadas, 37 archivadas, 0
  fallidas** (antes 1233; +14 nuevas).
- `prueba_e3_offline.py`: 9/9.
- `prueba_repeticion_offline.py`: 4/4.
- Los 8 mutantes de la opción 1, repetidos sobre el código final: **8/8 detectados**; con los 4 de la reparación,
  **12/12** (`mutantes_resultado.txt`).
