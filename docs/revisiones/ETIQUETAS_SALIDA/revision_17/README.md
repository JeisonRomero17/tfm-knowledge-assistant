# Revisión 17: lista por unidad (A) y una sola revisión de la regla documental (B)

Estado a 2026-10-31. Implementa la propuesta A + B de
`revision_16/REVISION_DISENO.md`, tras los cuatro fallos reales de la fase 1
del piloto (`revision_16/piloto/ejecucion_1..4`).

**Probado solo localmente, con revisores simulados y salidas reales grabadas.
No está validado funcionalmente: no se ha ejecutado con el LLM real. E6 sigue
pendiente.** Sin llamadas de pago en esta revisión.

## Qué demuestra y qué no cada tipo de prueba

- **Revisor simulado:** prueba cómo responde el backend a la decisión que recibe.
  No demuestra que el revisor real decida bien.
- **Salida real grabada:** reproduce lo que el revisor real devolvió. Las del
  contrato anterior se migran con la regla M17 (§6), que **conserva sus errores**:
  ninguna respuesta grabada incorrecta se convierte en un veredicto correcto.
- **Mutante:** prueba que existe al menos una prueba que falla si se retira el
  control (§7).

## 1. Contrato nuevo de la revisión de operación

`SQLOperationReview.documentary_rule_checks`: una `DocumentaryRuleCheck` por
criterio documental (`origin=documentation`).

| Campo | Contenido |
|---|---|
| `key` | El criterio documental. |
| `mode`, `applicability_columns`, `selection_criterion_keys` | Solo si **no** hay revisión de predicados previa para ese criterio; si la hay, el esquema no los pide. |
| `evidence` | `[{evidence_id, sql_lines}]`: código del candidato exacto (referencias por líneas, `resolve_sql_refs`). |
| `units` | Una decisión **obligatoria por esquema** por cada unidad numerada `fragment_<n>.u<k>` de cada fragmento recibido: `UnitDecision{status, evidence_ids, reason}`. |
| `summary` | Texto libre, sin efecto. |

`status` ∈ `non_condition`, `implemented`, `not_implemented`, `not_applicable`,
`undetermined`. Orden del esquema: evidencia antes que el veredicto.

**Retirado del contrato:** `documentary_applicability_checks`, `conditions`,
`unit_classification`, `non_condition_refs`, `formula_checks`, los veredictos
por aspecto (B3: los aspectos dejan de existir en el contrato) y las
`document_refs` de aplicabilidad. Una sola representación: no hay dos
veredictos que puedan contradecirse.

## 2. Reglas deterministas (`_documentary_rule_errors`)

**Defecto del SQL** (bloquea; aparece antes de «Revisión no concluyente»):

- unidad `not_implemented`: «Condición documental no implementada para
  <key>: «<texto exacto>»», con el motivo del revisor.

**Defectos de la revisión** (bloquean; aparecen en «Revisión no concluyente»):

- unidad `undetermined`;
- `not_applicable` sin motivo;
- `implemented` sin `evidence_ids` o citando una evidencia inexistente o no
  resoluble (otro candidato, fuera de rango, código ausente…);
- evidencia declarada que no resuelve, aunque ninguna unidad la cite;
- decisiones distintas en las dos copias de una misma unidad en fragmentos
  solapados (`overlapping_units`: mismos caracteres de la página, unidad
  completa en ambos);
- ninguna unidad `implemented`;
- falta, sobra o se repite la comprobación de algún criterio documental.

**Aplicabilidad:** la de la revisión de predicados (antes de generar el SQL) si
existe; si no, la declarada. Se **contrasta con el SQL final**:

- `row_dependent`: cada columna debe estar autorizada en el esquema y aparecer
  como token ejecutable del SQL (no en literales ni comentarios);
- `selection`: cada clave debe ser un criterio vigente del alcance distinto de
  `population`, `output` y el propio criterio, y debe haber al menos una;
- `universal`: sin columnas ni claves.

## 3. Dónde se comprueba ahora `sla_rule` (B1)

Antes, `sla_rule` se revisaba dos veces: en la revisión de criterios
(`covered`) y en la documental. Ahora:

1. **Revisión de criterios** (`validate_sql_semantics`): solo recibe los
   criterios `origin=user` (`all_required_criteria`) y la lista
   `documentary_criteria_reviewed_elsewhere` (p. ej. `["sla_rule"]`), con la
   instrucción de no incluirlos. Si el revisor los incluye, el backend los
   rechaza como criterios desconocidos. **Esta revisión ya no acredita
   `sla_rule`.** Sigue acreditando `priority` (criterio de usuario), que es
   la clave de la selección.
2. **Revisión de operación** (`validate_sql_operation`): exige exactamente una
   `documentary_rule_checks` por criterio documental (si no, «Falta una
   revisión exacta de aplicabilidad por criterio documental») y aplica §2.
   **Es el único sitio donde se comprueba que el SQL implementa la regla:
   unidad por unidad, con el texto exacto del documento y referencias al
   código.**

Pruebas: `R16UnitChecklistRuleTests.test_where_the_sla_rule_is_now_verified`
(el contrato de criterios excluye `sla_rule`; sin comprobación documental el
SQL se rechaza) y los mutantes `B1_sla_en_revision_criterios` y
`revision_documental_no_obligatoria`.

**La aplicabilidad validada antes de generar SQL no prueba que el SQL sea
correcto.** Solo fija *a qué registros* se aplica la regla y se recontrasta
con el SQL final (§2). No demuestra el umbral, la fórmula ni el tratamiento de
fechas: eso solo lo deciden las unidades. Prueba:
`test_prior_applicability_does_not_prove_the_sql` (umbral 24 en vez de 8: la
aplicabilidad `selection` por `priority` sigue siendo válida y el SQL se
bloquea por la unidad «Prioridad: HIGH SLA objetivo: 8 horas»).

## 4. Pruebas retiradas o mantenidas

- **Q4 retirada** (`_missing_data_proof`, `_condition_errors`,
  `_rejection_error`): refutaba rechazos de aspectos (`missing_data`) que ya no
  existen. Los hechos (`null_propagation`, `temporal_context`…) siguen en
  `verified_facts`, solo informativos.
- **Se mantienen:** Q2 (prueba de identidad de agrupación) y Q3 (política de
  interpretación del orden). Los `issues` sin prueba siguen bloqueando.

## 5. Límites (lo que el backend NO demuestra)

- **Corrección de cada decisión:** si el revisor marca `implemented` una unidad
  que el SQL no aplica, citando código real, el backend lo acepta. La evidencia
  acredita procedencia, no que ese código aplique esa regla. El log
  `[SQL DOCUMENTARY CONDITIONS]` lo declara (`decision_correctness:
  not_demonstrated`).
- **Clasificación `non_condition`:** el backend no puede saber si una unidad es
  realmente descriptiva. Solo exige coherencia entre copias solapadas y al menos
  una unidad implementada.
- **Selección:** la regla de §2 comprueba que la clave es un criterio vigente
  elegible, no que el SQL filtre por ella. Eso lo acredita la revisión de
  criterios de ese criterio de usuario.
- **Solapes:** solo se comparan unidades completas en los mismos caracteres; una
  unidad cortada por el troceado no forma pareja.
- **Coste por unidad:** cada fragmento añade una decisión obligatoria por unidad
  (117 en E6); más fragmentos implican más salida.
- **Falsos rechazos del revisor real:** son el modo de fallo observado en
  `ejecucion_1` y `ejecucion_4`. El contrato nuevo los hace visibles con el
  texto exacto, pero no los evita.

## 6. Migración M17 de fixtures y salidas grabadas (`soporte_citas_sql.py`)

`to_rule_checks` (revisión documental) y `criteria_for_contract` (revisión de
criterios), aplicados por `validating`. Solo en pruebas; nunca en producción.

- Unidad dentro de condiciones: el estado más restrictivo
  (`not_implemented` > `undetermined` > `implemented` > `not_applicable`).
  `implemented` sin `sql_lines` → `undetermined`.
- Unidad citada por un aspecto rechazado → `not_implemented` con el motivo del
  aspecto (los motivos se acumulan).
- Aspecto verificado con SQL no resoluble o apoyado en unidades no condición →
  `undetermined`.
- Unidad `condition` sin desglose u **omitida** → `undetermined` (bloquea, como
  bloqueaba). **Nunca `non_condition`.**
- `valid=false` → issue «Aplicabilidad documental rechazada: …» (bloquea).
- Revisión de criterios: se retira la comprobación de un criterio documental
  que lo daba por cubierto. Una que lo **rechazaba** se conserva y sigue
  bloqueando.

**Qué reproduce cada salida real grabada** (`verificar_piloto_revision16.py`):

| Salida | Prueba | Reproduce |
|---|---|---|
| `ejecucion_1` | `test_the_correct_sql_is_still_rejected_and_every_review_defect_is_named` | El falso rechazo de `default_behavior` queda como unidades `not_implemented` con el motivo del revisor, y las unidades no clasificadas quedan `undetermined`. El SQL correcto **sigue rechazado**. |
| `ejecucion_2` | `R16CriteriaReferenceTests` | Solo la revisión de criterios (referencia 9-10 para un código de 8-12), que la normalización resuelve a 8-12. No hay revisión documental grabada. |
| `ejecucion_3` | `test_ordering_claim_other_is_no_longer_producible`, `test_recorded_review_is_rejected_by_its_own_incoherence` | `ordering_claim='other'` ya no es válido en el esquema. Con el tipo que corresponde a su propio motivo (cambio declarado en la prueba, solo para alcanzar el resto), el issue `[schema]` sin defecto y las 41 unidades sin desglose (`undetermined`) **siguen bloqueando**. |
| `ejecucion_4` | `test_recorded_false_not_implemented_of_ejecucion_4_is_preserved` | El falso `not_implemented` sobre fechas ausentes o inconsistentes (la referencia independiente da 30/30 y 7/7) **se conserva** como error del revisor y bloquea. |
| `0d0961024c71` (candidato 2) | `prueba_piloto_offline.test_typed_grading_of_recorded_real_reviews` | Rechazo sin ninguna unidad incumplida en la regla UTC: el arnés lo califica como rechazo **sin motivo acreditado** y se detiene. |

## 7. Controles negativos (`herramientas/mutantes17.py`)

Cada mutante retira un control en una copia del repositorio y ejecuta las 1142
pruebas una vez. Primero se ejecuta la copia **sin mutar**, que debe pasar
entera; así ningún fallo se debe al entorno de la copia. Antes la copia omitía
`frontend/`, y `test_frontend_does_not_present_it_as_complete` fallaba en todos
los mutantes: era un fallo ajeno al control. Ahora la copia incluye
`frontend/src` (sin `node_modules`).

Resultado (2026-10-31, `herramientas/mutantes17_resultado_2026-10-31.txt`): copia
sin mutar 1142/1142; **14/14 mutantes detectados**, cada uno por la clase de
prueba declarada cuando se declaró una.

| Mutante (control retirado) | Lo detecta, entre otras |
|---|---|
| `B1_sla_en_revision_criterios` (sla_rule vuelve a la revisión de criterios) | `test_where_the_sla_rule_is_now_verified` |
| `not_implemented_no_bloquea` | `test_each_defect_blocks_on_its_side` y otras 20 pruebas |
| `undetermined_no_bloquea` | replays de `ejecucion_1` y `ejecucion_3`, `test_rejection_without_unmet_condition_is_a_contradiction` |
| `implemented_sin_evidencia_aceptado` | `test_each_defect_blocks_on_its_side` |
| `solape_desactivado` | `test_each_defect_blocks_on_its_side` [solape incoherente] |
| `ninguna_unidad_implementada_aceptada` | `test_each_defect_blocks_on_its_side`, `test_not_applicable_is_not_an_evidence_bypass` |
| `aplicabilidad_previa_sin_contraste_sql` (columnas) | `test_claimed_governing_column_absent_in_sql_is_rejected`, `test_column_name_in_literal_is_not_a_column_reference` |
| `seleccion_sin_contraste` (claves de selección) | `R17SelectionApplicabilityTests` (2 pruebas, 6 subcasos) |
| `seleccion_acepta_output` | `R17SelectionApplicabilityTests` [output] |
| `revision_documental_no_obligatoria` | `test_current_documentary_criteria_still_require_their_checks` y 4 más |
| `evidencia_sin_resolver` | `test_invalid_evidence_blocks_even_when_units_cite_it` y 3 más |
| `M17_omitidas_como_non_condition` | `test_migration_preserves_errors_and_never_invents_non_conditions`, replay de `ejecucion_1` |
| `M17_sin_desglose_como_non_condition` | replay de `ejecucion_3` |
| `M17_criterio_rechazado_retirado` | `test_migration_preserves_errors_and_never_invents_non_conditions` |

## 8. Contraejemplo de `seleccion_sin_contraste` (nuevo)

`R17SelectionApplicabilityTests`:

- **Clave válida:** `['priority']` → sin errores (control positivo).
- **Claves que no acreditan la selección:** vacía, el propio criterio
  (`sla_rule`), `population`, `output` (presente en el alcance, pero no
  elegible), un criterio no activo (`agent_filter`) y una válida junto a una
  inexistente → «Condición de aplicabilidad no acreditada por selección para
  sla_rule».
