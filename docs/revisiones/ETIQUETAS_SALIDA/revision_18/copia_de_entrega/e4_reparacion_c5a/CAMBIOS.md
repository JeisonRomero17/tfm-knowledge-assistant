# Reparación acotada: retirar un campo no pedido (C5a, sin llamadas)

Fecha: 2026-11-03. Cambio en prototype_r18, sin integrar. Diff: `CAMBIOS.diff`. Bases en `base/`: los cuatro
ficheros de producción, tal como estaban en `../seguimiento_c5b/congelado`. Se reconstruyeron quitando el cambio y
coinciden por sha256.

Diagnóstico de partida: `../seguimiento_c5b/ejecucion/RESULTADO.md`.

## Cambio

**`structured_sql_service.removable_output_columns`** (determinista, genérico). Una columna del intento fallido
puede retirarse en la única reparación **solo si se cumplen todas estas condiciones:**
1. **La revisión de la operación la identifica:** un `issue` tipificado `output_fields`, no refutado, cuyo motivo
   nombra la columna como identificador exacto. No se interpreta el resto del texto.
2. **El plan de salida la respalda** con exactamente un campo cuyas columnas son solo esa columna de la entidad.
3. **La cita de ese campo corresponde solo a selección o límite:**
   - es un tramo único de la pregunta;
   - no se solapa con la cita de otro campo;
   - cada carácter alfanumérico cae en tramos únicos de criterios de pertenencia del contrato (`population` y
     filtros) o en el valor del límite del intento fallido, escrito como número en la pregunta.

**Si la cita también pide el campo, es ambigua (no literal o repetida), el límite está en palabras, o el revisor
no nombra la columna, el campo se conserva.**

**Cómo se aplica:**
- `assert_repair_preserves_output(..., allowed_removals=…)` exime **solo** esas columnas. El resto de campos, el
  orden, el límite y los filtros se conservan como antes; sin `allowed_removals`, el comportamiento es idéntico al
  anterior.
- `sql_service` lo calcula únicamente cuando el rechazo trae `operation_issues` (los issues no refutados que ahora
  adjunta `validate_sql_operation`) y lo registra en `[SQL REPAIR FIELD REMOVAL ALLOWED]` (columnas y base, sin
  textos).
- `text_to_sql_service.generate` deja el plan de salida en el resultado (`_requested_output`).

**La reparación aceptada pasa los demás controles antes de ejecutarse:** se compila de nuevo, pasa
`validate_sql` y una nueva revisión de la operación, como cualquier reparación.

**Sin llamadas, reintentos ni reglas de Atlas.** Ninguna petición al modelo cambia: solo se añaden atributos al
resultado y a la excepción.

**Qué no cambia:**
- **E3a:** su candidato fallido era SQL completo, y esta vía solo actúa sobre un intento estructurado.
- **E3b y C1-C4 de E4:** no tuvieron reparación.

## Pruebas (`verificar_reglas_automaticas.py`, `ReglasReparacionCampoNoPedidoTests`, 5)

1. **Reproducción de C5a** por `SQLService.ask`, con las respuestas grabadas del plan de salida, la generación, la
   revisión de la operación y la reparación.
   - La petición de generación es **idéntica a la grabada**.
   - La reparación retira **solo `invoice_id`** (`[SQL REPAIR FIELD REMOVAL ALLOWED]`) y conserva
     `invoice_number` y `status`, `"status" <> 'REJECTED'` y `LIMIT 5`.
   - Pasa la 2.ª revisión de la operación. Esta respuesta **no está grabada**, porque la ejecución real se detuvo
     antes; es un sustituto explícito.
   - Se ejecuta en SQLite sobre las filas congeladas de E4: 5 filas de la referencia, ninguna REJECTED.
   - El motivo grabado del revisor nombra las tres columnas. Lo que distingue a `invoice_id` es su cita («5
     facturas de Atlas»: límite + `population`), frente a «con su número» y «y su estado».
2. **El identificador pedido explícitamente se conserva:** con «con su identificador» o una cita mixta (selección
   + identificador), la barrera rechaza la reparación («campo invoice_id»).
3. **El revisor no identifica el campo:** motivo sin el nombre, otro aspecto o ningún issue. Se conserva, y por
   `SQLService.ask` la reparación se rechaza como en la ejecución real, sin ejecutar nada.
4. **Citas ambiguas o compartidas:** no literal, repetida, solapada con otro campo (también un solape puro dentro
   de la selección), límite en palabras o campo con varias columnas. Todas conservan el campo.
5. **Solo el campo acreditado:** quitar además `invoice_number` o el límite sigue bloqueado, y sin acreditación el
   comportamiento es el de antes.

## Mutantes

**9/9 detectados por su prueba** (`mutantes_resultado.txt`, una invocación por mutante):
- retirada sin issue;
- cualquier aspecto acredita;
- cita parcial acredita;
- solape aceptado (superviviente en la 1.ª ronda por un hueco de la prueba; se añadió el solape puro);
- límite no acreditado;
- campo multicolumna retirable;
- barrera que ignora el permiso;
- issues no transmitidos;
- plan de salida no registrado.

## Regresión

1267 pruebas: 1230 aprobadas, 37 archivadas, 0 fallidas. Arneses: `prueba_c5_offline.py` 5/5.

## Límites

- **El revisor tiene que nombrar la columna.** Si no lo hace, el campo se conserva y C5a puede fallar como en la
  secuencia anterior (sin respuesta errónea).
- **Un campo pedido cuya cita esté dentro de la cita de `population`** podría retirarse si además el revisor lo
  señala. Las dos señales independientes y las condiciones de unicidad y no solape lo acotan, pero no lo eliminan.
- **No validado con el LLM real.**
