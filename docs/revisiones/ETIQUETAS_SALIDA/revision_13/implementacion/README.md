# E6, revisión 13 · implementación de P1–P5

Estado a 2026-10-29: **implementado; probado localmente con revisores
simulados**.

- **Pendiente:** la comprobación en PostgreSQL del SQL corregido (ver
  «Pendiente»).
- **Sin cambios externos:** no hubo llamadas al LLM, cambios en Confluence ni
  escrituras operacionales, y no se repitió la consulta real.
- **E6:** sin validación real completa.

## Qué se implementó

| Pieza | Implementación |
|---|---|
| **P2.** Referencias documentales | Módulo nuevo `backend/app/services/documentary_reference_service.py`. Cada fragmento recibido (dependencias y evidencia histórica) se identifica por `chunk_id` (o una posición), versión y `fragment_hash` (SHA-256 del texto exacto), y se divide en unidades deterministas (saltos de línea y fin de frase o elemento: `. ; : ! ?`). El revisor recibe `document_fragments` numerados y cita `{fragment_id, fragment_hash, sentence_from, sentence_to}`. El backend reconstruye el tramo exacto (literal por construcción) y rechaza fragmentos ajenos, hashes obsoletos o distintos, rangos fuera de límite o invertidos y listas vacías. En la revisión de operación, `document_refs` **sustituye** a `document_quotes` (modelos, validación e instrucciones). La revisión previa de predicados, que es otra llamada con otro contrato, sigue con citas literales |
| **P1.** Condiciones | Cada `documentary_applicability_checks` lleva `conditions` (`document_ref`, `aspect`, `status` y `sql_lines`) y `non_condition_refs`. `aspect` ∈ {`branches`, `default_behavior`, `missing_data`, `inconsistent_data`, `calculation`}. `status` ∈ {`implemented`, `not_implemented`, `not_applicable`, `undetermined`}. Las reglas se detallan debajo de la tabla |
| **P3.** SQL contiguo | El resolvedor no cambia. La pauta exige una referencia por cada fragmento contiguo, sin omitir líneas intermedias |
| **P4a.** Única reparación | Si la barrera determinista rechaza el candidato, la llamada disponible se dedica a la revisión de operación (documental) en lugar de la de criterios (`validate_sql_operation(..., barrier_checked=True)`). La petición de reparación contiene `Estructura: …` y `Documental: …`, con las condiciones incumplidas y su texto exacto. Mismo número de llamadas y reparaciones; el candidato no se ejecuta. El candidato reparado vuelve a pasar todas las validaciones obligatorias, y si falla alguna no se ejecuta |
| **P5.** Zona horaria | Es una condición más (`aspect=calculation`) extraída del documento. No hay reglas de UTC, Cobalto ni SLA en la lógica |

**Reglas de P1:**

- `implemented` exige `sql_lines` que resuelvan en el candidato.
- `not_implemented` y `undetermined` **bloquean**, con el texto exacto de la
  condición.
- `not_applicable` exige un motivo.
- Un aspecto `verified` sin ninguna condición de ese aspecto bloquea.
- **Cobertura del texto:** cada unidad de cada fragmento del que se extraen
  condiciones debe quedar en una condición o en `non_condition_refs`. Una
  unidad repetida en fragmentos solapados queda cubierta por su texto exacto.

**Registro de las garantías.** `[SQL DOCUMENTARY CONDITIONS]` las registra por
separado:

- `text_coverage`: `verified`, `incomplete` o `not_applicable`;
- `extraction_exhaustiveness`: siempre `not_demonstrated`;
- `implementation`: solo se comprueba la procedencia de `sql_lines`; la
  corrección semántica no se demuestra.

## Pruebas nuevas (`verificar_condiciones_documentales.py`, hoja; 15 pruebas)

**Condiciones de partida:**

- usan los tres fragmentos v6 indexados;
- el candidato registrado de `c7e2c0b7f2df` y un SQL corregido
  (`../herramientas/corregido_v6.sql`, que acepta la barrera y `validate_sql`);