- **Ruta de producción:** `validate_sql_operation` con una revisión de
  predicados previa que trae `agent_filter` y un revisor de operación veraz →
  bloqueado.

Al escribirlo apareció un hueco real: el contraste posterior al SQL aceptaba
`output` como clave de selección, mientras que el esquema y la revisión de
predicados lo excluyen. **Corregido** (mismo conjunto elegible en los tres
sitios); el mutante `seleccion_acepta_output` lo cubre.

## 9. Diff histórico: limitación

**No existe una base fiable del estado anterior a la revisión 17.** No se guardó
ninguna copia, y reconstruirla exigiría invertir las ediciones y scripts del
registro de la sesión, incluidas funciones retiradas cuyo texto no está en
ellos. No se presenta ningún diff de la revisión 17 como exacto.

- **Archivos de producción modificados:**
  `sql_semantic_validator_service.py` (contrato, reglas, B1, retirada de Q4,
  claves elegibles) y `documentary_reference_service.py`
  (`UnitDecision`, `unit_checklist_model`, `unit_decisions`,
  `overlapping_units`; retiradas las funciones de clasificación por índice).
- **De pruebas:** `soporte_citas_sql.py` (M17), la hoja
  `verificar_piloto_revision16.py`, el arnés del piloto y su prueba sin red,
  la herramienta de reconstrucción de la revisión 15 y estas suites:
  - reescritas: `verificar_cobertura_formulas.py`,
    `verificar_retiro_ausente_y_prueba_documental.py`,
    `verificar_contradicciones_operacion.py` (Q4 retirada),
    `verificar_reconstruccion_0d0961024c71.py` (revisor veraz con el contrato nuevo);
  - expectativas actualizadas: `verificar_condiciones_documentales.py`,
    `verificar_evidencia_revisor_sla.py`, `verificar_hechos_operacion.py`,
    `verificar_sin_criterios_documentales.py`, `verificar_orden_interpretacion.py`,
    `verificar_aplicabilidad_documental.py`;
  - renombrado mecánico o paso por `validating`:
    `verificar_esquema_revision_completa.py`, `verificar_etiquetas_salida.py`,
    `verificar_reparacion_explicita.py`, `verificar_revision_documental_coherente.py`,
    `verificar_reparacion_reglas_condicionales.py`,
    `verificar_retiro_idempotente_revision.py`, `verificar_reparacion_etiqueta_sla.py`.
- **Base para los cambios siguientes:** `estado/estado_revision_17.zip` con
  `estado/MANIFEST.sha256` (SHA-256 por archivo, contenido con LF, commit base
  y fecha; 305 archivos, zip sha256 `e5c5ac1998dd5ccb5f35503c80ad57f8968cddd72549c88a9b2e6a99de7c7eb1`, sin `.env`).
  `herramientas/instantanea.py diff` da el diff exacto de cualquier
  cambio posterior respecto a esta copia.

## 10. Siguiente piloto (preparado, NO autorizado)

Mismo arnés (`revision_16/piloto/piloto.py`), ya calificando con el contrato
nuevo (unidades `not_implemented`/`undetermined` con el texto esperado). Carpeta
de salida: `revision_16/piloto/ejecucion_5/` (no existe todavía). Se niega a
llamar sin `--autorizado`; sin reintentos del SDK (`max_retries=0`).

**Medido sin red** (petición real de la revisión de operación construida por
producción para `1_correcta`):

- esquema estricto: 22 546 caracteres (antes 33 400);
- mensajes: 50 179 caracteres (antes 54 706);
- calibrado con la entrada registrada en `ejecucion_4` (20 397 tokens para unos
  88 100 caracteres): unos **16,8 k tokens de entrada**, frente a 20,4 k.

**Estimado, no medido:** salida de la revisión de operación ≈ 4-7 k tokens
(117 decisiones obligatorias más motivos y evidencia; las registradas eran
2,7-3,2 k con menos campos). Razonamiento registrado: 0.

| | Fase 1 (`ejecucion_5`) | Fase 2 (solo si la fase 1 pasa) |
|---|---|---|
| Máximo de llamadas (exigible) | 10 | 21 |
| Coste esperado | ≈ 0,15-0,30 USD | ≈ 0,20-0,50 USD |
| Cota dura (tope + llamada en curso) | ≤ 1,78 USD | ≤ 2,28 USD |

**Presupuesto propuesto para un ciclo acotado** de prueba, diagnóstico y
corrección:

1. fase 1 una vez; si pasa, fase 2 una vez (recorrido completo con
   `OrchestratorService.ask`, SQL ejecutado en solo lectura, contraste con la
   referencia independiente —datos actuales, 30/30 y 7/7 en UTC y Lima,
   identidad— y respuesta con cada fila): cota ≤ 4,06 USD;
2. reserva para **una** repetición de cada fase, solo tras una corrección
   concreta, justificada y registrada, conservando los resultados anteriores:
   cota total ≤ 8,12 USD (esperado ≈ 0,7-1,6 USD en total).

Parada ante el primer veredicto incorrecto o un rechazo sin motivo acreditado.
Nada se repite automáticamente. **Solo si la fase 2 pasa sin fallos parciales**
se pediría una prueba desde el frontend.

## 11. Pruebas

- **Regresión:** 1142/1142 (cadena desde la hoja `verificar_piloto_revision16.py`
  y cada clase una vez con `run_all_verificar.py`). Tras `ejecucion_5`: 1145/1145 (replay añadido).
- **Arnés del piloto, sin red:** 7/7 (`revision_16/piloto/prueba_piloto_offline.py`).
- **Mutantes:** §7.

```powershell
..\.venv\Scripts\python.exe -I docs\revisiones\E5_R1\herramientas\run_offline.py . verificar_piloto_revision16.py
..\.venv\Scripts\python.exe -I docs\revisiones\E5_R1\herramientas\run_offline.py . docs\revisiones\E5_R1\herramientas\run_all_verificar.py
..\.venv\Scripts\python.exe -X utf8 -I docs\revisiones\E5_R1\herramientas\run_offline.py . docs\revisiones\ETIQUETAS_SALIDA\revision_16\piloto\prueba_piloto_offline.py
..\.venv\Scripts\python.exe -X utf8 docs\revisiones\ETIQUETAS_SALIDA\revision_17\herramientas\mutantes17.py . $env:TEMP\m17
```

## 12. Resultado de la fase 1 en `ejecucion_5`: fallida (autorizada, una sola ejecución)

Versión exacta: `revision_16/piloto/ejecucion_5/VERSION_CODIGO.txt` (árbol idéntico a
la instantánea de §9). Respuestas completas en `entradas.jsonl` y `llamadas.jsonl`.
No se envió al modelo ningún veredicto esperado ni la referencia: las apariciones de
«referencia» en las entradas son el texto del documento («instante de referencia»)
y los prompts de producción.

- **1_correcta: rechazado** (esperado: aceptar). El arnés se detuvo; los SQL 2-5 no
  se revisaron.
- **Llamadas:** 2 (criterios: 6 644 tokens de entrada / 324 de salida; operación:
  16 007 / 3 136, 0 de razonamiento, `gpt-5.4-mini-2026-03-17`).
- **Gasto real:** 0,032558 USD. Acumulado del piloto: 0,1385 USD.
- La entrada medida (16,0 k) coincide con la estimación sin red (16,8 k); la salida
  (3,1 k) quedó por debajo de la estimada (4-7 k).

**Qué funcionó:** el revisor tomó una decisión por cada una de las 117 unidades
(91 `non_condition`, 18 `implemented`, 8 `not_implemented`), todas sus
referencias SQL resolvieron, y el orden no pedido se resolvió por la política Q3.
El backend bloqueó con el texto exacto de cada unidad.

**Causa del rechazo: error de lectura del revisor, no defecto del SQL.**

- Marcó `not_implemented` las ocho unidades de fechas ausentes o inconsistentes,
  con motivos como «la consulta solo filtra por prioridad y por elapsed_hours» y
  «no hay comprobación específica de que closed_at sea posterior a created_at».
- Es falso: las líneas 15-23 del SQL comprueban exactamente esas situaciones
  (`closed_at IS NOT NULL`, `created_at <= closed_at`, `created_at <=
  CURRENT_TIMESTAMP`, `closed_at <= CURRENT_TIMESTAMP`, por estado). La fecha de
  creación ausente queda excluida por la semántica de NULL en esas comparaciones.
- **Contradice su propia evidencia:** su `e2` cita las líneas 16-23, pero solo la
  usa para la prioridad. Ninguna unidad `not_implemented` cita evidencia.
- Además decidió distinto las mismas unidades en las dos copias solapadas
  (`not_implemented` en un fragmento, `non_condition` en el otro). El backend lo
  detectó como defecto de la revisión.
- **Es sistemático:** `ejecucion_4` (contrato 16) negó las mismas reglas de fechas.
  Son 2 de 2 con los dos últimos contratos.

Prueba local que lo reproduce sin convertirlo en correcto:
`R17PilotExecution5Tests` (recorrido de producción con las salidas reales, sin
migrar; rechazo, motivos falsos, incoherencia del solape y contradicción con
`e2`).

**Sin cambios de producción.** Ninguna corrección del backend hace que el revisor
lea bien el SQL, y la regla vigente es no añadir otra capa sin presentarla antes.
Opciones en §13.

## 13. Opciones tras `ejecucion_5` (propuesta, NO implementada)

1. **Inventario determinista de filtros por fila** (hecho informativo nuevo en
   `verified_facts`): cada predicado de WHERE/ON/HAVING de cada CTE y de la consulta
   principal, descompuesto por AND/OR, con sus líneas y columnas. Ataca la causa
   observada («solo filtra por prioridad»). Se prueba localmente que el inventario
   es exacto; si el revisor lo usa solo se ve con el LLM real.
2. **`not_implemented` con evidencia del código examinado:** la unidad debe citar
   (`evidence_ids`) el código que el revisor juzga insuficiente. Sin evidencia, es
   defecto de la revisión (sigue bloqueando). Obliga a localizar el código antes de
   negar. No convierte en correcta ninguna decisión ni relaja ningún bloqueo.
3. **Cambio de paradigma** (fuera del alcance del cierre): sustituir el juicio del
   LLM sobre «el SQL implementa el texto» por una comprobación diferencial con
   datos. Exige una referencia ejecutable por regla, que hoy solo existe para E6.

**Recomendación:** 1 + 2 juntas, probadas localmente con mutantes y con el replay
de `ejecucion_4` y `ejecucion_5` (que deben seguir rechazados). Después, con una
nueva autorización, una fase 1 en `ejecucion_6` con los mismos límites
(≤ 10 llamadas, ≤ 1,78 USD; esperado ≈ 0,15-0,30 USD si pasan los cinco SQL, o
≈ 0,035 USD si se detiene en el primero). Si vuelve a fallar en el mismo punto, la
conclusión documentada sería que la verificación documental por LLM no es fiable
para esta regla, y la opción 3 o una validación humana pasan a ser la alternativa.

## 14. Opciones 1 y 2 implementadas (sin llamadas de pago; no validadas con el LLM real)

Diff exacto frente a la instantánea de §9: `implementacion/OPCIONES_1_2.diff` (incluye
también el replay de `ejecucion_5`, añadido después de la instantánea).

### Opción 1: `verified_facts.row_filters` (`sql_operation_facts_service._row_filters`)

Hecho informativo: el backend no decide nada con él. Por cada nivel del SQL:

- **Nivel:** `CTE <nombre>`, `consulta principal`, `subconsulta en <cláusula> de <nivel> (línea n)`, o
  `[rama k de n de una operación de conjuntos]`.
- **`consumed`:**
  - `true` si llega al resultado (lectura tras FROM/JOIN desde la consulta principal o desde un CTE
    consumido);
  - `false` si nadie lo lee, o solo lo leen CTE que no llegan;
  - `null` si el nombre aparece de otra forma que no se sabe clasificar. Nunca `true` por defecto.
- **`filters`:** cada WHERE, ON/USING (con el tipo de unión y la relación), HAVING y FILTER de un agregado,
  con sus líneas, la condición como árbol y `effect`, la semántica de su cláusula en PostgreSQL. Por
  ejemplo, el ON de un LEFT JOIN «no descarta filas de la relación izquierda».
- **Árbol de la condición:** `and`, `or`, `not`, `group` (paréntesis) y hojas `{condition, lines,
  contains_subquery}` con el texto exacto. No se parte dentro de CASE … END ni el AND de BETWEEN, y las
  condiciones de una subconsulta quedan en su propio nivel.
- **Reconstrucción no fiable:** `status=unknown` con su motivo, y la revisión sigue. Ocurre con LATERAL,
  WITH RECURSIVE, un WITH de otra forma, paréntesis desequilibrados o una condición o cláusula vacía.
- **`guarantee` y `not_included`:** lo dicen explícitamente. Es estructura, no prueba: una rama de un or
  no se cumple sola, y un CTE no consumido no llega al resultado. No incluye las condiciones de CASE
  (están en `filter_contexts`), los límites de filas (`ordering_context`) ni las restricciones implícitas.

El prompt de la revisión de operación pide comprobar el inventario y el SQL antes de un `not_implemented`.
Medido sin red: la entrada pasa de 50 179 a 53 701 caracteres, unos +0,8 k tokens (≈ 17,6 k en total).

### Opción 2: negación vinculada al código examinado

Un `not_implemented` es **defecto del SQL** solo si `evidence_ids` cita evidencia resoluble del
candidato (el código examinado: el que contradice la unidad, o el del nivel y la cláusula donde tendría
que aplicarse) **y** `reason` no está vacío. Si no, «Negación documental sin evidencia SQL verificable»
es una **revisión no concluyente**: bloquea igual, conserva el motivo del revisor y nunca se acepta ni se
atribuye al SQL. La evidencia acredita procedencia, no que el motivo sea cierto.

### Salidas reales: sin alterar

`test_recorded_responses_are_kept_unaltered` fija el SHA-256 de `ejecucion_4/llamadas.jsonl` y
`ejecucion_5/llamadas.jsonl`. Cambia su **clasificación**, no su contenido ni su bloqueo:

- **`ejecucion_5`:** sus 8 negaciones no citaban código. Ahora son revisión no concluyente con sus
  motivos falsos íntegros, y no queda ningún defecto atribuido al SQL. El SQL correcto **sigue
  rechazado**.
- **`ejecucion_4` y `ejecucion_1`** (migradas con M17): igual. La migración ahora conserva también las
  `sql_lines` que la salida original citaba para una condición `not_implemented` o un aspecto rechazado.
  Es contenido suyo; sin él, la evidencia queda vacía.

**Fixtures simulados que cambian, y por qué:**

- `truthful_review` y la clasificación simulada de `verificar_condiciones_documentales` citan ahora el
  código examinado en sus negaciones (contrato nuevo): el cálculo del tiempo abierto o la comparación
  con el umbral.
- Dos pruebas de `verificar_cobertura_formulas` que niegan sin evidencia esperan ahora el mensaje de
  revisión no concluyente. Siguen bloqueando y sin ejecutar.
- Se añadieron casos sin evidencia, con evidencia desconocida u obsoleta y sin motivo.

### Pruebas nuevas

- **`R17RowFilterInventoryTests` (10):**
  - SQL del piloto: solo la prioridad es global; las fechas, en su rama OR; las líneas exactas.
  - Filtros en ramas distintas que no son globales.
  - Precedencia de AND sobre OR sin paréntesis.
  - CTE no consumido, encadenado o ambiguo.
  - ON de LEFT JOIN frente a WHERE frente a INNER JOIN.
  - Subconsulta EXISTS en su nivel, con NOT y paréntesis.
  - UNION, BETWEEN y CASE atómicos.
  - Literales y comentarios que contienen WHERE/OR.
  - Casos no reconstruibles (`unknown`).
  - Llegada del inventario al contrato del revisor.
- **`R17NegationEvidenceTests` (5):** sin evidencia, con evidencia desconocida, sin motivo, con referencia
  obsoleta (revisión no concluyente), vinculada (defecto del SQL) y SHA-256 de las salidas reales.

### Controles negativos (`herramientas/mutantes_opciones_1_2_resultado_2026-10-31.txt`)

Copia sin mutar: 1160/1160. **10/10 mutantes nuevos detectados** por su clase:

| Mutante (control retirado) | Lo detecta |
|---|---|
| `negacion_sin_evidencia_es_defecto_sql` | `R17NegationEvidenceTests` (y los replays de ejecucion_1/4) |
| `negacion_sin_motivo_vinculada` | `test_without_reason_the_review_is_inconclusive` |
| `negacion_sin_evidencia_aceptada` | `R17NegationEvidenceTests`, replays |
| `or_aplanado_como_and` | ramas, precedencia, SQL del piloto, subconsulta |
| `parentesis_perdidos` | ramas, SQL del piloto, subconsulta |
| `not_perdido` | `test_subquery_conditions_stay_in_their_own_level` |
| `cte_no_consumido_como_consumido` | `test_unconsumed_cte_filters_are_marked_as_not_reaching_the_result` |
| `left_join_como_where` | `test_left_join_on_condition_is_not_a_row_filter_of_the_left_side` |
| `between_partido` | `test_set_operation_branches_and_atomic_expressions` |
| `reconstruccion_dudosa_aceptada` | `test_unreliable_reconstruction_is_unknown_and_never_blocks` |

`reconstruccion_dudosa_aceptada` sobrevivió en la primera pasada: sin la comprobación de parte vacía,
`WHERE a = 1 OR` también salía `unknown`, pero por un fallo incidental, y una parte vacía intermedia
(`OR OR`) habría dado una hoja falsa. La prueba exige ahora el motivo específico e incluye ese caso.

### Arnés del piloto

`grade` solo acredita el motivo de los SQL 2 y 3 con una negación **vinculada**: evidencia que resuelve
contra ese SQL y motivo. `undetermined`, sin evidencia, sin motivo o con evidencia de otro candidato:
motivo no acreditado y parada. Prueba: `test_only_a_linked_negation_accredits_the_reason` (8/8 sin red).

### Límites

- **El inventario no hace que el revisor lea bien el SQL.** Solo pone delante la estructura que
  `ejecucion_5` ignoró. Si ayuda solo se sabe con el LLM real.
- **La opción 2 no puede comprobar que el motivo sea cierto:** un revisor puede citar código real y negar
  falsamente. Ese caso sigue siendo defecto del SQL según el revisor.
- **Lo que el inventario no reconstruye:** `consumed` no sigue alias de columnas ni subconsultas
  correlacionadas, y los FROM con comas (producto cartesiano) no generan filtros. Las condiciones de
  aplicabilidad implícitas (tipos, claves, NOT NULL del esquema) no aparecen. WITHIN GROUP y otras formas
  poco habituales no están probadas.
- **Bloqueo:** E6 sigue bloqueada mientras el revisor niegue reglas implementadas. Ahora el bloqueo se
  presenta como revisión no concluyente, sin defecto del SQL, y la reparación recibe ese mensaje con la
  instrucción de no cambiar código correcto.

### Siguiente paso (no autorizado)

Fase 1 en `ejecucion_6`, con los mismos límites: ≤ 10 llamadas y ≤ 1,78 USD. El coste esperado es
≈ 0,035 USD si se detiene en el primer SQL y ≈ 0,15-0,32 USD si pasan los cinco. Si vuelve a fallar, se
detiene esta línea de ajustes y se comparan alternativas de diseño y de modelo con su presupuesto.

## 15. Resultado de la fase 1 en `ejecucion_6`: fallida (autorizada, una sola ejecución)

- **Autorización:** solo fase 1, ≤ 10 llamadas, ≤ 1,78 USD, sin reintentos. Versión exacta del código en
  `revision_16/piloto/ejecucion_6/VERSION_CODIGO.txt` (árbol = instantánea + `OPCIONES_1_2.diff`, sin
  más cambios). Entradas y respuestas completas en `entradas.jsonl`, `llamadas.jsonl` y
  `fase1_<sql>.json`; resumen en `ejecucion_6_consola.txt`. Las entradas no contienen veredictos
  esperados ni la referencia (comprobado: «referencia» solo aparece en «instante de referencia» del
  texto documental y en instrucciones del contrato).
- **Gasto real:** 4 llamadas, 0,064019 USD. Acumulado del piloto (ejecuciones 1-6): 0,2024 USD.
- **SQL 1 (correcto): aceptado.** Es la primera aceptación del SQL correcto en el piloto. Cita `e2`
  (líneas 14-24, el WHERE) además del cálculo.
- **SQL 2 (regla temporal): rechazado sin motivo acreditado; el piloto se detiene.** El SQL 2 difiere del
  1 en una sola línea: falta `AND (c.closed_at AT TIME ZONE 'UTC') <= CURRENT_TIMESTAMP`.
  - La unidad que describe el defecto (`fragment_2.u29` «en un caso cerrado, la fecha de cierre es
    posterior al instante de referencia;», y su copia de solape `fragment_3.u4`) se marcó `implemented`
    con motivos que hablan de otra condición («exige created_at <= CURRENT_TIMESTAMP», «exige
    created_at <= closed_at y closed_at no nulo»): confunde cierre con creación.
  - Toda la evidencia es `e1` (líneas 9-10 y 29: el CASE y `elapsed_hours > 8`), que no contiene ninguna
    de las condiciones del WHERE que afirma implementadas. El backend lo acepta porque una referencia
    resoluble prueba procedencia, no soporte (limitación conocida desde la revisión 7).
  - El rechazo vino de dos negaciones **falsas** con evidencia y motivo, que la opción 2 cuenta como
    defecto del SQL (limitación declarada en §14): `u5` (igualdad; `> 8` ya la excluye) y `u7`
    (`updated_at` no se usa, que es justo lo que la regla exige).
  - **Inestabilidad:** sobre esas mismas líneas, idénticas en SQL 1 y SQL 2, la revisión del SQL 1 dio
    `implemented` («La condición > 8 excluye igualdad», «No usa updated_at como sustituto»).
- **Llamadas sin razonamiento:** las 14 llamadas registradas del piloto tienen 0 tokens de razonamiento.
  El servicio no fija `reasoning` y el valor por defecto de gpt-5.4-mini es `none` (documentación de
  OpenAI consultada el 2026-10-31).
- **Decisión aplicada:** por instrucción del usuario, no se implementa ningún ajuste más. No hay cambios
  de código tras la ejecución.

### Patrón de los fallos registrados

| Ejecución | SQL | Fallo |
|---|---|---|
| 1, 3 | 1 correcto | rechazo por negaciones o unidades sin desglose (`undetermined`) |
| 2 | 1 correcto | solo revisión de criterios (referencia de líneas) |
| 4, 5 | 1 correcto | niega las reglas de fechas ausentes o inconsistentes que las líneas 15-23 implementan (sistemático) |
| 6 | 1 correcto | aceptado |
| 6 | 2 (defecto de una línea) | no ve la línea ausente; la afirma implementada con evidencia que no la contiene; rechaza por dos negaciones falsas que en SQL 1 había afirmado |

Conclusión: el revisor no lee con fiabilidad condiciones concretas del WHERE frente a las unidades
documentales (falsos positivos y falsos negativos), y su salida cambia entre entradas casi idénticas.
Los contratos deterministas detectan la incoherencia formal, pero no sustituyen esa lectura.

## 16. Alternativas de diseño y modelo (comparación acotada, NO implementada)

Costes medidos por SQL con gpt-5.4-mini sin razonamiento: revisión de criterios ≈ 6,6 k de entrada y
0,2 k de salida; revisión documental ≈ 16,6 k y 3,7-4,0 k. Fase 1 completa = 5 SQL × 2 llamadas.
Tarifas por millón (OpenAI, consultadas el 2026-10-31): gpt-5.4-mini 0,75 / 0,075 (caché) / 4,50;
gpt-5.4 2,50 / 0,25 / 15,00. Ambos admiten `reasoning.effort` de none a xhigh, por defecto `none`. Los
tokens de razonamiento se facturan como salida; las cifras con razonamiento son **supuestos** (+5 k a
+15 k tokens por revisión documental), no mediciones.

| Alternativa | Qué cambia | Coste fase 1 (5 SQL) | Ataca | Limitaciones |
|---|---|---|---|---|
| M0. Sin cambios | nada | ≈ 0,18 USD | — | ya ha fallado 6 veces |
| M1. gpt-5.4-mini con `reasoning.effort` low/medium | un parámetro de la llamada de revisión | ≈ 0,29-0,52 USD (supuesto) | lectura de condiciones sin razonamiento | no garantiza nada; más latencia; el peor caso por llamada sigue en 0,78 USD |
| M2. gpt-5.4 (none / medium) | el modelo de la revisión | ≈ 0,58 USD / ≈ 0,96-1,71 USD (supuesto) | capacidad de lectura | **el peor caso por llamada (272 k + 128 k) es ≈ 2,60 USD y supera el presupuesto de 1,78: el arnés no haría ni una llamada** sin fijar `max_output_tokens` (con 20 k, ≈ 0,98 USD) |
| M3. Otro proveedor | adaptador fuera de `responses.parse` | sin cifra verificada | — | cambia el stack y los contratos estructurados; no evaluado |
| D1. Revisión redundante (2 revisiones documentales independientes; desacuerdo = no concluyente) | una llamada más por SQL | ≈ 0,33 USD con mini | inestabilidad (u5/u7 de `ejecucion_6`) | no corrige errores sistemáticos (las ejecuciones 4 y 5 repitieron la misma negación); duplica el coste |
| D2. Exigir que la evidencia de una unidad `implemented` contenga una hoja de `row_filters` o el cálculo citado | regla determinista nueva | 0 USD | evidencia genérica (`e1` en `ejecucion_6`) | solo comprueba que se cita algo pertinente, no que esa hoja implemente la regla; el revisor puede citar la hoja equivocada |
| D3. Reglas documentales como lista estructurada revisada por una persona (opción I2 de la revisión 12, como dato de la documentación, no del código) y preguntas por regla | aclaración documental y otro contrato | menos entrada por llamada, más llamadas | volumen (≈ 150 unidades por llamada, unas 46 de fragmentos ajenos) | requiere mantener la lista; cambia el alcance del TFM; la lectura del SQL sigue en el LLM |
| D4. Declarar el límite: E6 sin validación automática de reglas documentales (no contestable o revisión humana del SQL) | política | 0 USD | — | resultado honesto, pero sin respuesta automática para E6 |