- cada unidad de los fragmentos 0001 y 0002 se clasifica **explícitamente** en
  la prueba (`CLASSIFICATION`); ningún helper la completa.

| Prueba | Resultado |
|---|---|
| SQL corregido con clasificación completa | Aceptado; cobertura `verified`; exhaustividad `not_demonstrated` |
| **El candidato registrado sigue rechazándose aun con citas válidas** | (1) El veredicto registrado (todo `verified`, sin condiciones) con citas válidas → rechazado: «verificado sin condiciones desglosadas», en los cuatro aspectos. (2) Una clasificación veraz → rechazado: «no implementada… «en un caso cerrado, la fecha de cierre es posterior al instante de referencia;»» y lo mismo con la creación posterior |
| **P5.** Zona horaria | Rechazado con «no implementada para sla_rule/calculation: «La fecha de creación y la fecha de cierre registradas se interpretan en UTC.»». `undetermined` también bloquea |
| **Omitir una condición impide acreditar la cobertura** | Rechazado con «Cobertura… 2 unidad(es) sin clasificar», porque la unidad está en los dos fragmentos solapados |
| Límite: cobertura no es exhaustividad | Si el revisor clasifica las condiciones incumplidas como «no condición», la cobertura se cumple y **el candidato registrado pasa**; el registro dice `not_demonstrated`. Depende del modelo y queda documentado |
| Estados y evidencia de las condiciones | Bloquean: `implemented` sin SQL o con SQL de otro candidato, `not_applicable` sin motivo y una referencia obsoleta. `not_applicable` con motivo no bloquea |
| **P2.** Referencias | Reconstrucción exacta. Se rechazan las referencias ajenas, obsoletas, fuera de rango, en cero, invertidas o vacías, los tipos no enteros y el texto de la versión 5 (otro hash). El revisor recibe fragmentos con versión y hash; en el contrato no queda `document_quotes` |
| **P3.** SQL contiguo | Una referencia que omite la línea intermedia se rechaza; dos referencias contiguas resuelven sin alterar el candidato; la pauta está presente |
| **P4a.** Única reparación | Recibe `Estructura: …` y las tres condiciones incumplidas con su texto. Llamadas: documental, criterios y documental (tres, como antes). El corregido se ejecuta una vez. Si al reparado le falta una condición, no se ejecuta. Si el reparado sigue rechazado por la barrera, tampoco se ejecuta y solo hay dos llamadas |

## Migración de fixtures anteriores

La clasificación de los fallos está en `fallos_migracion.md`, registrada antes
de adaptar.

- **Cambios intencionales de contrato:** ninguno de los fallos reveló un
  defecto del código de producción. Todos venían de C-P2 (`document_quotes`),
  C-P1 (condiciones y cobertura) o C-P4a (orden de llamadas).
- **Dos fallos introducidos por mí durante la migración**, ya corregidos:
  - en `coherent_reviews` traducía las citas documentales antes que las SQL,
    así que las condiciones derivadas no tenían `sql_lines`;
  - a `sla_conditions` le faltaba la condición de `default_behavior`.

**Cómo se migró:**

- **Helper `soporte_citas_sql.with_document_refs`:**
  - traduce las citas al menor tramo de unidades que las contiene;
  - una cita sin respaldo se traduce a una referencia a un fragmento no
    recibido, que el backend rechaza;
  - un aspecto `verified` del contrato anterior se traduce a una condición
    `implemented` con sus `sql_lines`;
  - **no** marca automáticamente el resto de unidades como «no condición»: una
    condición omitida sigue impidiendo la cobertura.
- **Clasificaciones explícitas:** donde un fixture cita un fragmento con más
  unidades, la clasificación se escribió explícitamente en el fixture
  (`sla_conditions` en `contradicciones_operacion` y condiciones en
  `reparacion_etiqueta_sla`).
- **Cambios por P4a, intencionales y sin variar ninguna expectativa de
  rechazo:** en `evidencia_revisor_sla`, la lista de revisiones de criterios
  ya no incluye la del primer candidato, y se cambió el tipo de las llamadas
  esperadas (el mismo número).