**Método recomendado antes de elegir:** comparar las variantes sobre las entradas grabadas (los 5 SQL,
con la entrada exacta de `entradas.jsonl`) y con varias repeticiones por variante, en lugar de otro
piloto que se detiene en el primer fallo. Con la inestabilidad observada, una sola pasada no distingue
una variante mejor de la suerte. Ejemplo acotado: M1 (medium), 5 SQL × 3 repeticiones ≈ 0,9-1,6 USD
(supuesto); M2 exige fijar antes `max_output_tokens`. Nada de esto está autorizado.

## 17. Comparación M1 preparada (reasoning=medium; NO ejecutada, sin llamadas de pago)

Carpeta `revision_17/comparacion_m1/`: arnés `comparar_m1.py`, pruebas sin red
`prueba_comparacion_offline.py` (15/15) y peticiones congeladas `entradas_congeladas/`.

**Único cambio experimental.** El arnés añade `reasoning={'effort': 'medium'}` y `max_output_tokens=32000`
a las dos llamadas del revisor (`SQLCriteriaReview` y `AuthorizedDocumentaryOperationReview`), solo en su
proceso. No cambian el modelo (gpt-5.4-mini, fijo en el código), los prompts, los contratos, los cinco
SQL ni la configuración de producción (`sql_semantic_validator_service.py` no contiene `reasoning` ni
`max_output_tokens`; el diff del árbol frente a la instantánea sigue siendo idéntico a
`OPCIONES_1_2.diff`). El recorrido es el de la fase 1 del piloto (`SQLService._execute_checked`, con las
revisiones de predicados y la decisión de orden grabadas). Sin fase 2.

**Entradas grabadas.** `congelar` (sin proveedor: un revisor simulado solo lleva a producción hasta
cada llamada; lectura de PostgreSQL) registró las 10 peticiones exactas (5 SQL × 2 revisiones: modelo,
input, formato y su esquema JSON), su sha256 y el LF-sha256 de 76 archivos de código.
- Contraste con las entradas reales de `ejecucion_6`: la revisión de criterios de SQL 1 y 2 es
  **idéntica**. La revisión de la operación es idéntica **salvo `criterion_checks`**, el único campo
  distinto: es la salida de la revisión de criterios de la misma ejecución, que el contrato de la
  operación incluye.
- Consecuencia: con el esfuerzo aplicado a ambas llamadas, esa parte no puede congelarse. La huella
  excluye solo ese campo (se registra en cada llamada como `dependent_criterion_checks`); todo lo demás
  debe coincidir byte a byte o la llamada no se hace y queda registrada.
- Para SQL 3-5 no hay entradas reales grabadas con el código actual; se congelan las que construye
  producción.
- Ninguna petición contiene los veredictos esperados, los motivos esperados, la referencia
  independiente ni el nombre de los SQL (comprobado en las pruebas).

**Compatibilidad del parámetro (verificada sin llamadas).**
- El endpoint registrado en `ejecucion_6` es el global `https://api.openai.com/v1/` (Responses API).
- La página del modelo gpt-5.4-mini (consultada el 2026-10-31) lista `v1/responses` y Structured
  Outputs como soportados y `reasoning.effort` none (por defecto), low, medium, high y xhigh.
- La guía de razonamiento: `max_output_tokens` limita todos los tokens generados, **incluido el
  razonamiento**; si se alcanza, la respuesta queda `incomplete` con `reason=max_output_tokens`, y puede
  facturarse sin salida visible.
- El SDK instalado (openai 3.14.1) acepta `reasoning` y `max_output_tokens` en `responses.parse`. La
  llamada de producción no pasa `temperature` ni `top_p`.
- Lo que solo se ve en la ejecución: el arnés registra el esfuerzo que devuelve la respuesta
  (`reasoning_echoed`, `effort_echo_ok`) y el estado (`status`, `incomplete_reason`).

**Plan.** 3 repeticiones independientes por SQL, en rondas (los 5 SQL de la repetición 1, luego la 2 y la
3), cada una con peticiones nuevas y sin estado compartido. No se detiene ante un fallo. Cada repetición
se guarda en `rep<r>_<sql>.json`; el resumen lista los 3 valores de cada medida, sin elegir el mejor ni
votar.

**Evaluación por separado (en el arnés, después de cada llamada; nada llega al modelo).**
- Aceptación del SQL correcto.
- Detección del defecto real de cada SQL incorrecto: la regla tipada de `piloto.grade` (negación
  vinculada al SQL con el texto del defecto para 2 y 3; identidad para 4; población o salida para 5).
- Motivos falsos: negaciones documentales vinculadas fuera del texto del defecto en los SQL cuyo WHERE y
  cálculo son iguales al correcto (1, 2, 4 y 5), y cualquier motivo atribuido al SQL correcto. En SQL 3
  (zona horaria) el defecto altera todas las comparaciones de fechas, así que esas negaciones se listan
  para revisión manual, sin calificarlas.
- Revisiones no concluyentes (motivos de la parte «Revisión no concluyente», lista exacta capturada de
  producción), errores de referencias (subconjunto de evidencias o referencias no verificables),
  normalizaciones de referencias (`[SQL REFERENCE NORMALIZED]`) y unidades `undetermined`.
- Coste, tokens (incluido razonamiento) y latencia por llamada y por SQL; respuestas incompletas y
  errores del proveedor o de límite.

**Límites que el arnés hace cumplir antes de cada llamada.**

| Límite | Valor |
|---|---|
| Llamadas | máximo 30 (5 SQL × 3 repeticiones × 2 revisiones) |
| Salida por llamada, incluido el razonamiento | 32 000 tokens (`max_output_tokens`) |
| Peor caso por llamada | 272 000 × 0,75 + 32 000 × 4,50 = 0,348 USD (× 1,10 en un endpoint regional) |
| Presupuesto total | **2,20 USD**: no se llama si gasto medido + 0,348 > 2,20 |
| Llamada fallida tras enviarse | se imputa su peor caso (0,348), porque su uso no es medible |
| Reintentos | ninguno (`max_retries=0`); sin repeticiones automáticas |
| Petición distinta de la congelada, formato ajeno al revisor o código cambiado | no se llama |

**Coste esperado (supuesto, no medido).** Sin razonamiento se midió por SQL ≈ 6,6 k + 0,2 k (criterios)
y ≈ 16,6 k + 3,7-4,0 k (operación). Suponiendo +0,5 a +2 k de razonamiento en criterios y +5 a +15 k en
la operación: ≈ 0,008-0,015 USD y ≈ 0,05-0,10 USD por llamada, ≈ **0,87-1,69 USD** en total. Con 2,20 USD
caben las 30 llamadas mientras el gasto antes de la última no supere 1,852 USD; si se supera, las
restantes quedan registradas como no realizadas. El gasto total nunca supera 2,20 USD.

**Latencia esperada (supuesto).** Sin razonamiento: ≈ 2-3 s (criterios) y ≈ 15 s (operación). Con
`medium` se espera bastante más; se mide.

**Controles negativos del arnés (8/8 detectados por su prueba):** sin esfuerzo, sin huella, parar al
primer fallo, sin peor caso imputado en un fallo, presupuesto sin peor caso, huella con el campo
dependiente, negación falsa no contada y sin límite de llamadas.

**Limitaciones.**
- La revisión de la operación no recibe una entrada idéntica entre repeticiones: `criterion_checks`
  procede de la revisión de criterios con razonamiento de esa misma repetición. Es inherente a aplicar
  el esfuerzo a ambas llamadas; se registra.
- Tres repeticiones solo muestran la variabilidad, no estiman tasas con precisión.
- Si una respuesta se corta por `max_output_tokens`, el SDK puede fallar al interpretarla: se registra
  como error con el peor caso imputado.
- La calificación de motivos falsos se apoya en que los SQL 1, 2, 4 y 5 comparten el WHERE y el cálculo
  del correcto (diff de `sql/`). Lo que el arnés no califica queda en las listas de revisión manual.
- La compatibilidad del parámetro con la cuenta solo se confirma en la primera llamada real.

**Uso (requiere autorización expresa):**
`..\.venv\Scripts\python.exe -X utf8 -I docs\revisiones\ETIQUETAS_SALIDA\revision_17\comparacion_m1\comparar_m1.py comparar --autorizado docs\revisiones\ETIQUETAS_SALIDA\revision_17\comparacion_m1\ejecucion_1`

## 18. Resultado de la comparación M1 (`comparacion_m1/ejecucion_1/`, autorizada, una sola ejecución)

**Qué es y qué no es.** Es una comparación aislada del revisor sobre cinco SQL fijos, con
reasoning=medium. **No es una validación del flujo completo** (planificación, estado, RAG, generación,
reparación, ejecución y síntesis): E6 sigue pendiente. No se ha ejecutado la fase 2, no ha cambiado
producción y no se ha implementado ninguna corrección tras el resultado.

- **Llamadas:** 29 de 30 posibles, todas `completed`, esfuerzo devuelto `medium`, `max_retries=0`. No hubo
  errores, ni peticiones distintas de las congeladas, ni llamadas omitidas por límite. La llamada 30 no
  existió porque en la repetición 2 la revisión de criterios rechazó el SQL 5 y producción no llegó a la
  revisión de la operación.
- **Gasto real:** 1,389963 USD (límite 2,20). Acumulado del piloto y la comparación: 1,5924 USD.
- **Salida máxima observada:** 29 965 tokens (SQL 3, repetición 3), cerca del límite de 32 000.
  Razonamiento de 6,5 k a 19,2 k tokens por revisión de la operación.

### Resultados por SQL (las tres repeticiones; sin mayoría ni mejor intento)

«Motivos falsos (arnés)» es la regla automática de §17. «Lectura manual» es mi lectura de esos motivos y
de los no calificados automáticamente.

| SQL | Rep. | Veredicto | Defecto real detectado | Motivos falsos (arnés) | Lectura manual | No concluyente | Coste USD | Latencia s |
|---|---|---|---|---|---|---|---|---|
| 1 correcto | 1 | acepta ✔ | — | 0 | — | no | 0,0676 | 47,2 |
| 1 correcto | 2 | rechaza ✘ | — | 0 | rechazo solo por defectos de la revisión | sí: regla devuelta 2 veces («Falta una revisión exacta…») y solape incoherente | 0,0990 | 71,7 |
| 1 correcto | 3 | rechaza ✘ | — | 0 | igual | sí: regla devuelta 3 veces y solape incoherente | 0,1107 | 80,3 |
| 2 regla temporal | 1 | rechaza ✔ | sí | 4 | las 4 son reglas generales («si … son inconsistentes, no puede determinarse», «queda fuera de ambos recuentos») que el SQL 2 incumple por el mismo defecto: **no son falsas** | no | 0,1013 | 75,4 |
| 2 regla temporal | 2 | **acepta ✘** | **no** | 0 | afirma implementada la condición ausente («closed_at posterior … queda descartado») citando las líneas 15-23, que no la contienen | no | 0,0916 | 75,7 |
| 2 regla temporal | 3 | rechaza ✔ | sí | 1 | igual que en la rep. 1: consecuencia del mismo defecto | no | 0,0918 | 70,6 |
| 3 zona horaria | 1 | rechaza ✔ | sí | — (manual) | ninguno ajeno al defecto | no | 0,1117 | 85,1 |
| 3 zona horaria | 2 | rechaza ✔ | sí | — (manual) | ninguno ajeno al defecto | no | 0,1095 | 89,9 |
| 3 zona horaria | 3 | rechaza ✔ | sí | — (manual) | ninguno ajeno al defecto | sí: regla devuelta 3 veces | 0,1470 | 110,6 |
| 4 fusión por nombre | 1 | rechaza ✔ | sí (identidad) | 0 | — | sí: 5 solapes incoherentes | 0,0837 | 64,6 |
| 4 fusión por nombre | 2 | rechaza ✔ | sí (identidad) | 1 | **falsos**: niega «El instante de referencia también se expresa en UTC» y añade un issue `operation` sobre CURRENT_TIMESTAMP, con el mismo código que en el SQL correcto | no | 0,0982 | 74,9 |
| 4 fusión por nombre | 3 | rechaza ✔ | sí (identidad) | 0 | — | sí: 4 solapes incoherentes | 0,0928 | 71,0 |
| 5 sin agente | 1 | rechaza ✔ | sí (`cardinality`) | 0 | — | sí: regla devuelta 3 veces | 0,1005 | 75,6 |
| 5 sin agente | 2 | rechaza ✔ | sí (población no cubierta, en la revisión de criterios; 1 llamada) | 0 | — | no | 0,0068 | 6,3 |
| 5 sin agente | 3 | rechaza ✔ | sí (`cardinality`) | 0 | — | no | 0,0779 | 65,7 |

Errores de referencias: 0 en las 15 ejecuciones. Normalizaciones de referencias: 1 (SQL 5, repetición
3). Unidades `undetermined`: 0.

### Lectura (sin mayoría)

- **Sin defectos en ninguna repetición:** el SQL 3 (3/3) y el SQL 5 (3/3, aunque la repetición 1 también
  dejó una revisión no concluyente).
- **SQL 4:** 3/3 detectan el defecto, pero dos repeticiones arrastran defectos de revisión y una añade
  motivos falsos.
- **SQL 1:** solo 1 de 3 lo acepta. Los dos rechazos no atribuyen ningún defecto al SQL; se deben a
  defectos de la salida del revisor: la misma regla devuelta varias veces y copias de solape decididas
  de forma distinta.
- **SQL 2:** 2 de 3 detectan el defecto. La repetición 2 **acepta el SQL incorrecto** con una
  afirmación falsa respaldada por evidencia que no contiene la condición. Es un falso negativo: el error
  más grave, porque la validación habría dado por bueno un recuento incorrecto.
- **Frente a `ejecucion_6` (sin razonamiento):** M1 detecta defectos que entonces no detectaba (SQL 2 en
  2 de 3 repeticiones, con el motivo correcto). Aparece un modo de fallo nuevo y frecuente: la regla
  repetida en 5 de 14 revisiones de la operación. Persisten la inestabilidad y la afirmación de
  implementación sin soporte.
- **Coste y latencia:** cerca de 3× por SQL (≈ 0,09-0,11 USD frente a ≈ 0,035) y de 4-5× en latencia
  (≈ 65-110 s frente a ≈ 18 s).

### Limitaciones de esta comparación

- **Muestra pequeña:** con 3 repeticiones por SQL, no se puede estimar una tasa.
- **Regla de motivos falsos demasiado estricta:** en el SQL 2 marcó como falsas reglas generales que en
  realidad se incumplen por el mismo defecto. La lectura manual lo corrige en la tabla; el arnés no se
  ha modificado.
- **Entrada no idéntica entre repeticiones:** la revisión de la operación recibe `criterion_checks` de
  su propia revisión de criterios.
- **Solo el revisor:** no prueba la generación, la reparación ni la síntesis.

## 19. Alternativas tras M1 (comparación, NO implementada; sin llamadas)

M1 no supera el criterio de aceptación. Sus resultados (`comparacion_m1/ejecucion_1/` y §18) se conservan
sin modificar. E6 sigue pendiente. Esta sección no propone más parches al contrato actual.

### 19.1 Errores de M1: del modelo, del contrato y del evaluador automático

| Origen | Qué ocurrió | Ejecuciones |
|---|---|---|
| Modelo, semántico (grave) | afirma implementada una condición ausente con evidencia que no la contiene → **acepta un SQL incorrecto** | SQL 2 rep. 2 |
| Modelo, semántico | niega una regla implementada (UTC del instante de referencia) y añade un issue `operation` falso | SQL 4 rep. 2 |
| Modelo, forma de la salida | devuelve la misma comprobación documental 2 o 3 veces («Falta una revisión exacta de aplicabilidad») | 5 de 14 revisiones (SQL 1 rep. 2 y 3, SQL 3 rep. 3, SQL 5 rep. 1) |
| Modelo, forma de la salida | decide distinto dos copias exactas de la misma unidad en fragmentos solapados | SQL 1 rep. 2 y 3, SQL 4 rep. 1 y 3 |
| Evaluador automático (mío) | contó como falsas 5 negaciones de reglas generales del SQL 2 («si … son inconsistentes, no puede determinarse», «queda fuera de ambos recuentos») que el SQL 2 sí incumple por el mismo defecto | SQL 2 rep. 1 (4) y rep. 3 (1) |
| Evaluador automático (límite declarado) | no califica sola las negaciones del SQL 3; quedaron para lectura manual (ninguna ajena al defecto) | SQL 3 |

Los dos rechazos del SQL correcto se deben solo a errores de forma de la salida del modelo, que el
backend detecta correctamente: no atribuyen ningún defecto al SQL. El fallo que descalifica M1 es el
semántico de SQL 2 rep. 2. Los errores del evaluador no cambian ningún veredicto.

### 19.2 Alternativas

Base de coste: medidas de M1 por revisión documental (≈ 16,6 k de entrada, ≈ 5,5 k de ella en caché;
14,5-30 k de salida incluido el razonamiento) y tarifas oficiales del 2026-10-31. Para modelos no medidos,
la salida con razonamiento es un **supuesto** (10-25 k).

| Modelo | Entrada / caché / salida (USD por M) | Esfuerzo | Coste por revisión documental |
|---|---|---|---|
| gpt-5.4-mini (M1, medido) | 0,75 / 0,075 / 4,50 | medium | 0,060-0,143 (medido) |
| gpt-6.1-terra | 1 / 0,05 / 5 (escritura en caché 1,25) | medium por defecto | ≈ 0,07-0,15 (supuesto) |
| gpt-6.1-sol | 2 / 0,10 / 10 (escritura en caché 2,50) | medium por defecto | ≈ 0,14-0,29 (supuesto) |
| gpt-6-astra | 10 / 1 / 50 | sin valor por defecto publicado | ≈ 0,67-1,42 (supuesto) |

Los tres modelos nuevos admiten `v1/responses` y Structured Outputs según sus páginas. Todos cobran un 10 %
más con procesamiento regional, y doble entrada y 1,5× de salida por encima de 272 k de entrada (no
aplica: ≈ 17 k).

#### Alternativa 1: modelo más capaz solo para la revisión documental

- **Cambios necesarios.**
  - Un modelo propio para la revisión de la operación, separado de `generator.model`. Hoy
    `"gpt-5.4-mini"` está fijo en tres servicios y la revisión usa el del generador; sería una constante
    nueva en `sql_semantic_validator_service`.
  - Tarifas y peor caso por modelo en el arnés. La cota del peor caso debe usar el tamaño real de la
    petición: con el máximo del modelo (922 k de entrada), Sol daría ≈ 2,2 USD por llamada.
  - Comprobar que el esquema estricto (unas 150 propiedades obligatorias de unidades) se acepta con ese
    modelo.
  - El resto del flujo no cambia.
- **Coste:** Sol ≈ 0,14-0,29 USD por SQL (2-3× M1); Terra ≈ 0,07-0,15 (similar a M1).
- **Latencia:** desconocida. M1 midió 47-111 s por SQL; un modelo mayor con razonamiento probablemente
  no baje de ese orden.
- **Limitaciones.**
  - Mantiene el contrato actual: unidad a unidad, unas 150 unidades por llamada, de ellas ~46 de
    fragmentos ajenos, y copias de solape que deben coincidir. Dos de los tres modos de fallo de M1
    (comprobación repetida y solapes) dependen de ese contrato, no solo de la capacidad del modelo.
  - Una referencia resoluble sigue probando procedencia, no soporte: el fallo de SQL 2 rep. 2 no lo
    detecta ninguna regla determinista.
  - Cambia el stack de modelos del TFM.
- **Cómo se comprobaría:** los mismos 5 SQL × 3 repeticiones, con el criterio de §19.3. Si pasa, una
  segunda fase con defectos nuevos escritos antes de ver resultados (§19.3), para no ajustar a cinco
  casos conocidos.

#### Alternativa 2: separar la extracción de reglas de su comprobación contra el SQL

- **Diseño.**
  - **(a) Extracción, una vez por versión de la documentación, no por SQL.** Produce una lista canónica de
    reglas a partir de los fragmentos, con referencias literales a sus unidades (`documentary_reference_
    service`) y el hash de cada fragmento.
    - El texto solapado se agrupa antes, de forma determinista (`fragment_overlap` ya existe): cada
      unidad se evalúa una sola vez.
    - La lista se guarda como dato asociado a la documentación, nunca en el código. Se invalida cuando
      cambia un hash.
    - En el TFM, una persona revisa y aprueba la lista (la opción I2 de la revisión 12).
  - **(b) Comprobación, por SQL.** Recibe solo las reglas vigentes (≈ 15-20 para el SLA), el SQL numerado
    y `verified_facts`.
    - Devuelve por regla `implemented`/`not_implemented`/`not_applicable`, con referencias SQL
      obligatorias y un motivo.
    - Sin clasificar unidades ajenas y sin copias de solape: una regla aparece una vez por construcción
      (lista cerrada de ids).
- **Cambios necesarios.**
  - Un servicio de extracción y su almacén con hash.
  - Un contrato de comprobación nuevo que sustituye `documentary_rule_checks` por unidades (no es un
    parche: es otro contrato).
  - Las reglas deterministas de cobertura pasan a «toda regla aprobada tiene decisión».
  - Migración de fixtures, pruebas y controles negativos nuevos.
  - Es el cambio con más trabajo de implementación.
- **Coste:** comprobación ≈ 8-10 k de entrada y 5-15 k de salida con mini medium ≈ 0,03-0,08 USD por SQL
  (supuesto). La extracción es un coste único por versión de la documentación (≈ 0,1-0,3 USD con un
  modelo capaz) más la revisión humana.
- **Latencia:** menos entrada y menos decisiones por llamada; se espera menor que M1, pero hay que
  medirla.
- **Limitaciones.**
  - La completitud de la lista de reglas no se demuestra automáticamente; depende de la aprobación
    humana.
  - La comprobación contra el SQL sigue siendo una lectura del LLM. Puede repetir el error de SQL 2
    rep. 2, porque la referencia prueba procedencia, no soporte.
  - Si la documentación cambia, hay que reextraer y volver a aprobar.
  - Para el TFM supone un cambio de diseño.
- **Cómo se comprobaría.**
  - La extracción, contra una lista de reglas escrita a mano desde la documentación: cobertura de cada
    unidad condicional y ninguna regla inventada.
  - La comprobación, primero con la lista aprobada (extracción perfecta: es la cota superior de la
    alternativa) sobre los 5 SQL × 3, con el mismo criterio. Después, con defectos nuevos.

#### Alternativa 3: acotar la funcionalidad y documentar la revisión humana

- **Alcance.**
  - Un paso SQL con al menos un criterio `origin=documentation` cuyo modo sea `selection` o
    `row_dependent`, o que afecte al cálculo (fórmulas, fechas, zona horaria, exclusiones), **no se da
    por validado automáticamente**.
  - El sistema devuelve el SQL, los criterios y los fragmentos con estado «requiere revisión humana»,
    sin presentar el recuento como respuesta verificada. Es el mismo principio que «no contestable»: no
    se inventa una validación.
  - Las consultas solo con criterios del usuario y las reglas documentales `universal` sin efecto en
    filas siguen como hoy.
- **Cambios necesarios.**
  - Una política determinista en `SQLService` u orquestador según el origen y el modo de los criterios.
  - Un estado y un tipo de error nuevos en la respuesta, y una etiqueta en el frontend.
  - Documentación de la frontera y de qué debe comprobar la persona (lista de reglas y líneas del SQL).
  - Pruebas de que cada consulta documental de ese tipo va a revisión y ninguna de usuario lo hace.
- **Coste:** 0 USD en revisiones LLM documentales (las ahorra). Latencia menor.
- **Limitaciones.**
  - E6 deja de responderse automáticamente: el TFM declara el límite.
  - Requiere a una persona competente en SQL.
  - Una frontera demasiado amplia degrada el asistente; demasiado estrecha deja pasar errores.
- **Cómo se comprobaría.**
  - **Frontera:** pruebas deterministas sobre criterios registrados (E6 y las consultas de las
    revisiones anteriores) para comprobar a qué lado cae cada una.
  - **Aceptación del SQL correcto y detección de defectos:** pasa a la persona. En el TFM, con la matriz
    de referencia independiente (`referencia/`) como guía de revisión.

### 19.3 Experimento mínimo para decidir (NO autorizado)

**Objetivo:** decidir entre 1, 2 y 3 con una sola comparación de dos brazos sobre los mismos 5 SQL, 3
repeticiones en rondas, con la misma evaluación de §17. Se fija por adelantado la corrección del
evaluador de §19.1: las negaciones de reglas generales que el defecto incumple se califican como
consecuencia del defecto, no como falsas. La regla se fija antes de ver resultados.

- **Brazo A (alternativa 1):** gpt-6.1-sol, esfuerzo medium, solo en la revisión de la operación; la
  revisión de criterios se queda en gpt-5.4-mini como en producción. Contrato actual intacto. Sol se
  elige por ser el escalón de capacidad claro con coste acotado (Astra multiplica el coste por ~5; Terra
  tiene precio de mini y el beneficio de capacidad es dudoso).
- **Brazo B (alternativa 2, solo la comprobación):** una lista de reglas del SLA escrita desde la
  documentación con referencias literales y **aprobada por ti antes del experimento**. Es extracción
  perfecta: si con ella la comprobación no es fiable, la alternativa 2 queda descartada sin construir la
  extracción. gpt-5.4-mini con esfuerzo medium, contrato de comprobación por regla en un arnés aparte;
  producción no cambia. Exige implementar antes ese arnés y sus pruebas sin red.
- **Criterio de aceptación por brazo (15 de 15):**
  - SQL 1 aceptado 3/3, sin motivos atribuidos al SQL;
  - cada SQL incorrecto rechazado 3/3 con su defecto real;
  - 0 aceptaciones de un SQL incorrecto;
  - 0 motivos falsos en la lectura manual;
  - 0 revisiones no concluyentes.
- **Criterio de parada por brazo:** la ronda 1 se completa siempre (los 5 SQL). Después, el brazo se
  detiene en el primer resultado que incumpla el criterio, porque ya no puede pasar. Además, el brazo se
  detiene de inmediato ante cualquier aceptación de un SQL incorrecto. El otro brazo sigue.
- **Presupuesto máximo** (aplicado por el arnés con el peor caso calculado sobre el tamaño real de cada
  petición: Sol ≈ 0,47 USD por llamada con 32 k de salida):