## Resultados

| Estado | Resultado |
|---|---|
| Anterior: Q3 opción B (reconstruido en una copia) | 1049 de 1049 (`estado_anterior.txt`) |
| Revisión 13 | **1064 de 1064**, en la cadena y en todas las clases; sin nombres repetidos; 1064 métodos `def test_`, igual al número ejecutado (no se perdió ninguna prueba) |

`REVISION_13.diff` contiene el validador, el módulo nuevo, el helper, las
nueve suites migradas y la suite nueva.

## Ejecución real del SQL en PostgreSQL (2026-10-30, solo lectura)

**Primer intento (2026-10-29):** no se pudo ejecutar, porque la base no estaba
accesible (127.0.0.1:5433). El responsable la levantó después.

**Ejecución:**

- herramienta `../herramientas/comprobacion_corregido_v6.py`, con su salida en
  `../herramientas/comprobacion_corregido_v6.json`;
- sin LLM y sin escrituras: sesión `READ ONLY` con `rollback` para la matriz y
  `execute_read_only_sql` para el SQL completo.

| Comprobación | Resultado |
|---|---|
| Predicado `WHERE` literal de `corregido_v6.sql` sobre los 30 casos (filas `VALUES`, `T` = 2026-10-29 12:00 UTC), sesión `UTC` | **30 de 30** coinciden con la referencia v6; ningún desacuerdo |
| Igual, con la sesión en `America/Lima` | **30 de 30**; ningún desacuerdo. El SQL interpreta las fechas en UTC de forma explícita y no depende de la sesión |
| SQL corregido completo sobre los datos actuales, frente a la referencia v6 ejecutada a continuación (instante 2026-10-30 00:31:26 UTC) | **10 incumplidos**: Luis Mendoza 4, Diego Salazar 3 y José Castro 3, igual que la referencia. 0 casos abiertos en ±120 min del umbral |

**A diferencia del candidato registrado** (`../README.md`, sección 2), que
contaba E17, E18 y L4 y dependía de la zona de la sesión, el corregido coincide
también en los casos de cierre o creación futuros y en los límites de
precisión.

**Límites de la comparación:**

- **Sobre los datos actuales:** se hace por etiqueta (nombre del agente). Los
  nombres son únicos en estos datos y no hay casos sin agente, así que no se
  ejerce la fila «Sin asignar».
- **Coincidencia esperada:** con estos datos también coincidía el candidato
  registrado; la matriz es la que distingue.
- **Alcance:** el SQL corregido lo escribí yo como referencia de prueba; no lo
  generó el sistema. La ejecución acredita que **ese** SQL cumple la
  documentación v6, no que el generador real lo produzca.

## Qué acredita cada tipo de prueba

| Tipo | Qué acredita |
|---|---|
| **Revisores simulados** (1064 pruebas, sin red) | El contrato y las decisiones del backend: referencias documentales, condiciones, cobertura del texto, P4a, P5 y que no se ejecuta nada que no supere todas las validaciones. No acreditan el juicio del LLM real |
| **Ejecución real del SQL en PostgreSQL** (solo lectura) | Que `corregido_v6.sql` da los resultados de la referencia v6 en los 30 casos, con dos zonas de sesión, y en los datos actuales. No acredita nada sobre los revisores ni el generador |
| **Sin validar en real** | El recorrido completo con el LLM: E6 sigue sin validación real completa |

## Limitaciones que siguen dependiendo del modelo

- **Exhaustividad:** que el revisor desglose **todas** las condiciones y no
  clasifique una como «no condición». La prueba de límite muestra que, si lo
  hace, el candidato registrado pasa.
- **Corrección de la implementación:** que el código citado como
  `implemented` aplique realmente la condición. Se comprueba la procedencia,
  no la semántica.
- **Comportamiento del generador:** que corrija las condiciones incumplidas al
  recibirlas en la reparación.
- **Contrato:** que el revisor real produzca el nuevo contrato (referencias
  por unidad y clasificación completa) sin errores de copia de identificadores
  o números de unidad.