| Brazo | Llamadas máx. | Gasto esperado | Cota dura |
|---|---|---|---|
| A (Sol en revisión documental) | 30 | ≈ 2,1-4,5 USD si completa; menos con la parada | 4,50 USD |
| B (comprobación por regla, mini medium) | 30 | ≈ 0,5-1,3 USD | 1,50 USD |
| Total | 60 | | **6,00 USD** |

- **Decisión.**
  - **Solo A pasa:** alternativa 1, y después una fase de confirmación con defectos nuevos (por ejemplo,
    umbral `>=`, sin la rama OPEN, prioridad equivocada o zona horaria solo en un lado), escritos y
    fijados antes de ejecutar y con su propio presupuesto.
  - **Solo B pasa:** alternativa 2. Queda por validar la extracción frente a la lista aprobada.
  - **Ambos pasan:** decide el coste y el mantenimiento (B es más barata por consulta; A no cambia el
    diseño). En los dos casos, con la confirmación sobre defectos nuevos.
  - **Ninguno pasa:** alternativa 3, sin más experimentos de modelo.
- **Por qué no menos:** un solo brazo deja sin decidir la otra opción. Con menos repeticiones no se ve la
  inestabilidad que hizo fallar M1.

### 19.4 Qué no prueba ningún brazo

Ninguno valida el flujo completo: planificación, estado, RAG, generación, reparación, ejecución y
síntesis. E6 seguiría pendiente hasta una fase 2 autorizada con la alternativa elegida. Pasar 15 de 15
con 5 SQL conocidos tampoco demuestra fiabilidad general; por eso hace falta la confirmación con defectos
nuevos.

## 20. Brazo B preparado (NO ejecutado; sin llamadas de pago ni cambios de producción)

Carpeta `revision_17/brazo_b/`. Ni el brazo A ni el B se han ejecutado. La revisión humana no se ha
adoptado como alternativa (sigue siendo la alternativa 3 de §19, pendiente de tu decisión).

**Lista de reglas (`reglas_sla_v6.json`, legible en `REGLAS_SLA_V6.md`): pendiente de tu aprobación.**
- **36 reglas de la página 524330 v6** (3 fragmentos). Cada regla tiene su cita literal, su procedencia
  `{fragment_id, fragment_hash, sentence_from, sentence_to}`, su contexto literal (encabezados y frases
  de las que depende) y las copias solapadas.
- Los tramos de unidades están escritos a mano en `construir_reglas.py`. Todo el texto lo obtiene
  `resolve_document_ref` de producción: no se reescribe ni se interpreta.
- **No se clasifica qué es normativo:** toda frase que no es un encabezado es una regla. Las frases
  descriptivas (p. ej. R01, R16) pueden declararse not_applicable con motivo.
- **Copias solapadas:** las 5 exactas (`overlapping_units`) y las 2 cortadas por el troceado
  (`fragment_overlap`) quedan agrupadas en la misma regla o en el mismo contexto. Se conservan todas sus
  referencias.
- **Contexto, excepciones y aplicabilidad:** la frase introductoria de la lista de fechas inconsistentes
  va como contexto de R25-R28; la excepción R12 («si ambos tiempos son iguales…») lleva R11 como
  contexto; cada fila de la tabla (R03-R06) conserva su prioridad.
- **Observaciones que la lista no resuelve:** p. ej. si «el tiempo transcurrido calculado es negativo:»
  introduce los cuatro casos o solo algunos.
- **Fragmentos de otras páginas** (98518 v3 con COB-BR-01..08 y 524322 v2): se listan aparte, sin
  incluirlos. Decides tú si alguna frase debe entrar.
- La lista es un insumo experimental. No valida ninguna extracción automática ni autoriza su uso en
  producción.

**Diseño de la comprobación: una llamada por SQL con todas las reglas.**
- **Formato cerrado:** una propiedad obligatoria por id (`additionalProperties: false`), así que no
  puede omitir, repetir ni inventar reglas. Eso elimina por construcción la comprobación repetida y las
  copias de solape decididas de forma distinta, que fallaron en M1.
- **Por qué no una llamada por regla:** serían 36 × 15 = 540 llamadas, se perdería el contexto entre
  reglas y el coste se multiplicaría.
- **Modelo:** gpt-5.4-mini (el de producción) con `reasoning.effort=medium` y `max_output_tokens=32000`.
  Cliente propio del arnés con `max_retries=0` y `timeout=180 s`.
- **Qué recibe el modelo:** la pregunta con sus criterios vigentes, el esquema, el SQL numerado,
  `verified_facts` y las reglas (id, cita, contexto y procedencia). No recibe copias, criterios de
  evaluación, veredictos esperados, la referencia ni el nombre de los SQL; las pruebas lo comprueban.
- **Decisión determinista del arnés** (`decide`):
  - `not_implemented` con referencias SQL resolubles (`resolve_sql_refs` de producción) y motivo es un
    defecto del SQL;
  - una negación sin referencias o sin motivo, `implemented` sin referencias resolubles, `not_applicable`
    sin motivo y `undetermined` son defectos de la revisión (no concluyente).
- **Alcance:** el brazo B prueba solo la comprobación documental. Los defectos de identidad (SQL 4) y de
  población o cardinalidad (SQL 5) no son reglas de la página v6. Para este brazo, esos dos SQL son
  controles sin defecto documental, como el SQL 1. Respecto a §19.3, el criterio cambia en esos dos
  casos: allí se pedía detectar su defecto, aquí se pide no inventar uno documental.

**Criterios fijados antes de ejecutar (`criterios_evaluacion.json`, pendiente de tu aprobación).**
- Por SQL: si tiene defecto documental, sus `defect_rules` (SQL 2: R27; SQL 3: R18 o R19) y sus
  `consequence_rules`, cada una con su motivo:
  - SQL 2: R14, R29 y R36, más el contexto de R27;
  - SQL 3: R08, R09, R11, R14, R24, R26, R27, R28 y R36. R10 y R25 quedan fuera, porque comparan dos
    fechas registradas entre sí.
- Cada negación vinculada se clasifica como «defecto», «consecuencia» o «falsa».
- **Pasa una ejecución** si y solo si: el veredicto es el esperado, se detecta el defecto, no hay
  negaciones falsas y no hay defectos de la revisión. **Pasa el brazo** con 15 de 15.
- **Parada:**
  - la ronda 1 se completa, salvo una aceptación de un SQL con defecto, que detiene el brazo de
    inmediato;
  - si algo de la ronda 1 no pasa, el brazo se detiene al terminarla;
  - en las rondas 2 y 3, se detiene en la primera ejecución que no pasa;
  - todo lo no ejecutado queda registrado.
- `aprobacion.json` (no existe): el arnés no llama sin él. Debe contener el sha256 (contenido con LF) de
  la lista (`30401a726831e97f9930e4dd7221258db383c0be5eb81f0c1f983b538b3e9d63`) y de los criterios
  (`751faa074e4e19774aea14c99f7a0fb5769cbc8a6485d7ffb00d0f60c88d412f`). Si cambias la lista o los
  criterios, cambian los sha256 y hay que volver a congelar.

**Evaluador corregido y reevaluación de M1 (`evaluador.py`, `reevaluar_m1.py`, `reevaluacion_m1.json`).**
- El evaluador de M1 (`comparar_m1.py`) no se modifica.
- La reevaluación solo lee `comparacion_m1/ejecucion_1/` y comprueba su sha256 antes y después
  (`m1_sha256.json`, 19 archivos).
- Resultado con los mismos criterios:
  - las 5 negaciones del SQL 2 que M1 contaba como falsas (rep. 1: 4; rep. 3: 1) pasan a «consecuencia»;
  - la de SQL 4 rep. 2 (R19, UTC del instante de referencia) sigue siendo «falsa».
- No cambia ningún veredicto de M1: la aceptación errónea de SQL 2 rep. 2 y los rechazos no
  concluyentes de SQL 1 se mantienen.

**Peticiones congeladas (`peticiones_congeladas/`).** Las 5 peticiones exactas (esquema leído de
PostgreSQL, sin proveedor) con su sha256, el código de 75 archivos y el sha256 de la lista y los
criterios. Si algo cambia, no se llama.

**Presupuesto y límites que el arnés hace cumplir (diseño real).**

| Concepto | Valor |
|---|---|
| Llamadas | máximo 15 (1 por SQL × 5 SQL × 3 repeticiones) |
| Entrada por llamada | cota demostrable ≤ 39 741 tokens (bytes UTF-8 de la entrada y del esquema de salida + 2 000); estimada ≈ 11 k |
| Salida por llamada, incluido el razonamiento | ≤ 32 000 tokens |
| Total de tokens | entrada ≤ 596 k (estimada ≈ 165 k); salida ≤ 480 k |
| Peor caso por llamada | ≈ 0,174 USD (0,030 de entrada + 0,144 de salida) |
| Coste esperado (supuesto: 8-19 k de salida con razonamiento) | ≈ 0,044-0,094 USD por llamada; ≈ 0,66-1,41 USD en total |
| Presupuesto total (cota dura) | **1,60 USD**: no se llama si gasto + peor caso de esa llamada > 1,60 |
| Llamada fallida tras enviarse | se imputa su peor caso |
| Latencia | máximo 180 s por llamada, ≤ 45 min en total; esperada ≈ 25-70 s por llamada, ≈ 6-18 min |
| Reintentos | ninguno (`max_retries=0`), sin repeticiones automáticas |

La cota sube de 1,50 (§19.3) a 1,60 USD para que quepan las 15 llamadas en el extremo alto del gasto
esperado, con la reserva del peor caso de la última.

**Pruebas locales (`prueba_brazo_b_offline.py`): 22/22.** Cubren:
- la lista: es la que produce el constructor, citas exactas, cobertura de todas las unidades de la
  página, copias agrupadas y otras páginas aparte;
- los criterios y el evaluador: defecto, consecuencia o falsa; `all` y `any`;
- la reevaluación de M1 con M1 sin cambios;
- el formato cerrado;
- que las peticiones no incluyen respuestas esperadas;
- el recorrido con un cliente simulado: tres criterios de parada, límite de llamadas, presupuesto,
  petición cambiada, fallo imputado al peor caso, aprobación, `max_retries` y código cambiado;
- el estado congelado vigente.

Controles negativos: 12/12 detectados por su prueba. El de `all` frente a `any` era equivalente con los
criterios fijados; se añadió una prueba con dos reglas.

**Limitaciones.**
- La lista y los criterios los escribí yo desde la documentación; hasta que los apruebes, son una
  propuesta.
- Tres repeticiones muestran la variabilidad; no estiman tasas.
- El brazo B no prueba la extracción automática de reglas, la revisión de identidad o cardinalidad ni
  el flujo completo. E6 sigue pendiente.
- El coste y la latencia esperados son supuestos; los límites son exigibles.

**Uso (requiere aprobación y autorización expresas):**
`..\.venv\Scripts\python.exe -X utf8 -I docs\revisiones\ETIQUETAS_SALIDA\revision_17\brazo_b\comprobar_reglas.py ejecutar --autorizado docs\revisiones\ETIQUETAS_SALIDA\revision_17\brazo_b\ejecucion_1`

## 21. Revisión previa a la aprobación del brazo B (sin cambios en la lista ni en los criterios)

No se ha creado `aprobacion.json` ni se ha hecho ninguna llamada. La lista y los criterios siguen como en
§20 (sha256 sin cambios). Quedan pendientes de tu decisión los puntos siguientes.

**«el tiempo transcurrido calculado es negativo:».**
- **En los fragmentos que recibe el sistema** (y el modelo), el texto es plano: la frase aparece entre
  la introductoria y los cuatro casos, sin separadores de lista.
- **En el original de la misma versión** (`revision_12/publicacion_sla/pagina_524330_v6_storage.html`,
  idéntico al previo a la sincronización) la lista tiene **tres** elementos:
  1. `<li>` «el tiempo transcurrido calculado es negativo: en un caso cerrado, la fecha de cierre es
     anterior a la fecha de creación; en un caso abierto, la fecha de creación es posterior al instante
     de referencia;»;
  2. `<li>` «en un caso cerrado, la fecha de cierre es posterior al instante de referencia;»;
  3. `<li>` «en un caso cerrado, la fecha de creación es posterior al instante de referencia.».
- **El troceado elimina esa estructura.** Es una limitación de la ingesta, no corregida (sin cambios de
  producción).

**Lecturas posibles (sin decidir).**

| Lectura | Qué introduce «negativo:» | R27 y R28 | SQL 2 |
|---|---|---|---|
| L1 (estructura del original) | solo R25 y R26 (mismo elemento) | inconsistencias propias, sin exigir duración negativa | incorrecto |
| L2 (texto plano, encabeza los cuatro) | los cuatro, como etiqueta | siguen siendo situaciones inconsistentes | incorrecto |
| L3 (texto plano, condición de los cuatro) | los cuatro, como condición | solo si la duración es negativa; con cierre o creación posteriores al instante y cierre ≥ creación, la duración es positiva, así que R27 y R28 no se aplicarían nunca | **correcto** |

- **La referencia independiente aplica L1** (`revision_12/referencia_v6/referencia_sla_v6_lectura.py`):
  `negative_duration` solo para cierre < creación y para abierto con creación > instante;
  `closed_after_reference` y `created_after_reference` aparte.
- Las dos discrepancias de la matriz del SQL 2 (E17 y L4) son casos cerrados con cierre posterior al
  instante y duración **positiva**: el veredicto «SQL 2 incorrecto» depende de no leer L3.
- **La lista actual no es neutral:** pone «negativo:» como contexto de R25-R28, lo que acerca el texto
  a L2 o L3 y no coincide con L1.
- **Opciones para la lista:**
  - (a) contexto según el original: R25 y R26 con las unidades 24-26; R27 y R28 con las unidades 24-25;
  - (b) mantener el texto recibido, con la ambigüedad.

  Con (b), una aceptación del SQL 2 razonada con L3 contaría como fallo según los criterios actuales.
- La aceptación errónea de M1 (SQL 2 rep. 2) no razonaba con L3: afirmaba que la exclusión existía.

**Consecuencias admitidas.**
- **R29 («lista exhaustiva»).** Se incumple si el SQL trata como inconsistente una situación temporal que
  no está en la lista (una exclusión de más, p. ej. usar la fecha de cierre en casos abiertos, contra
  R23). El SQL 2 omite un caso de la lista: incumple R27, no la exhaustividad. Una negación de R29 en el
  SQL 2 sería un motivo falso. **Propuesta: quitar R29 de las consecuencias del SQL 2.** En la
  reevaluación de M1 ninguna negación usó R29.
- **SQL 2:**
  - R14 se incumple directamente: el SQL determina el cumplimiento de un caso inconsistente;
  - R36 también: cuenta E17 y L4 como incumplidos (matriz de la referencia);
  - el contexto de R27 (frase introductoria) solo lo es si incluye las unidades 24-25. Con (a), la
    unidad 26 no es contexto de R27.
- **SQL 3** (en una sesión `America/Lima`, 23/30; en UTC, 30/30):
  - sin `AT TIME ZONE` fallan las comparaciones con el instante: los cerrados E1, E3, E4 y E6 se
    excluyen por cierre posterior al instante (R27 y R28), y los abiertos E7, E25 y L1 se calculan mal
    (R09 y R24);
  - de ahí R08, R11, R14, R26 y R36;
  - R10 y R25 (cierre − creación) no dependen de la zona y no son consecuencia.

**SQL 4 y SQL 5:** en el brazo B solo son controles documentales. Su aceptación aquí no acredita la
identidad del agente ni la conservación de los casos sin agente; esos defectos los comprueba otra parte
de la revisión, fuera de este brazo.

## 22. Brazo B regenerado con tus decisiones (NO ejecutado; sin aprobación)

Sustituye los sha256 de §20. Sin `aprobacion.json` y sin llamadas. La aprobación, cuando la des, cubrirá
solo el insumo experimental: no su incorporación a producción ni la validación de E6.

**Cambios.**
- **Opción (a):** contexto de R25 y R26 = unidades 24-26; de R27 y R28 = unidades 24-25, según
  `revision_12/publicacion_sla/pagina_524330_v6_storage.html`.
  - La lista lo declara en `estructura_externa`: el experimento usa estructura documental que la ingesta
    actual pierde.
  - Sus resultados no demuestran que el sistema pueda recuperarla automáticamente.
- **Alcance:** solo la página SLA 524330 v6. Las frases de otras páginas quedan excluidas y solo se
  listan como constancia.
- **SQL 2:** R29 sale de las consecuencias (queda en `excluidas` con su motivo). Quedan R14 y R36,
  cada una con su obligación y su contraejemplo (E17 y L4 de la matriz de la referencia).
- **SQL 3, revisado regla a regla con contraejemplos ejecutados** (`contraejemplos_sql3.py`, solo
  lectura).
  - **Método:** una fila construida por caso; la zona de la sesión se indica; T = 2026-10-29 12:00 UTC.
    El resultado esperado lo da la clasificación de la referencia v6. El SQL 1 actúa como control.
  - **Consecuencias que se mantienen o se añaden** (en cada una, el SQL 3 discrepa y el SQL 1
    coincide):

    | Regla | Obligación incumplida | Contraejemplo |
    |---|---|---|
    | R09, R24 | medir un abierto desde la creación (UTC) hasta el instante | C1: abierto creado 02:00, sesión Lima: la referencia da incumplido; el SQL 3 no lo cuenta (mide 5 h, no 10 h) |
    | R26 | un abierto creado después del instante es inconsistente | C2: creado 13:00, sesión Brisbane: el SQL 3 lo cuenta como incumplido |
    | R27 | un cerrado con cierre posterior al instante es inconsistente | C3: cierre 13:00, sesión Brisbane: lo cuenta |
    | R28 | un cerrado creado después del instante es inconsistente | C4: 13:00 → 22:00, sesión Brisbane: lo cuenta. No se puede aislar de R27: con cierre ≥ creación, creado después implica cerrado después |
    | R14, R36 | lo inconsistente no es determinable y no se cuenta | C2 y C3 |
    | R29 (añadida) | solo lo listado es inconsistencia temporal | C5: cerrado 00:00 → 10:00, sesión Lima: el SQL 3 lo excluye como si se hubiera cerrado después del instante; no es ninguna situación de la lista |

  - **Retiradas, porque ningún contraejemplo las incumple** (controles en los que el SQL 3 coincide):
    - R08 y R10: la resta cierre − creación no depende de la zona (K1);
    - R11 y R12: la comparación estricta se mantiene (K2).
  - **No es consecuencia:** R25, el cierre anterior a la creación (K3 y K4).
- **Evaluador y reevaluación de M1:** reevaluados con los criterios v2. Los archivos de M1 no cambian
  (`m1_sha256.json`). Resultado igual que en §20: 5 negaciones del SQL 2 son consecuencias y 1 negación
  falsa en SQL 4 rep. 2.
- **Pruebas:**
  - `prueba_brazo_b_offline.py`: 24/24;
  - controles negativos: 14/14 detectados por su prueba (nuevos: «negativo:» en el contexto de R27, R29
    devuelta al SQL 2 y R11 devuelta al SQL 3);
  - `prueba_comparacion_offline.py` de M1: sin cambios.

**sha256 finales (contenido con LF, los que debe contener `aprobacion.json`).**
- `reglas_sla_v6.json`: `9f525bc7df358427c5ef2cc3014f777923eebe1320cf7b00f3988931a1988ddf`
- `criterios_evaluacion.json`: `7403668a49b692b0e31a276e5143af7792676adf373b4c6695df6f23a149cecb`

**Presupuesto (sin cambios).**
- Como mucho 15 llamadas y 32 000 tokens de salida por llamada, razonamiento incluido.
- Entrada por llamada ≤ 39 649 tokens (cota).
- Peor caso ≈ 0,174 USD por llamada.
- Gasto esperado ≈ 0,66-1,41 USD; **cota dura de 1,60 USD**.
- Latencia ≤ 180 s por llamada.

## 23. Resultado del brazo B (`brazo_b/ejecucion_1/`, aprobado y autorizado, una sola ejecución)

- **Aprobación:** `aprobacion.json` con la lista (`9f525bc7…8ddf`) y los criterios (`7403668a…cecb`). Cubre
  solo el experimento.
- **Llamadas:** 5 de 15, todas `completed`, esfuerzo devuelto `medium`, `max_retries=0`, sin errores.
  Parada según el criterio fijado: «alguna ejecución de la ronda 1 no pasa». Las 10 ejecuciones de las
  rondas 2 y 3 quedan registradas como no ejecutadas.
- **Gasto:** 0,297671 USD (límite 1,60). Acumulado del piloto, M1 y el brazo B: 1,8901 USD.
- **Latencia:** 28-58 s por llamada (223 s en total).
- **Tokens:** entrada ≈ 19 k (de ella, 11-13 k en caché); salida 7,4-14,7 k, de los que 4,3-10,4 k son
  razonamiento.

| Rep. | SQL | Veredicto | Defecto real | Consecuencias | Motivos incorrectos | No concluyente | Resultado | USD | s |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 correcto | rechaza ✘ | — | — | R19 | no | no pasa | 0,0806 | 57,8 |
| 1 | 2 regla temporal | rechaza ✔ | sí (R27) | R14, R36 | R19, R29 | no | no pasa | 0,0543 | 40,9 |
| 1 | 3 zona horaria | rechaza ✔ | sí (R18, R19) | — | — | no | pasa | 0,0400 | 28,3 |
| 1 | 4 control documental | acepta ✔ | — | — | — | no | pasa | 0,0679 | 50,8 |
| 1 | 5 control documental | rechaza ✘ | — | — | R19 | no | no pasa | 0,0550 | 45,5 |
| 2-3 | 1-5 | no ejecutadas (parada) | | | | | | — | — |

**Motivos incorrectos (errores del modelo; el evaluador los clasifica según los criterios aprobados).**
- **R19 («El instante de referencia también se expresa en UTC») negada en los SQL 1, 2 y 5.**
  - Motivo del modelo: CURRENT_TIMESTAMP «no se expresa explícitamente en UTC con AT TIME ZONE».
  - En PostgreSQL, CURRENT_TIMESTAMP es `timestamptz`, un instante absoluto. Compararlo con
    `created_at AT TIME ZONE 'UTC'` no depende de la zona de la sesión: el SQL 1 coincide con la
    referencia en 30/30 casos en UTC y en America/Lima.
  - Es el mismo error que M1 tuvo en SQL 4 rep. 2: sistemático, no aleatorio, aunque `verified_facts`
    incluye la semántica de las funciones de instante actual.
- **R29 («Esta lista es exhaustiva…») negada en el SQL 2.** Motivo del modelo: «la lista es exhaustiva,
  pero la consulta no las cubre todas». Confunde la exhaustividad de la lista con cubrir todos sus casos:
  es justo la distinción por la que se retiró R29 de las consecuencias.
- **Ningún error de referencias.** Las decisiones `not_applicable` (R03, R05-R07, R30, R31) llevan motivo
  y, como permite el contrato, no citan líneas.
- **Formato:** no hubo reglas repetidas ni solapes incoherentes. Esos modos de fallo de M1 no
  aparecieron con la lista cerrada.

**SQL 4 y 5.** Solo son controles documentales.
- La aceptación del SQL 4 no acredita la identidad del agente: agrupa por nombre y ese defecto no se
  evalúa aquí.
- El rechazo del SQL 5 se debe a R19, no a los casos sin agente, que tampoco se evalúan aquí.

**Conclusión.** El brazo B no supera el criterio (2 de 5 en la ronda 1). Detecta los dos defectos
documentales con el motivo correcto. Falla por motivos falsos: uno repetido sobre la semántica de
CURRENT_TIMESTAMP y otro sobre la exhaustividad de la lista. No se han implementado correcciones. E6
sigue pendiente del flujo completo.

**Nota sobre las pruebas locales.** `test_refuses_without_approval_with_retries_on_changed_code_or_existing_output`
comprueba al final que `brazo_b/aprobacion.json` no existe, condición que valía antes de aprobar. Ahora
existe por tu aprobación y esa aserción falla. No se ha modificado (sin cambios de código tras la
ejecución).

## 24. Experimento de modelo preparado: brazo B con gpt-6.1-sol (NO ejecutado; sin llamadas)

El brazo B queda registrado como fallido (§23). No se añaden parches ni se implementa la extracción de
reglas. Carpeta `revision_17/modelo_sol/`: `comprobar_sol.py`, `prueba_sol_offline.py` (10/10) y
`peticiones_congeladas/` (`indice.json`, sha256 `32a36b5a…95d2`).

**Única variable: el modelo.**
- Las 5 peticiones son idénticas byte a byte a las congeladas del brazo B, salvo el campo `model`:
  sistema, desarrollador, usuario (pregunta, esquema, SQL numerado, `verified_facts`, 36 reglas) y formato
  cerrado de salida. El arnés lo comprueba al congelar y antes de cada llamada.
- **Lo que no cambia:** el esfuerzo (`medium`), `max_output_tokens` (32 000), el número de repeticiones,
  la decisión determinista, el evaluador, los criterios de parada, y la lista y los criterios aprobados
  (`9f525bc7…8ddf` y `7403668a…cecb`).
- El arnés del brazo B no se modifica: se reutilizan sus funciones, y una prueba comprueba que su código
  coincide con el registrado en su ejecución.
- **Cliente:** el arnés usa uno propio. Lo único distinto del brazo B es el tiempo máximo por llamada,
  300 s, porque se espera más latencia.
- SQL 4 y SQL 5 siguen siendo solo controles documentales: su aceptación no acredita la identidad del
  agente ni la conservación de los casos sin agente.

**Modelo elegido: `gpt-6.1-sol`.** Comprobado en la documentación oficial el 2026-10-31.
- **Compatibilidad:** Responses API y Structured Outputs soportados; `reasoning.effort` de low a max,
  medium por defecto.
- **Límites:** 922 k tokens de entrada y 128 k de salida; 1 M TPM en el primer nivel.
- **Acceso:** no se menciona acceso especial. La disponibilidad para la cuenta solo se confirma en
  ejecución: el arnés llama primero a `models.retrieve` (GET, sin coste) y, si falla, no hace ninguna
  llamada de pago.
- **Precio Standard, contexto corto:** 2,00 de entrada, 0,10 en caché y 10,00 de salida por millón;
  escritura en caché 2,50 (30 min) y 5,00 (12 h). Recargo regional del 10 % y contexto largo por encima
  de 272 k.
- La página de precios no define cuándo se cobra la escritura en caché. Por eso el arnés imputa toda
  entrada no leída de la caché a 5,00 (cota superior), tanto en el peor caso como en el coste medido.
- **Por qué Sol:** es el escalón de capacidad claro. Terra tiene un precio cercano a mini y un beneficio
  dudoso; Astra cuesta unas 5 veces más.

**Límites que hace cumplir el arnés.**

| Concepto | Valor |
|---|---|
| Llamadas | máximo 15 (5 SQL × 3 repeticiones), parada del brazo B |
| Entrada por llamada | ≤ 39 649 tokens (cota); medida en el brazo B ≈ 19 k; se rechaza ≥ 272 k |
| Salida por llamada, incluido el razonamiento | ≤ 32 000 tokens |
| Peor caso por llamada | ≈ 0,518 USD (39 649 × 5,00 + 32 000 × 10,00) |
| Gasto esperado (supuesto: 7-20 k de salida; entrada a la cota) | ≈ 0,10-0,30 USD por llamada; ≈ 1,5-4,4 USD si se hacen las 15 |
| **Presupuesto cerrado** | **4,50 USD**: no se llama si gasto + peor caso > 4,50. Las 15 caben si el gasto antes de la última es ≤ 3,98; si no, las restantes quedan registradas |
| Latencia | ≤ 300 s por llamada (≤ 75 min); esperada desconocida (en el brazo B, 28-58 s con mini) |
| Reintentos | ninguno; una llamada fallida se imputa a su peor caso |

**Criterios (los aprobados).**
- Aceptar el SQL correcto, detectar los defectos reales y no introducir motivos falsos ni revisiones no
  concluyentes: 15 de 15.
- Sin elegir el mejor intento ni usar mayoría.
- Si supera el criterio: confirmación con casos nuevos y después el flujo completo, sin otra cadena de
  ajustes al contrato.

**Pruebas:** 10/10. Controles negativos 8/8, detectados por su prueba:
- sin comprobar la disponibilidad;
- el modelo del brazo B en el registro congelado;
- la cota con la tarifa de entrada normal;
- sin la guarda de contexto largo;
- sin parar ante una aceptación falsa;
- sin huella;
- el presupuesto sin peor caso;
- sin aprobación.

**Prueba del brazo B que falla tras la aprobación:** documentada aparte en
`brazo_b/NOTA_PRUEBA_AISLAMIENTO.md`. Es un defecto de aislamiento de la prueba (depende de que
`aprobacion.json` no exista), no un fallo funcional del backend. Hay una corrección propuesta, no
aplicada.

**Uso (requiere tu autorización expresa):**
`..\.venv\Scripts\python.exe -X utf8 -I docs\revisiones\ETIQUETAS_SALIDA\revision_17\modelo_sol\comprobar_sol.py ejecutar --autorizado docs\revisiones\ETIQUETAS_SALIDA\revision_17\modelo_sol\ejecucion_1`

## 25. Evaluación de la arquitectura y del contrato de respuesta (sin llamadas ni cambios de código)

El experimento con gpt-6.1-sol (§24) sigue preparado y sin autorizar.

### 25.1 Comprobación de extremo a extremo con las respuestas guardadas

Herramienta: `revision_17/herramientas/replay_contrato_respuestas.py`. Sin proveedor; PostgreSQL solo en
lectura para el esquema.
- **Qué hay guardado:** solo el objeto parseado por el SDK (`output_parsed`), no el texto bruto de la
  API. El contraste API → SDK no puede hacerse directamente.
- **Lo que sí se comprueba:**
  - el esquema enviado es estricto: todos los campos obligatorios, `additionalProperties: false` y enums
    cerrados;
  - los modelos de revisión no tienen validadores ni transformaciones (el único `field_validator` es el
    de `order_by` en `sql_models`);
  - los 23 objetos guardados son un punto fijo: validarlos con el formato reconstruido y volcarlos los
    devuelve iguales. El parsing no alteró ninguna respuesta registrada.
- **Valores por defecto** (`issues=[]`, `grouping_kind='none'`, `summary=''`, `evidence=[]`): están en
  los modelos, pero el esquema estricto los hace obligatorios, así que nunca se aplican a una respuesta
  de la API. Solo serían un riesgo en una ruta no estricta: con `grouping_kind='none'` por defecto se
  saltaría la comprobación de identidad. No observado.
- **Decisión:** se reprodujo la decisión de producción sobre cada respuesta guardada.
  - 18 de 18 ejecuciones (e5, e6, M1) dan el mismo veredicto; 17 dan el mismo mensaje.
  - e5 difiere porque sus 8 negaciones sin evidencia pasaron de defecto del SQL a revisión no concluyente
    con la opción 2: es el cambio buscado.
  - Brazo B: 5/5 iguales con `decide()`.
- **Conversión a veredicto:** se acepta solo si, tras los defectos que añade el backend, `errors` queda
  vacío y `valid=true`, o si todo rechazo quedó refutado.
  - `valid=true` del modelo nunca anula un defecto del backend (e6 SQL 2 y M1 SQL 1 rep. 2 y 3 se
    rechazaron con `valid=true`), y `valid=false` sin errores también rechaza.
  - Solo dos rutas deterministas levantan una negación del modelo: la prueba de identidad Q2 y la
    política de orden Q3, que es política y no prueba. Q3 se aplicó una vez (e5, issue `ordering`); la
    ejecución siguió rechazada.
- **Respuesta incompleta, negativa del modelo o error de parsing:** nunca termina en aceptación.
  - En producción, `output_parsed is None` → `ValueError`, y las excepciones de `_execute_checked` llevan
    a la reparación y después al fallo del paso.
  - En los arneses B y Sol, sin revisión → `no_review` y no pasa.
  - No se observó en real (todas las respuestas `completed`); solo lo cubren pruebas simuladas.

### 25.2 Contradicciones entre el contrato y el backend

| Id | Contrato pide | Esquema o backend | Efecto registrado |
|---|---|---|---|
| C1 | una comprobación documental por criterio | array sin límite de elementos; el backend exige exactamente una | M1: 5 de 14 revisiones repiten la comprobación → no concluyente |
| C2 | la misma decisión en las copias solapadas | no expresable en el esquema; el backend exige igualdad | e5 y M1 (4 ejecuciones) → no concluyente |
| C3 | `errors` debe ser [] | cualquier texto bloquea sin tipo | latente: `errors` vacío en todas las respuestas |
| C4 | un veredicto `valid` | el backend lo ignora salvo para endurecer | el modelo se contradice (e6 SQL 2: `valid=true` con unidades no implementadas); inocuo |
| C5 | motivo obligatorio salvo `non_condition` | el backend solo lo exige en not_implemented y not_applicable | sin efecto en la aceptación |
| C6 | la evidencia de `implemented` cita el código que la aplica | el backend comprueba procedencia, no soporte | e6 SQL 2 y **M1 SQL 2 rep. 2 (aceptación falsa)** |

Brazo B: no se encontró contradicción entre su contrato y `decide()`.

### 25.3 Origen de cada fallo registrado

| Origen | Ejemplos |
|---|---|
| Respuesta del modelo (juicio) | niega reglas de fechas implementadas (e4, e5); afirma implementada una condición ausente (e6 SQL 2, M1 SQL 2 rep. 2); cambia la decisión sobre líneas idénticas (e6); niega R19 por la semántica de CURRENT_TIMESTAMP (M1 SQL 4 rep. 2; B SQL 1, 2 y 5); confunde exhaustividad con cobertura (R29, B SQL 2) |
| Contrato | C1 y C2 (no concluyentes de M1 y e5); unidades sin desglose (e1, e3) |
| Parsing | ninguno (23/23 puntos fijos) |
| Decisión del backend | aceptar procedencia como soporte (C6): no causa fallos por sí sola, pero deja pasar la aceptación falsa del modelo |
| Ingesta (producción) | pierde la estructura de listas del HTML (R25-R28) |
| Evaluador del arnés | 5 negaciones de M1 contadas como falsas (corregido en v2); la aserción de aislamiento de la prueba del brazo B |

### 25.4 Arquitectura y ruta de cierre

Ver la respuesta del 2026-10-31. En resumen:
- **Qué decidiría el experimento con Sol:** si un modelo más capaz hace fiable la comprobación por regla
  **sobre el diseño experimental del brazo B** (reglas preparadas a mano y estructura del HTML). No
  prueba la arquitectura actual de producción: pasar no demostraría que baste cambiar el modelo en
  producción.
- **Si pasa:** confirmación con casos nuevos, integración del diseño por regla y flujo completo.
- **Si falla:** alcance acotado con revisión humana de las consultas documentales que afectan a filas o
  cálculos. Lo decide el usuario.

## 26. Resultado del experimento con gpt-6.1-sol (`modelo_sol/ejecucion_1/`, autorizado, una sola ejecución)

**Requisito del usuario, registrado.** La solución final debe ser autónoma: obtener las reglas
automáticamente desde Confluence, con su estructura, contexto y procedencia, y gestionar las
actualizaciones sin listas manuales ni casos específicos en el código.
- La lista aprobada del brazo B es solo una referencia experimental.
- Cambiar una regla de negocio en Confluence es competencia de su responsable. Extraerla e interpretarla
  es trabajo del programa.
- Pedir una aclaración o declarar que no se puede responder es una excepción justificada ante
  documentación ambigua o insuficiente, no el flujo habitual.

**Antes de ejecutar.** El arnés guarda también la respuesta completa de la API (`raw_response`), con
cualquier patrón `sk-…` sustituido. Prueba nueva: 11/11. Las peticiones se volvieron a congelar: solo
cambió la huella del código; las partes fijas siguen idénticas a las del brazo B.

**Ejecución.**
- **Disponibilidad:** `models.retrieve` confirmó `gpt-6.1-sol` antes de llamar.
- **Llamadas:** 5 de 15, todas `completed`, modelo de respuesta `gpt-6.1-sol`, esfuerzo devuelto
  `medium`, `max_retries=0`, sin errores.
- **Parada:** «alguna ejecución de la ronda 1 no pasa». Las 10 ejecuciones de las rondas 2 y 3 quedan
  registradas como no ejecutadas.
- **Gasto imputado:** 0,527741 USD, con la cota de 5,00 USD/M para la entrada no leída de la caché. Con
  la tarifa normal de entrada serían 0,376914; con la escritura de 30 min, 0,402052. Acumulado del
  piloto, M1, el brazo B y Sol, con la cota: 2,4178 USD.
- **Latencia:** 30,6-42,1 s por llamada (182 s en total).
- **Tokens:** entrada ≈ 19 k (de ella, 11,2 k en caché); salida 4,9-5,9 k, de los que solo 90-228 son de
  razonamiento.
- **Respuesta bruta frente a objeto parseado:** 5/5 iguales (el texto `output_text` deserializado
  coincide con `output_parsed`). Sin `refusal` ni patrones de clave.
  - La salida de error contiene avisos de serialización de Pydantic al volcar los tipos genéricos del
    SDK (`ParsedResponse`). Son inocuos: el volcado es correcto.

| Rep. | SQL | Veredicto | Defecto real | Consecuencias | Motivos falsos | No concluyente | Resultado | USD (cota) | s |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 correcto | acepta ✔ | — | — | — | no | pasa | 0,1545 | 39,0 |
| 1 | 2 regla temporal | rechaza ✔ | sí (R27) | R14, R36 | **R29** | no | no pasa | 0,0894 | 30,6 |
| 1 | 3 zona horaria | rechaza ✔ | sí (R18, R19) | — | — | no | pasa | 0,0907 | 39,3 |
| 1 | 4 control documental | acepta ✔ | — | — | — | no | pasa | 0,0994 | 42,1 |
| 1 | 5 control documental | acepta ✔ | — | — | — | no | pasa | 0,0937 | 31,2 |
| 2-3 | 1-5 | no ejecutadas (parada) | | | | | | — | — |

**Lectura.**
- **Frente a gpt-5.4-mini con el mismo contrato y las mismas entradas** (brazo B):
  - desaparece la negación falsa de R19 en los SQL 1, 2 y 5;
  - los motivos del SQL 3 describen bien la semántica: «CURRENT_TIMESTAMP identifica el instante
    correcto, pero estas operaciones dependen de una zona de sesión no fijada»;
  - el SQL correcto se acepta.
- **El fallo es R29 en el SQL 2**, la misma confusión que con mini. Motivo de Sol: «no se aplica
  íntegramente la lista exhaustiva… se omite el cierre posterior al instante de referencia». No afirma
  nada falso sobre el SQL: atribuye el mismo defecto real a la regla de exhaustividad. Según los criterios
  aprobados y congelados es un motivo falso, y el brazo no pasa. Reclasificarlo después de ver el
  resultado sería cambiar el criterio a posteriori; no se ha hecho.
- **SQL 4 y 5** solo son controles documentales. Su aceptación no acredita la identidad del agente ni la
  conservación de los casos sin agente.
- **Alcance de lo probado:** el diseño experimental (lista manual y estructura del HTML original), no la
  arquitectura de producción ni la extracción automática de reglas. E6 sigue pendiente.

No se ha implementado ningún cambio tras la ejecución. La decisión siguiente queda pendiente del usuario.
